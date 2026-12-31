import contextlib
import hashlib
import io
import os
import sqlite3
import tempfile
import unittest
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import live_forward as lf
import live_paper as lp
import live_rule as rule
import live_space

SESSIONS, _day = [], rule.START
while len(SESSIONS) < 245:
    if lf._is_session_day(_day):
        SESSIONS.append(_day)
    _day += timedelta(days=1)


def bar_time(day, minutes):
    return datetime(day.year, day.month, day.day, minutes // 60,
                    minutes % 60, tzinfo=lf.ET)


class Case(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.home = folder.name
        self.ledger = os.path.join(self.home, "ledger.db")
        self.paper = os.path.join(self.home, "paper.db")
        lf.connect(self.ledger).close()
        lp.connect(self.paper).close()

    def write(self, path, query, rows):
        conn = sqlite3.connect(path)
        with conn:
            conn.executemany(query, rows)
        conn.close()

    def bars(self, days, keep=1.0, delay=1, symbols=("SPY", "QQQ"),
             status="ok"):
        rows = []
        for day in days:
            slots = list(rule.slots(day))
            for slot in slots[:round(keep * len(slots))]:
                start = bar_time(day, slot)
                run = (start + timedelta(minutes=5 + delay)).astimezone(
                    timezone.utc).isoformat()
                rows += [(run, s, status, start.isoformat())
                         for s in symbols]
        self.write(self.ledger, "INSERT INTO data_quality "
                   "(run_at,symbol,status,last_bar_ts) VALUES (?,?,?,?)",
                   rows)

    def signals(self, days, decision="opened", timing="on_time",
                symbol="SPY", minute=600, version=rule.PAPER_VERSION):
        self.write(
            self.paper, "INSERT INTO signals (symbol,signal_ts,direction,"
            "ledger_id,definition_version,entry,stop,tp1,first_seen_at,"
            "lag_minutes,timing,decision) VALUES "
            "(?,?,'CALL',1,?,1,1,1,'',0,?,?)",
            [(symbol, bar_time(d, minute).isoformat(), version, timing,
              decision) for d in days])

    def trades(self, days, usd, ask=1.90, age=1.0, status="closed",
               minute=600):
        """One trade per day; usd is a number or one number per day."""
        values = usd if isinstance(usd, list) else [usd] * len(days)
        self.write(
            self.paper, "INSERT INTO positions (symbol,signal_ts,direction,"
            "ledger_id,option_ticker,stop,tp1,risk,opened_at,entry_spot,"
            "entry_ask,status,exit_age_s,pnl_usd) VALUES "
            "('SPY',?,'CALL',1,'x',1,1,1,'',1,?,?,?,?)",
            [(bar_time(d, minute).isoformat(), ask, status, age,
              v if status == "closed" else None)
             for d, v in zip(days, values, strict=True)])
        self.signals(days, minute=minute)

    def verdict(self, today=None):
        return rule.evaluate(self.ledger, self.paper,
                             today or SESSIONS[-1])


class TestSessions(Case):
    def test_calendar_matches_the_rule(self):
        self.assertEqual(
            [SESSIONS[n - 1].isoformat() for n in rule.LOOKS],
            ["2027-03-02", "2027-04-28", "2027-08-23", "2027-12-15"])

    def test_slots_close_from_0950_to_30_minutes_before_the_close(self):
        full, early = rule.slots(SESSIONS[0]), rule.slots(date(2027, 11, 26))
        self.assertEqual((full[0], full[-1], len(full)),
                         (9 * 60 + 45, 15 * 60 + 25, 69))
        self.assertEqual((early[-1], len(early)), (12 * 60 + 25, 33))

    def test_a_session_needs_80_percent_of_bars_for_both_in_time(self):
        a, b, c, d, e, f = SESSIONS[:6]
        self.bars([a], keep=56 / 69)           # 81%
        self.bars([b], keep=55 / 69)           # 79.7%
        self.bars([c], delay=5)
        self.bars([d], delay=6)
        self.bars([e], symbols=("SPY", "IWM"))
        self.bars([f], status="error")
        out = self.verdict(SESSIONS[6])
        self.assertEqual(out["counted_sessions"], 2)
        self.assertEqual(out["not_counted"],
                         [x.isoformat() for x in (b, d, e, f)])

    def test_trial_day_and_today_never_count(self):
        trial = date(2026, 12, 31)
        self.bars([trial, *SESSIONS[:3]])
        self.trades([trial], -500.0)
        out = self.verdict(SESSIONS[2])
        self.assertEqual((out["verdict"], out["counted_sessions"]),
                         ("COLLECTING", 2))
        self.bars(SESSIONS[3:41])
        self.trades(SESSIONS[:41], 10.0, minute=660)
        self.assertEqual(self.verdict(SESSIONS[41])["looks"][0]["total_usd"],
                         400.0)


class TestVerdict(Case):
    def swings(self, count, mean, swing=100.0):
        return [mean + (swing if n % 2 else -swing) for n in range(count)]

    def test_nothing_is_judged_between_looks(self):
        self.bars(SESSIONS[:39])
        self.trades(SESSIONS[:39], -100.0)
        out = self.verdict()
        self.assertEqual((out["verdict"], out["looks"], out["next_look"]),
                         ("COLLECTING", [], 40))
        self.assertNotIn("USD", rule.text(out))

    def test_40_sessions_can_stop_but_never_pass(self):
        self.bars(SESSIONS[:40])
        self.trades(SESSIONS[:40], self.swings(40, 90))
        out = self.verdict()
        self.assertGreater(out["looks"][0]["t"], rule.BOUNDARY)
        self.assertEqual((out["verdict"], out["next_look"]),
                         ("CONTINUE", 80))

    def test_zero_or_less_at_40_stops_for_good(self):
        for total in (0.0, -1.0):
            with self.subTest(total=total):
                self.setUp()
                self.bars(SESSIONS[:80])
                self.trades(SESSIONS[:80],
                            [total] + [0.0] * 39 + [200.0] * 40)
                out = self.verdict()
                self.assertEqual((out["verdict"], len(out["looks"])),
                                 ("STOP", 1))

    def test_pass_at_80_and_a_later_loss_does_not_change_it(self):
        self.bars(SESSIONS[:160])
        self.trades(SESSIONS[:160],
                    self.swings(80, 40) + [-300.0] * 80)
        out = self.verdict()
        self.assertEqual((out["verdict"], out["looks"][-1]["sessions"]),
                         ("PASS", 80))

    def test_boundary_is_2_289(self):
        # +-100 around m over 80 sessions: t = m / (100.63 / sqrt(80))
        for mean, expected in ((25.7, "CONTINUE"), (25.8, "PASS")):
            with self.subTest(mean=mean):
                self.setUp()
                self.bars(SESSIONS[:80])
                self.trades(SESSIONS[:80], self.swings(80, mean))
                self.assertEqual(self.verdict()["verdict"], expected)

    def test_positive_but_unclear_ends_inconclusive_at_240(self):
        self.bars(SESSIONS[:240])
        self.trades(SESSIONS[:240], self.swings(240, 5))
        out = self.verdict()
        self.assertEqual([n["result"] for n in out["looks"]],
                         ["CONTINUE"] * 3 + ["INCONCLUSIVE"])

    def test_sessions_without_trades_count_as_zero(self):
        self.bars(SESSIONS[:40])
        self.trades(SESSIONS[:1], 40.0)
        found = self.verdict()["looks"][0]
        self.assertEqual((found["trades"], found["total_usd"]), (1, 40.0))
        self.assertAlmostEqual(found["t"], 1.0)

    def test_open_trade_makes_the_look_wait(self):
        self.bars(SESSIONS[:40])
        self.trades(SESSIONS[:39], 10.0)
        self.trades(SESSIONS[39:40], 0, status="open")
        out = self.verdict()
        self.assertEqual((out["verdict"], out["waiting_for_open_trade"]),
                         ("COLLECTING", True))


class TestStrictCount(Case):
    def base(self, **change):
        self.bars(SESSIONS[:80])
        self.trades(SESSIONS[:80], 30.0, **change)
        return self.verdict()["looks"][-1]

    def test_two_usd_per_trade_and_the_two_best_sessions(self):
        self.bars(SESSIONS[:40])
        self.trades(SESSIONS[:40], [500.0, 400.0] + [10.0] * 38)
        self.assertEqual(self.verdict()["looks"][0]["strict_total_usd"],
                         38 * 8.0)

    def test_two_lucky_sessions_cannot_pass(self):
        self.bars(SESSIONS[:80])
        self.trades(SESSIONS[:80], [3.0] * 78 + [4.0, 4.0])
        self.assertEqual(self.verdict()["verdict"], "PASS")
        self.setUp()
        self.bars(SESSIONS[:80])
        self.trades(SESSIONS[:80], [1.9] * 78 + [4.0, 4.0])
        found = self.verdict()["looks"][-1]
        self.assertGreater(found["t"], rule.BOUNDARY)
        self.assertEqual(found["result"], "CONTINUE")

    def test_old_exit_quote_is_worth_nothing_in_the_strict_count(self):
        cost = 190.65
        for age, each in ((60.0, 28.0), (60.1, -cost - 2)):
            with self.subTest(age=age):
                self.setUp()
                found = self.base(age=age)
                self.assertEqual(found["total_usd"], 30.0 * found["sessions"])
                self.assertAlmostEqual(found["strict_total_usd"],
                                       each * (found["sessions"] - 2),
                                       places=2)

    def test_no_exit_price_loses_the_whole_cost(self):
        self.bars(SESSIONS[:40])
        self.trades(SESSIONS[:39], 10.0)
        self.trades(SESSIONS[39:40], 0, status="unpriced")
        self.assertEqual(self.verdict()["looks"][0]["total_usd"],
                         390.0 - 190.65)

    def test_uncounted_sessions_enter_only_the_strict_count(self):
        self.bars(SESSIONS[1:81])
        self.trades(SESSIONS[1:81], 30.0)
        self.trades(SESSIONS[:1], -5000.0)
        found = self.verdict()["looks"][-1]
        self.assertEqual((found["total_usd"], found["result"]),
                         (2400.0, "CONTINUE"))
        self.assertEqual(found["strict_total_usd"], 78 * 28.0 - 5002.0)


class TestData(Case):
    def test_missing_live_prices_make_it_invalid_before_anything_else(self):
        for missing, expected in ((10, "STOP"), (11, "INVALID")):
            with self.subTest(missing=missing):
                self.setUp()
                self.bars(SESSIONS[:40])
                self.trades(SESSIONS[:40], -10.0)
                self.signals(SESSIONS[:5], "no_live_option", minute=700)
                self.signals(SESSIONS[5:missing], "not_on_time", "no_price",
                             "QQQ", 700)
                self.assertEqual(self.verdict()["verdict"], expected)

    def test_other_labels_and_iwm_are_not_missing_prices(self):
        self.bars(SESSIONS[:40])
        self.trades(SESSIONS[:40], 10.0)
        self.signals(SESSIONS[:40], "position_open", minute=700)
        self.signals(SESSIONS[:40], "not_on_time", "late", minute=710)
        self.signals(SESSIONS[:40], "not_on_time", "no_price", "IWM", 720)
        self.assertEqual(self.verdict()["looks"][0]["priced_share"], 1.0)

    def test_new_paper_rules_end_the_count(self):
        self.bars(SESSIONS[:80])
        self.trades(SESSIONS[:80], 30.0)
        self.signals(SESSIONS[50:51], minute=700, version="other")
        out = self.verdict()
        self.assertEqual((out["counted_sessions"], out["verdict"]),
                         (50, "CONTINUE"))
        self.assertIn("changed", rule.text(out))

    def test_it_judges_the_rules_now_being_recorded(self):
        self.assertEqual(rule.PAPER_VERSION, lp.DEFINITION_VERSION)

    def test_command_reads_only(self):
        self.bars(SESSIONS[:2])

        def digest():
            return [hashlib.sha256(Path(p).read_bytes()).hexdigest()
                    for p in (self.ledger, self.paper)]
        before, shown = digest(), io.StringIO()
        with contextlib.redirect_stdout(shown):
            self.assertEqual(live_space.main(
                ["verdict", "--home", self.home]), 0)
        self.assertEqual(digest(), before)
        self.assertIn("COLLECTING", shown.getvalue())


if __name__ == "__main__":
    unittest.main()

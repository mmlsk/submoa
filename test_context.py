import contextlib
import io
import json
import math
import os
import sqlite3
import tempfile
import unittest
import urllib.error
from datetime import date, datetime, timedelta, timezone
from unittest import mock

import context
import events
import live_forward as lf
import live_modules
import live_page
import module_ledger as ml
import regime
import scanner
from scanner import Bar

BARS = scanner.demo_bars(days=23)
DAY = BARS[-1].ts.date()


def bar(minute, open_, high, low, close, volume=1000.0, day=date(2027, 1, 4)):
    return Bar(datetime(day.year, day.month, day.day, 9, 30)
               + timedelta(minutes=minute), open_, high, low, close, volume)


def flat(day, start=0, end=390, price=100.0, volume=1000.0, step=5):
    return [bar(m, price, price + 0.1, price - 0.1, price, volume, day)
            for m in range(start, end, step)]


def sessions(count, last=date(2027, 1, 29), **more):
    """Quiet sessions ending on `last`, weekdays only."""
    days, day = [], last
    while len(days) < count:
        if day.weekday() < 5:
            days.append(day)
        day -= timedelta(days=1)
    return [b for day in reversed(days) for b in flat(day, **more)]


def shifted(bars, by):
    return [Bar(b.ts, b.open + by, b.high + by, b.low + by, b.close + by,
                b.volume) for b in bars]


class TestEvents(unittest.TestCase):
    def test_every_year_is_whole(self):
        for name, days in events.LISTED.items():
            by_year = {}
            for day in days:
                by_year[day.year] = by_year.get(day.year, 0) + 1
            self.assertEqual(sorted(by_year), [2024, 2025, 2026, 2027])
            for year, count in by_year.items():
                # the 2025 lapse in appropriations cost one of each
                self.assertEqual(count, 8 if name == "fomc" else
                                 11 if year == 2025 else 12, (name, year))
            self.assertFalse([d for d in days if d.weekday() > 4])
        closed = [d for days in events.LISTED.values() for d in days
                  if not lf._is_session_day(d)]
        self.assertEqual(closed, [date(2026, 4, 3)])    # Good Friday

    def test_a_day(self):
        self.assertEqual(events.on(date(2024, 3, 20)), ["fomc"])
        self.assertEqual(events.on(date(2025, 10, 24)), ["cpi"])
        self.assertEqual(events.on(date(2027, 1, 8)), ["jobs"])
        self.assertEqual(events.on(date(2027, 1, 15)), ["opex"])
        self.assertEqual(events.on(date(2027, 1, 5)), [])
        self.assertEqual(events.third_friday(2027, 10), date(2027, 10, 15))

    def test_the_calendar_says_where_it_ends(self):
        self.assertIsNone(events.on(date(2028, 1, 3)))
        self.assertIsNone(events.on(date(2023, 12, 29)))
        told = events.read(date(2028, 1, 3), 600)
        self.assertIsNone(told["events"])
        self.assertIn("2027-12-31", told["reason"])

    def test_an_event_is_out_once_its_time_has_come(self):
        fed = date(2027, 1, 27)
        self.assertEqual(events.read(fed, 13 * 60 + 55)["out"], [])
        self.assertEqual(events.read(fed, 14 * 60)["out"], ["fomc"])
        self.assertEqual(events.read(date(2027, 1, 8), 9 * 60 + 35)["out"],
                         ["jobs"])
        self.assertEqual(events.read(date(2027, 1, 15), 600),
                         {"definition": events.DEFINITION,
                          "events": ["opex"], "out": []})


class TestBars(unittest.TestCase):
    def test_wider_bars(self):
        five = [bar(0, 10, 12, 9, 11, 100), bar(5, 11, 15, 10, 14, 200),
                bar(10, 14, 14, 8, 9, 300), bar(15, 9, 10, 9, 10),
                bar(20, 10, 11, 10, 11)]
        got = context.wider(five, 15)
        self.assertEqual(got, [Bar(five[0].ts, 10, 15, 8, 9, 600)])
        self.assertEqual(len(context.wider(five + [bar(25, 1, 1, 1, 1)], 15)),
                         2)

    def test_a_bucket_with_a_missing_bar_is_left_out(self):
        five = flat(date(2027, 1, 4), 0, 45)
        del five[4]
        self.assertEqual([b.ts.minute for b in context.wider(five, 15)],
                         [30, 0])

    def test_an_early_close_keeps_its_last_bucket(self):
        got = context.wider(flat(date(2027, 1, 4), 0, 210), 15)
        self.assertEqual((len(got), got[-1].ts.hour, got[-1].ts.minute),
                         (14, 12, 45))

    def test_what_was_complete_when_a_bar_closed(self):
        at = datetime(2027, 1, 4, 10, 0)
        for minute, minutes, known in ((7, 1, 0), (4, 1, 0), (5, 5, 5),
                                       (0, 15, 10), (9, 1, 5)):
            self.assertEqual(
                context.known_at(at + timedelta(minutes=minute), minutes),
                at + timedelta(minutes=known))
        self.assertEqual(context.known_at(datetime(2027, 1, 4, 9, 31), 1),
                         datetime(2027, 1, 4, 9, 25))   # nothing yet


class TestAgreement(unittest.TestCase):
    def day(self, closes):
        return [bar(5 * i, 100, max(100, c) + .1, min(100, c) - .1, c)
                for i, c in enumerate(closes)]

    def test_sides(self):
        got = context.sides(self.day([100, 101, 99, 100.0]), date(2027, 1, 4))
        self.assertEqual(list(got.values())[1:3], [1, -1])
        self.assertEqual(list(got.values())[0], 0)

    def test_all_agree_fires_when_the_shared_side_turns_on(self):
        own = sessions(12) + self.day([100, 101, 102, 99, 98, 101])
        other = sessions(12) + self.day([100, 101, 99, 99, 98, 101])
        got = [f for f in context.fires(own, own[-1].ts.date(), [other])
               if f["module"] == "all_agree"]
        self.assertEqual([(f["signal_ts"][11:16], f["direction"])
                          for f in got],
                         [("09:35", "CALL"), ("09:45", "PUT"),
                          ("09:55", "CALL")])
        self.assertGreater(got[0]["atr"], 0)

    def test_nothing_to_agree_with(self):
        own = sessions(12) + self.day([100, 101, 102, 99])
        day = own[-1].ts.date()
        self.assertFalse([f for f in context.fires(own, day)
                          if f["module"] == "all_agree"])
        gone = sessions(12)         # the other ETF has no bar today
        self.assertFalse([f for f in context.fires(own, day, [gone])
                          if f["module"] == "all_agree"])

    def test_the_note_counts_the_others_on_the_entrys_side(self):
        own = self.day([100, 101, 102, 103])
        up, down = self.day([100, 101, 102, 103]), self.day([100, 99, 98, 97])
        theirs = context.together(own, [up, down], date(2027, 1, 4))[1]
        at = own[2].ts
        self.assertEqual(context.note(at, 5, "CALL", theirs)["agree"], 1)
        self.assertEqual(context.note(at, 5, "PUT", theirs)["agree"], 1)
        told = context.note(at + timedelta(minutes=3), 1, "CALL", theirs)
        self.assertEqual((told["agree"], told["of"], told["events"]),
                         (1, 2, []))
        first = context.note(own[0].ts, 1, "CALL", theirs)
        self.assertEqual((first["agree"], first["of"]), (0, 0))


class TestFirstBar(unittest.TestCase):
    def fires(self, today, before=12, name="rvol_orb", others=()):
        bars = sessions(before, today[0].ts.date() - timedelta(days=1)) \
            + today
        return [f for f in context.fires(bars, today[0].ts.date(), others)
                if f["module"] == name]

    def test_a_first_bar_on_unusual_volume(self):
        day = date(2027, 2, 2)
        up = [bar(0, 100, 101, 99.9, 100.8, 1000.0, day)]
        got = self.fires(up)
        self.assertEqual([(f["direction"], f["signal_ts"][11:16])
                          for f in got], [("CALL", "09:30")])
        down = [bar(0, 100, 100.1, 99, 99.2, 5000.0, day)]
        self.assertEqual(self.fires(down)[0]["direction"], "PUT")

    def test_it_stays_silent(self):
        day = date(2027, 2, 2)
        quiet = [bar(0, 100, 101, 99.9, 100.8, 999.0, day)]
        self.assertEqual(self.fires(quiet), [])
        doji = [bar(0, 100, 101, 99, 100, 5000.0, day)]
        self.assertEqual(self.fires(doji), [])
        busy = [bar(0, 100, 101, 99.9, 100.8, 5000.0, day)]
        self.assertEqual(self.fires(busy, before=context.MIN_DAYS - 1), [])
        self.assertEqual(len(self.fires(busy, before=context.MIN_DAYS)), 1)
        later = [bar(0, 100, 100.1, 99.9, 100, 10.0, day),
                 bar(5, 100, 101, 99.9, 100.8, 9000.0, day)]
        self.assertEqual(self.fires(later), [])

    def test_the_first_bar_after_a_release(self):
        jobs = date(2027, 1, 8)
        got = self.fires([bar(0, 100, 100.1, 99, 99.2, 10.0, jobs)],
                         name="event_orb")
        self.assertEqual([(f["direction"], f["signal_ts"][11:16])
                          for f in got], [("PUT", "09:30")])
        fed = date(2027, 1, 27)
        today = flat(fed, 0, 270) + [bar(270, 100, 101, 99.9, 100.8, 1, fed),
                                     bar(275, 100.8, 102, 100, 101.9, 1, fed)]
        got = self.fires(today, name="event_orb")
        self.assertEqual([(f["direction"], f["signal_ts"][11:16])
                          for f in got], [("CALL", "14:00")])
        plain = date(2027, 1, 5)
        self.assertEqual(self.fires(
            [bar(0, 100, 101, 99.9, 100.8, 1, plain)], name="event_orb"), [])

    def test_nothing_after_its_own_bar_is_used(self):
        other = [Bar(b.ts, b.open, b.high + 1, b.low - 1,
                     b.close + math.sin(i), b.volume)
                 for i, b in enumerate(BARS)]    # agrees on and off
        whole = context.fires(BARS, DAY, [other])
        self.assertGreater(len(whole), 3)
        for cut in (len(BARS) - 60, len(BARS) - 31, len(BARS) - 2):
            last = BARS[cut - 1].ts.isoformat()
            self.assertEqual(context.fires(BARS[:cut], DAY, [other[:cut]]),
                             [f for f in whole if f["signal_ts"] <= last])


class TestTimeframes(unittest.TestCase):
    def test_the_last_bar_an_entry_may_use(self):
        for close, minutes, start in ((960, 5, 945), (960, 15, 930),
                                      (960, 1, 949), (780, 5, 765),
                                      (780, 15, 750), (780, 1, 769)):
            self.assertEqual(ml.last_start(close, minutes), start)

    def fire(self, minutes, minute=0):
        return {"module": "orb", "direction": "CALL", "atr": 5.0,
                "timeframe": minutes,
                "signal_ts": bar(minute, 1, 1, 1, 1).ts.isoformat()}

    def test_fifteen_minute_results(self):
        session = flat(date(2027, 1, 4), step=15)
        session[4] = bar(60, 100, 100.4, 99.9, 100.3)
        session[-2] = bar(360, 100, 100.6, 99.9, 100.5)     # ends 15:45
        session[-1] = bar(375, 100, 109, 100, 109)          # not used
        got = ml.outcome(self.fire(15), session)
        self.assertEqual((got["status"], got["barrier"], got["bars_held"]),
                         ("closed", "TIME", 24))
        self.assertAlmostEqual(got["bp_60"], 30.0)
        self.assertAlmostEqual(got["bp_close"], 50.0)
        self.assertEqual(got["through"][11:16], "15:30")
        self.assertEqual(ml.outcome(self.fire(15), session[:-2])["status"],
                         "open")
        self.assertEqual(ml.outcome(self.fire(15, 360), session)["status"],
                         "no_entry")

    def test_one_minute_results(self):
        session = flat(date(2027, 1, 4), step=1)
        session[60] = bar(60, 100, 100.4, 99.9, 100.3)
        session[380] = bar(380, 100, 100.6, 99.9, 100.5)    # ends 15:51
        session[379] = bar(379, 100, 100.3, 99.9, 100.2)    # ends 15:50
        got = ml.outcome(self.fire(1), session)
        self.assertAlmostEqual(got["bp_60"], 30.0)
        self.assertAlmostEqual(got["bp_close"], 20.0)
        self.assertEqual(got["bars_held"], 379)
        gap = session[:1] + session[2:]
        self.assertEqual(ml.outcome(self.fire(1), gap)["status"], "no_entry")

    def test_the_opening_range_stays_fifteen_minutes(self):
        seen = []

        def scan(bars, cfg, state_out=None):
            seen.append((cfg.orb_bars, cfg.min_score))
            return []
        with mock.patch.object(scanner, "scan", scan):
            for minutes in ml.TIMEFRAMES:
                ml.fires(BARS, None, minutes, BARS)
        self.assertEqual(seen, [(15, 99.0), (3, 99.0), (1, 99.0)])

    def test_wider_bars_take_the_regime_from_five_minute_bars(self):
        wide = context.wider(BARS, 15)
        got = ml.fires(wide, None, 15, BARS)
        self.assertGreater(len(got), 5)
        readings = regime.read(BARS)
        for fire in got:
            at = datetime.fromisoformat(fire["signal_ts"]) \
                + timedelta(minutes=10)
            self.assertEqual(fire["regime"], readings[at])
            self.assertEqual(fire["timeframe"], 15)
        self.assertFalse({f["module"] for f in got}
                         & {ml.NOISE, *context.MODULES})

    def test_without_five_minute_bars_the_regime_is_unknown(self):
        got = ml.fires(context.wider(BARS, 15), None, 15)
        self.assertEqual({f["regime"]["label"] for f in got}, {"unknown"})
        self.assertIn("no 5-minute bars", got[0]["regime"]["reason"])
        self.assertIn("reason", got[0]["context"])

    def test_wider_bars_use_nothing_after_their_own_bar(self):
        whole = ml.fires(context.wider(BARS, 15), None, 15, BARS)
        for cut in (len(BARS) - 58, len(BARS) - 30, len(BARS) - 3):
            part = BARS[:cut]
            wide = context.wider(part, 15)
            last = wide[-1].ts.isoformat()
            self.assertEqual(
                ml.fires(wide, None, 15, part),
                [f for f in whole if f["signal_ts"] <= last])


class TestLedger(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = os.path.join(folder.name, "modules.db")

    def rows(self, where="1"):
        conn = sqlite3.connect(self.path)
        conn.row_factory = sqlite3.Row
        with contextlib.closing(conn):
            return [dict(r) for r in conn.execute(
                f"SELECT * FROM fires WHERE {where} ORDER BY id")]

    def test_each_timeframe_is_late_by_its_own_bars(self):
        fired = {f["signal_ts"] for f in ml.fires(
            context.wider(BARS, 15), None, 15, BARS)}
        cut = next(c for c in range(len(BARS), 0, -3)   # a bar just closed
                   if context.wider(BARS[:c], 15)[-1].ts.isoformat() in fired)
        five = BARS[:cut]
        wide = context.wider(five, 15)
        now = five[-1].ts + timedelta(minutes=6)    # a minute after both
        told = ml.run_pass(self.path, "SPY", {5: five, 15: wide}, now)
        self.assertEqual(told["errors"], {})
        for minutes, newest in ((5, five[-1]), (15, wide[-1])):
            rows = self.rows(f"timeframe={minutes}")
            for row in rows:
                self.assertEqual(
                    row["late"], int(row["signal_ts"]
                                     != newest.ts.isoformat()))
        self.assertIn(0, {row["late"] for row in rows})
        ml.run_pass(self.path, "SPY", {15: wide}, now + timedelta(minutes=5))
        self.assertEqual(len(self.rows("timeframe=15")), len(rows))
        other = self.path + ".later"        # the same bar, seen too late
        ml.run_pass(other, "SPY", {15: wide}, now + timedelta(minutes=5))
        self.path = other
        self.assertEqual({row["late"] for row in self.rows()}, {1})

    def test_the_same_bar_start_is_kept_for_each_timeframe(self):
        conn = ml.connect(self.path)
        with contextlib.closing(conn), conn:
            for minutes in (5, 15, 5):
                conn.execute(
                    "INSERT OR IGNORE INTO fires (definition,module,symbol,"
                    "direction,timeframe,signal_ts,recorded_at,late,price,"
                    "atr,regime,regime_detail,context) VALUES "
                    "('d','orb','SPY','CALL',?,'t','n',0,1,1,'range','{}',"
                    "'{}')", (minutes,))
        self.assertEqual([r["timeframe"] for r in self.rows()], [5, 15])

    def test_one_timeframe_failing_leaves_the_others(self):
        now = BARS[-1].ts + timedelta(minutes=6)
        told = ml.run_pass(self.path, "SPY",
                           {1: [], 5: BARS, 15: "not bars"}, now)
        self.assertEqual(sorted(told["errors"]), [1, 15])
        self.assertIn("no bars", told["errors"][1])
        self.assertGreater(told["new"], 20)
        self.assertEqual({r["timeframe"] for r in self.rows()}, {5})

    def test_the_first_ledger_is_kept_and_carried_over(self):
        conn = sqlite3.connect(self.path)
        with contextlib.closing(conn), conn:
            conn.executescript("""
                CREATE TABLE fires (
                  id INTEGER PRIMARY KEY, definition TEXT NOT NULL,
                  software TEXT, module TEXT NOT NULL, symbol TEXT NOT NULL,
                  direction TEXT NOT NULL, signal_ts TEXT NOT NULL,
                  recorded_at TEXT NOT NULL, late INTEGER NOT NULL,
                  price REAL NOT NULL, atr REAL NOT NULL, call_score REAL,
                  put_score REAL, regime TEXT NOT NULL,
                  regime_detail TEXT NOT NULL,
                  status TEXT NOT NULL DEFAULT 'open', entry REAL, stop REAL,
                  target REAL, barrier TEXT, r REAL, bars_held INTEGER,
                  bp_60 REAL, bp_close REAL, through TEXT,
                  UNIQUE (module, symbol, direction, signal_ts));
                INSERT INTO fires (definition,software,module,symbol,
                  direction,signal_ts,recorded_at,late,price,atr,regime,
                  regime_detail,status,entry,barrier,r,bp_60,bp_close)
                VALUES ('modules_v1_2027-01-01','2.2.0','fvg','SPY','CALL',
                  '2026-12-31T10:00:00-05:00','n',0,680,1,'range','{}',
                  'closed',680.5,'TP',1.0,3.5,7.0);""")
        for _ in range(2):                      # the second time is a no-op
            ml.connect(self.path).close()
        row, = ml.read(self.path)
        self.assertEqual((row["timeframe"], row["definition"], row["r"],
                          row["bp_close"], row["software"]),
                         (5, "modules_v1_2027-01-01", 1.0, 7.0, "2.2.0"))
        self.assertEqual(ml.known(row)["others"], "unknown")
        conn = sqlite3.connect(self.path)
        with contextlib.closing(conn):
            self.assertEqual(conn.execute(
                "SELECT COUNT(*) FROM fires_v1").fetchone()[0], 1)
        self.assertEqual(ml.counts(self.path), {"closed": 1, "late": 0})
        self.assertIsNone(row["bp_run"])

    def test_a_ledger_without_the_small_stop_gains_its_columns(self):
        before = ml.SCHEMA.replace(
            "  bp_run REAL,                      -- stop half an ATR away,"
            " no target\n", "").replace(
            "  worst_bp REAL,                    -- largest move against "
            "the entry\n", "")
        self.assertNotIn("bp_run", before)
        conn = sqlite3.connect(self.path)
        with contextlib.closing(conn), conn:
            conn.executescript(before)
            conn.execute(
                "INSERT INTO fires (definition,module,symbol,direction,"
                "timeframe,signal_ts,recorded_at,late,price,atr,regime,"
                "regime_detail,context,status,r,bp_close) VALUES "
                "('modules_v2_2027-01-01','orb','SPY','CALL',15,"
                "'2026-12-31T10:00:00-05:00','n',0,680,1,'range','{}','{}',"
                "'closed',1.0,7.0)")
        for _ in range(2):
            ml.connect(self.path).close()
        row, = ml.read(self.path)
        self.assertEqual((row["r"], row["bp_close"], row["bp_run"],
                          row["worst_bp"], row["definition"]),
                         (1.0, 7.0, None, None, "modules_v2_2027-01-01"))
        self.assertIsNone(ml.figures([row])["bp_run"])

    def test_the_page_gets_rounded_figures(self):
        now = BARS[-1].ts + timedelta(minutes=6)
        for cut in range(len(BARS) - 40, len(BARS) + 1):
            ml.run_pass(self.path, "SPY", {5: BARS[:cut]},
                        BARS[cut - 1].ts + timedelta(minutes=6))
        told = live_page.modules(self.path, now)
        json.dumps(told)
        self.assertEqual(told["definition"], ml.DEFINITION)
        self.assertEqual([f["minutes"] for f in told["timeframes"]], [5])
        frame = told["timeframes"][0]
        self.assertEqual(told["entries"],
                         sum(m["entries"] for m in frame["modules"]))
        self.assertEqual(told["sessions"], 1)
        self.assertGreater(told["recorded"]["late"], 0)
        self.assertEqual([c["name"] for c in told["watch"]],
                         [c["name"] for c in ml.WATCH])
        for row in frame["modules"] + frame["known"]:
            self.assertIn("marked", row)
            self.assertEqual(round(row["cautious_win_rate"], 4),
                             row["cautious_win_rate"])


class TestLive(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = os.path.join(folder.name, "modules.db")
        self.now = BARS[-1].ts + timedelta(minutes=6)
        self.asked = []
        switch = mock.patch.dict(os.environ, {"MINUTE_BARS": "on"})
        switch.start()
        self.addCleanup(switch.stop)

    def ones(self, symbol):
        self.asked.append(symbol)
        return [Bar(b.ts + timedelta(minutes=i), b.open, b.high, b.low,
                    b.close, b.volume / 5) for b in BARS[-390:]
                for i in range(5)]

    def frames(self):
        conn = sqlite3.connect(self.path)
        with contextlib.closing(conn):
            return dict(conn.execute(
                "SELECT timeframe, COUNT(*) FROM fires GROUP BY 1"))

    def test_three_timeframes_and_the_other_etfs(self):
        seen = {"SPY": BARS, "QQQ": shifted(BARS, 7.0)}
        told, paused = live_modules.run(self.path, seen, self.now, "9.9.9",
                                        self.ones)
        self.assertIsNone(paused)
        self.assertEqual(self.asked, ["SPY", "QQQ"])
        self.assertEqual({s: t["errors"] for s, t in told.items()},
                         {"SPY": {}, "QQQ": {}})
        self.assertEqual(sorted(self.frames()), [1, 5, 15])
        conn = sqlite3.connect(self.path)
        with contextlib.closing(conn):
            notes = [json.loads(n) for n, in conn.execute(
                "SELECT context FROM fires WHERE timeframe=5")]
            names = {n for n, in conn.execute(
                "SELECT DISTINCT module FROM fires")}
        self.assertEqual({n["of"] for n in notes}, {1})
        self.assertIn("all_agree", names)

    def test_a_refusal_stops_only_the_one_minute_bars_for_an_hour(self):
        def refused(symbol):
            self.asked.append(symbol)
            error = urllib.error.HTTPError("u", 429, "Too Many", {}, None)
            self.addCleanup(error.close)
            raise error
        seen = {"SPY": BARS, "QQQ": BARS}
        told, paused = live_modules.run(self.path, seen, self.now, "1",
                                        refused)
        self.assertEqual(self.asked, ["SPY"])       # QQQ was not asked
        self.assertEqual(paused, self.now + live_modules.PAUSE)
        self.assertIn("429", told["SPY"]["errors"][1])
        self.assertEqual(told["QQQ"]["errors"], {})
        self.assertEqual(sorted(self.frames()), [5, 15])
        again = live_modules.run(self.path, seen, self.now
                                 + timedelta(minutes=59), "1", refused,
                                 paused)[1]
        self.assertEqual((self.asked, again), (["SPY"], paused))
        live_modules.run(self.path, seen, self.now + timedelta(minutes=61),
                         "1", self.ones, paused)
        self.assertEqual(self.asked, ["SPY", "SPY", "QQQ"])

    def test_another_fault_is_named_and_tried_again(self):
        def broken(symbol):
            raise ValueError("empty Yahoo response")
        told, paused = live_modules.run(
            self.path, {"SPY": BARS}, self.now, "1", broken)
        self.assertIsNone(paused)
        self.assertIn("empty Yahoo", told["SPY"]["errors"][1])
        self.assertGreater(told["SPY"]["new"], 20)

    def test_one_minute_bars_are_fetched_only_when_switched_on(self):
        for value in ("off", "", "yes"):
            with mock.patch.dict(os.environ, {"MINUTE_BARS": value}):
                live_modules.run(self.path, {"SPY": BARS}, self.now, "1",
                                 self.ones)
        live_modules.run(self.path, {"SPY": BARS}, self.now, "1", None)
        self.assertEqual((self.asked, sorted(self.frames())), ([], [5, 15]))

    def test_a_broken_ledger_is_told_for_each_etf(self):
        with open(self.path, "w") as handle:
            handle.write("not a database")
        told, _ = live_modules.run(self.path, {"SPY": BARS, "QQQ": BARS},
                                   self.now, "1", None)
        self.assertEqual([sorted(t["errors"]) for t in told.values()],
                         [["all"], ["all"]])

    def test_yahoo_minute_bars_are_completed_and_regular(self):
        now = datetime(2027, 1, 5, 15, 3, 30, tzinfo=timezone.utc)  # 10:03 ET
        at = [datetime(2027, 1, 5, 14, m, tzinfo=timezone.utc)
              for m in (29, 30, 31)] + [
            datetime(2027, 1, 5, 15, m, tzinfo=timezone.utc)
            for m in (1, 2, 3)]
        quote = {"open": [1, 2, 3, None, 5, 6], "high": [1, 2, 3, 4, 5, 6],
                 "low": [1, 2, 3, 4, 5, 6], "close": [1, 2, 3, 4, 5, 6],
                 "volume": [9, None, 9, 9, 9, 9]}
        body = json.dumps({"chart": {"result": [{
            "timestamp": [int(a.timestamp()) for a in at],
            "indicators": {"quote": [quote]}}]}}).encode()
        with mock.patch("urllib.request.urlopen",
                        return_value=io.BytesIO(body)) as asked:
            got = live_modules.minute_bars("SPY", now=now)
        self.assertIn("interval=1m&range=5d", asked.call_args.args[0].full_url)
        self.assertEqual([(b.ts.hour, b.ts.minute, b.close, b.volume)
                          for b in got],
                         [(9, 30, 2.0, 0.0), (9, 31, 3.0, 9.0),
                          (10, 2, 5.0, 9.0)])
        with mock.patch("urllib.request.urlopen", return_value=io.BytesIO(
                b'{"chart": {"result": null}}')), \
                self.assertRaises(ValueError):
            live_modules.minute_bars("SPY")


if __name__ == "__main__":
    unittest.main()

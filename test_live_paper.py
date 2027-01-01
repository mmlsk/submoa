import hashlib
import json
import os
import sqlite3
import tempfile
import unittest
import urllib.error
from datetime import date, datetime, timedelta, timezone

import live_forward as lf
import live_paper as lp

DAY = date(2027, 1, 5)
ET = lf.ET


def at(hour, minute, second=0, day=DAY):
    return datetime(day.year, day.month, day.day, hour, minute, second,
                    tzinfo=ET)


def raw(bid, ask, stamp, **extra):
    local = stamp.astimezone(timezone(timedelta(hours=-5)))
    text = local.replace(tzinfo=None).isoformat()
    return {"bbp": bid, "bap": ask, "bbt": text, "bat": text,
            "UTCOffset": -300, **extra}


class Case(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.ledger = os.path.join(folder.name, "ledger.db")
        self.db = os.path.join(folder.name, "paper.db")
        lf.connect(self.ledger).close()
        self.now, self.asked = at(10, 5, 20), []
        self.spot = {"SPY": 730.0, "QQQ": 669.0, "IWM": 262.0}
        self.option = (1.50, 1.52)
        self.delay = timedelta(0)
        self.override = {}

    def signal(self, symbol="SPY", direction="CALL", ts=None, **change):
        entry = {"SPY": 730.0, "QQQ": 669.0, "IWM": 262.0}[symbol]
        sign = 1 if direction == "CALL" else -1
        row = {"mode": "forward", "symbol": symbol,
               "signal_ts": (ts or at(10, 0)).isoformat(),
               "direction": direction, "score": 9.5, "entry": entry,
               "stop": entry - sign, "tp1": entry + sign,
               "tp2": entry + 2 * sign, "tp3": entry + 3 * sign,
               "recorded_at": self.now.isoformat(), "status": "open",
               **change}
        conn = sqlite3.connect(self.ledger)
        with conn:
            conn.execute(
                f"INSERT INTO signals ({','.join(row)}) VALUES "
                f"({','.join('?' * len(row))})", tuple(row.values()))
        conn.close()

    def resolve(self, status, r=1.0):
        conn = sqlite3.connect(self.ledger)
        with conn:
            conn.execute("UPDATE signals SET status=?,r_multiple=?",
                         (status, r))
        conn.close()

    def quotes(self, tickers):
        """ETF quotes and option pairs that agree with the ETF price."""
        self.asked.append(tickers)
        out, stamp = {}, self.now - self.delay
        for ticker in tickers:
            if ticker in self.override:
                quote = self.override[ticker]
                if quote is not None:
                    out[ticker] = quote
            elif ticker.endswith(".US"):
                spot = self.spot[ticker[:-3]]
                out[ticker] = raw(spot - .01, spot + .01, self.now)
            else:
                bid, ask = self.option
                if ".P" in ticker:     # C - P = spot - strike
                    gap = self.spot[ticker[1:4]] - float(
                        ticker.rsplit("P", 1)[1])
                    bid, ask = bid - gap, ask - gap
                out[ticker] = raw(bid, ask, stamp, iv=20, delta=.5)
        return out

    def step(self, **sources):
        return lp.run_pass(
            self.ledger, self.db, lambda: self.now,
            sources.get("quotes", self.quotes),
            sources.get("vix", lambda: (self.now.isoformat(), 17.0)))

    def table(self, name):
        conn = lp.connect(self.db)
        try:
            return [dict(r) for r in conn.execute(f"SELECT * FROM {name}")]
        finally:
            conn.close()


class TestQuotes(Case):
    def test_contract_names(self):
        self.assertEqual(
            lp.contract_pair("SPY", "PUT", 729.61, date(2027, 1, 4)),
            ("+SPY.04JAN2027.P730", "+SPY.04JAN2027.C730", 730))

    def test_nan_greek_becomes_none_and_offset_is_used(self):
        quote = lp.parse_quote(json.loads(
            '{"bbp":1.0,"bap":1.1,"delta":NaN,"iv":18.3,"UTCOffset":-240,'
            '"bbt":"2027-06-01T10:00:00","bat":"2027-06-01T10:00:30"}'),
            datetime(2027, 6, 1, 14, 0, 40, tzinfo=timezone.utc))
        self.assertIsNone(quote["delta"])
        self.assertEqual((quote["iv"], quote["age"]), (18.3, 10.0))

    def test_quote_without_a_time_is_never_fresh(self):
        quote = lp.parse_quote({"bbp": 1.0, "bap": 1.1}, self.now)
        self.assertFalse(lp._fresh(quote))

    def check_pair(self, call, put, spot=730.0):
        return lp.option_check(
            call and lp.parse_quote(call, self.now),
            put and lp.parse_quote(put, self.now), "CALL", 730, spot,
            self.now, DAY)[0]

    def test_option_status(self):
        good = raw(1.50, 1.52, self.now)
        old = raw(1.50, 1.52, self.now - timedelta(minutes=15))
        self.assertEqual(self.check_pair(good, good), "live")
        self.assertEqual(self.check_pair(None, good), "missing")
        self.assertEqual(self.check_pair(raw(0, .01, self.now), good),
                         "unusable")
        self.assertEqual(self.check_pair(raw(1.6, 1.5, self.now), good),
                         "unusable")
        self.assertEqual(self.check_pair(old, good), "stale")
        self.assertEqual(self.check_pair(good, old), "unverified")

    def test_late_feed_with_current_stamps_is_caught(self):
        good = raw(1.50, 1.52, self.now)
        self.assertEqual(self.check_pair(good, good, spot=731.0),
                         "off_market")


class TestLabels(Case):
    def label(self):
        self.step()
        return self.table("signals")[0]

    def test_on_time_signal_opens_at_the_ask(self):
        self.signal()
        row = self.label()
        self.assertEqual((row["timing"], row["decision"]),
                         ("on_time", "opened"))
        self.assertEqual((row["option_status"], row["vix"]), ("live", 17.0))
        self.assertAlmostEqual(row["lag_minutes"], 0.33)
        self.assertEqual(self.table("positions")[0]["entry_ask"], 1.52)

    def test_price_already_through_target_or_stop(self):
        for spot, timing in ((731.0, "target_hit"), (729.0, "stop_hit")):
            with self.subTest(timing):
                self.setUp()
                self.signal()
                self.spot["SPY"] = spot
                self.assertEqual(self.label()["timing"], timing)
                self.assertEqual(self.table("positions"), [])

    def test_put_directions_are_mirrored(self):
        self.signal(direction="PUT")
        self.spot["SPY"] = 729.0
        self.assertEqual(self.label()["timing"], "target_hit")

    def test_already_resolved_in_the_ledger(self):
        for status, timing in (("TP1", "target_hit"), ("SL", "stop_hit"),
                               ("EOD", "late")):
            with self.subTest(status):
                self.setUp()
                self.signal(status=status)
                self.assertEqual(self.label()["timing"], timing)
                self.assertEqual(self.asked, [])   # nothing left to price

    def test_late(self):
        self.signal()
        self.now = at(10, 10, 1)
        self.assertEqual(self.label()["timing"], "late")

    def test_quote_failure_keeps_the_signal(self):
        self.signal()

        def broken(_):
            raise OSError("down")
        result = self.step(quotes=broken)
        row = self.table("signals")[0]
        self.assertEqual((row["timing"], row["decision"]),
                         ("no_price", "not_on_time"))
        self.assertIn("down", row["note"])
        self.assertEqual(len(result["errors"]), 1)

    def test_delayed_options_open_nothing(self):
        self.signal()
        self.delay = timedelta(minutes=15)
        row = self.label()
        self.assertEqual((row["timing"], row["option_status"],
                          row["decision"]),
                         ("on_time", "stale", "no_live_option"))
        self.assertEqual(self.table("positions"), [])

    def test_vix_failure_does_not_block_the_trade(self):
        self.signal()

        def broken():
            raise ValueError("no VIX")
        self.step(vix=broken)
        row = self.table("signals")[0]
        self.assertEqual((row["decision"], row["vix"]), ("opened", None))

    def test_rerun_changes_nothing(self):
        self.signal()
        self.step()
        before = self.table("signals"), self.table("positions")
        self.step()
        self.assertEqual(before,
                         (self.table("signals"), self.table("positions")))

    def test_ledger_is_never_written(self):
        self.signal()
        with open(self.ledger, "rb") as handle:
            before = hashlib.sha256(handle.read()).hexdigest()
        self.step()
        with open(self.ledger, "rb") as handle:
            self.assertEqual(before,
                             hashlib.sha256(handle.read()).hexdigest())


class TestPositions(Case):
    def test_one_per_etf_and_iwm_is_only_recorded(self):
        for symbol in ("IWM", "QQQ", "SPY"):
            self.signal(symbol)
        self.step()
        self.assertEqual(
            {r["symbol"]: r["decision"] for r in self.table("signals")},
            {"SPY": "opened", "QQQ": "opened", "IWM": "observe_only"})
        self.now = at(10, 10, 20)
        self.signal("SPY", ts=at(10, 5))
        self.assertEqual(self.step()["signals"][0]["decision"],
                         "position_open")
        self.assertEqual([p["symbol"] for p in self.table("positions")],
                         ["SPY", "QQQ"])

    def test_each_position_has_its_own_exit(self):
        self.signal("SPY")
        self.signal("QQQ")
        self.step()
        self.now, self.spot["QQQ"] = at(10, 15, 20), 668.0
        self.assertEqual([(p["symbol"], p["exit_reason"])
                          for p in self.step()["closed"]], [("QQQ", "SL")])
        got = lp.report(self.ledger, self.db)["open_positions"]
        self.assertEqual([(p["symbol"], p["mark"]["spot"], p["best_bid"],
                           p["usd_now"]) for p in got],
                         [("SPY", 730.0, 1.50, -3.3)])

    def test_database_refuses_a_second_one_in_the_same_etf(self):
        self.signal()
        self.step()
        conn = lp.connect(self.db)
        self.addCleanup(conn.close)
        with self.assertRaises(sqlite3.IntegrityError):
            conn.execute(
                "INSERT INTO positions (symbol,signal_ts,direction,ledger_id,"
                "option_ticker,stop,tp1,risk,opened_at,entry_spot,entry_ask)"
                " VALUES ('SPY','x','CALL',2,'x',1,1,1,'x',1,1)")

    def test_a_database_from_the_first_rules_is_taken_over(self):
        conn = lp.connect(self.db)
        with conn:
            conn.executescript(
                "DROP INDEX one_open_per_etf; DROP TABLE twins;"
                "CREATE UNIQUE INDEX one_open_position ON positions(status) "
                "WHERE status='open';")
        conn.close()
        self.signal("SPY")
        self.signal("QQQ")
        self.step()
        self.assertEqual(len(self.table("positions")), 2)

    def test_slot_is_free_again_in_the_pass_that_closes(self):
        self.signal()
        self.step()
        self.now, self.spot["SPY"] = at(10, 15, 20), 731.0
        self.signal("SPY", ts=at(10, 10), entry=731.0, stop=730.0,
                    tp1=732.0)
        self.step()
        self.assertEqual([p["status"] for p in self.table("positions")],
                         ["closed", "open"])


class TestExpiry(Case):
    def test_next_session_day_skips_weekends_and_holidays(self):
        for day, end in ((date(2026, 12, 31), date(2027, 1, 4)),
                         (date(2027, 1, 5), date(2027, 1, 6)),
                         (date(2027, 1, 15), date(2027, 1, 19)),
                         (date(2027, 3, 25), date(2027, 3, 29))):
            self.assertEqual(lp.expiry(day), end)

    def test_it_is_one_to_four_days_away_all_year(self):
        for n in range(365):
            day = date(2027, 1, 1) + timedelta(n)
            if lp._is_session_day(day):
                self.assertIn((lp.expiry(day) - day).days, (1, 2, 3, 4))

    def test_expiry_is_read_from_the_contract_name(self):
        for day in (date(2027, 1, 4), date(2027, 12, 31)):
            self.assertEqual(lp.expires(lp.contract_pair(
                "QQQ", "PUT", 669.0, day)[0]), day)

    def test_position_is_in_the_next_expiry_and_its_twin_in_todays(self):
        self.signal()
        self.step()
        self.assertEqual(self.table("positions")[0]["option_ticker"],
                         "+SPY.06JAN2027.C730")
        twin = self.table("twins")[0]
        self.assertEqual((twin["option_ticker"], twin["option_status"],
                          twin["entry_ask"]),
                         ("+SPY.05JAN2027.C730", "live", 1.52))


class TestTwin(Case):
    TWIN = "+SPY.05JAN2027.C730"

    def test_both_are_sold_in_the_same_pass(self):
        self.signal()
        self.step()
        self.now, self.spot["SPY"], self.option = at(10, 20), 731.0, (2, 2.02)
        self.override[self.TWIN] = raw(2.30, 2.31, self.now)
        self.step()
        self.assertAlmostEqual(self.table("positions")[0]["pnl_usd"], 46.7)
        self.assertAlmostEqual(self.table("twins")[0]["pnl_usd"], 76.7)
        self.assertEqual(
            lp.report(self.ledger, self.db)["beside_same_day"],
            {"pairs": 1, "next_day_usd": 46.7, "same_day_usd": 76.7})

    def test_a_twin_without_a_price_never_touches_the_position(self):
        self.override[self.TWIN] = None
        self.signal()
        self.step()
        self.assertEqual((self.table("twins")[0]["option_status"],
                          self.table("twins")[0]["entry_ask"]),
                         ("missing", None))
        self.now, self.spot["SPY"] = at(10, 20), 731.0
        self.step()
        self.assertEqual(self.table("positions")[0]["status"], "closed")
        self.assertEqual(lp.report(self.ledger, self.db)
                         ["beside_same_day"]["pairs"], 0)

    def test_a_good_twin_does_not_open_a_position_on_its_own(self):
        self.override["+SPY.06JAN2027.C730"] = None
        self.signal()
        self.assertEqual(self.step()["signals"][0]["decision"],
                         "no_live_option")
        self.assertEqual(self.table("twins"), [])


class TestExits(Case):
    def setUp(self):
        super().setUp()
        self.signal()
        self.step()
        self.now = at(10, 20)

    def position(self):
        self.step()
        return self.table("positions")[0]

    def test_target_sells_at_the_bid_after_commission(self):
        self.spot["SPY"], self.option = 731.0, (2.10, 2.12)
        got = self.position()
        self.assertEqual((got["status"], got["exit_reason"],
                          got["exit_bid"]), ("closed", "TP1", 2.10))
        self.assertAlmostEqual(got["pnl_usd"], 210 - .65 - 152 - .65)
        self.assertAlmostEqual(got["premium_return"], 56.7 / 152.65, 4)
        self.assertAlmostEqual(got["move_r"], 1.0)

    def test_stop(self):
        self.spot["SPY"], self.option = 729.0, (1.00, 1.02)
        got = self.position()
        self.assertEqual(got["exit_reason"], "SL")
        self.assertLess(got["pnl_usd"], 0)

    def test_level_touched_between_passes(self):
        self.resolve("TP1")
        self.assertEqual(self.position()["exit_reason"], "TP1")

    def test_time_exit_and_early_close(self):
        self.now = at(15, 49, 59)
        self.assertEqual(self.position()["status"], "open")
        self.now = at(15, 50)
        self.assertEqual(self.position()["exit_reason"], "TIME")
        self.setUp()
        early = date(2027, 11, 26)
        conn = lp.connect(self.db)
        with conn:
            conn.execute("UPDATE positions SET signal_ts=?",
                         (at(10, 0, day=early).isoformat(),))
        conn.close()
        self.now = at(12, 50, day=early)
        self.assertEqual(self.position()["exit_reason"], "TIME")

    def test_worthless_option_is_a_full_loss_even_if_its_quote_is_old(self):
        ticker = self.table("positions")[0]["option_ticker"]
        self.override[ticker] = raw(0, .01, self.now)
        self.now, self.spot["SPY"] = at(15, 50), 728.0
        got = self.position()
        self.assertEqual((got["status"], got["premium_return"]),
                         ("closed", -1.0))
        self.assertAlmostEqual(got["pnl_usd"], -152.65)
        self.assertGreater(got["exit_age_s"], lp.MAX_QUOTE_AGE)
        report = lp.report(self.ledger, self.db)
        self.assertEqual(report["paper"]["old_exit_quote"], 1)

    def test_missing_exit_price_waits_then_is_unpriced_not_zero(self):
        ticker = self.table("positions")[0]["option_ticker"]
        self.override[ticker] = None
        self.spot["SPY"] = 731.0
        got = self.position()
        self.assertEqual((got["status"], got["exit_reason"]),
                         ("open", "TP1"))
        self.spot["SPY"] = 730.0       # the exit decision stands
        self.assertEqual(self.position()["exit_reason"], "TP1")
        self.now = at(9, 40, day=date(2027, 1, 6))
        self.assertEqual(self.position()["status"], "open")
        self.now = at(9, 40, day=date(2027, 1, 7))    # it has expired
        got = self.position()
        self.assertEqual((got["status"], got["pnl_usd"]),
                         ("unpriced", None))

    def test_after_an_outage_it_is_sold_the_next_day_if_there_is_a_bid(self):
        ticker = self.table("positions")[0]["option_ticker"]
        self.now = at(9, 40, day=date(2027, 1, 6))
        self.override[ticker] = raw(0, .05, self.now)
        self.assertEqual(self.position()["status"], "open")
        self.override[ticker] = raw(.80, .82, self.now)
        got = self.position()
        self.assertEqual((got["status"], got["exit_reason"],
                          got["exit_bid"]), ("closed", "TIME", .80))

    def test_marks_are_kept_while_open(self):
        self.position()
        mark = self.table("marks")[0]
        self.assertEqual((mark["spot"], mark["bid"]), (730.0, 1.50))
        self.assertEqual(lp.report(self.ledger, self.db)
                         ["open_positions"][0]["usd_now"], -3.3)


class TestFeedAndReport(Case):
    def test_refusal_pauses_requests(self):
        self.signal()
        self.step()
        calls = []

        def refused(tickers):
            calls.append(tickers)
            raise urllib.error.HTTPError("u", 403, "no", None, None)
        self.now = at(10, 10)
        self.step(quotes=refused)
        self.now = at(10, 20)
        self.assertIn("paused", self.step(quotes=refused)["errors"][0])
        self.assertEqual(len(calls), 1)
        self.now = at(10, 26)
        self.assertEqual(self.step()["errors"], [])

    def test_target_already_hit_is_left_out_of_the_count(self):
        self.signal()
        self.step()
        self.signal("QQQ", status="TP1", r_multiple=1.0)
        self.step()
        self.resolve("SL", -1.0)
        report = lp.report(self.ledger, self.db)
        self.assertEqual(report["ledger_r_counted"],
                         {"closed": 1, "mean_r": -1.0})
        self.assertEqual(report["ledger_r_left_out"]["closed"], 1)
        self.assertEqual(report["timing"], {"on_time": 1, "target_hit": 1})

    def test_vix_is_stored_once_per_quote_time(self):
        self.step()
        self.step()
        self.assertEqual(len(self.table("vix")), 1)
        self.assertEqual(self.asked, [])

    def test_check_records_nothing_and_skips_the_holiday(self):
        self.now = at(18, 0, day=date(2026, 12, 31))
        got = lp.check(lambda: self.now, self.quotes)
        self.assertFalse(got["market_open"])
        self.assertEqual(got["quotes"][0]["contract"],
                         "+SPY.05JAN2027.C730")
        self.assertFalse(os.path.exists(self.db))

    def test_check_without_overnight_bids_uses_the_last_trade(self):
        for symbol in lp.SYMBOLS:
            self.override[f"{symbol}.US"] = raw(
                0, 0, self.now, ltp=self.spot[symbol])
        self.now = at(20, 30)
        row = lp.check(lambda: self.now, self.quotes)["quotes"][0]
        self.assertEqual((row["etf"], row["etf_quoted"]), (730.0, False))
        self.assertEqual(row["contract"], "+SPY.07JAN2027.C730")
        self.now = at(11, 0)           # no such fallback in the session
        row = lp.check(lambda: self.now, self.quotes)["quotes"][0]
        self.assertEqual((row["etf"], row["status"]), (None, "no_price"))


if __name__ == "__main__":
    unittest.main()

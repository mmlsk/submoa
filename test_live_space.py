import json
import os
import tempfile
import unittest
import urllib.error
import urllib.request
from datetime import date, datetime, timedelta
from unittest import mock

import live_forward as lf
import live_space as ls
from scanner import Bar, Signal

ET = lf.ET


def at(hour, minute, second=20, day=date(2027, 1, 5)):
    return datetime(day.year, day.month, day.day, hour, minute, second,
                    tzinfo=ET)


def bars_until(now, count=100):
    """Flat completed 5-minute bars ending at the newest one."""
    day, out = ls.last_bar(now), []
    while len(out) < count:
        if ls.lf._is_regular(Bar(day, 1, 1, 1, 1, 1)) \
                and lf._is_session_day(day.date()):
            out.append(Bar(ts=day, open=730.0, high=730.1, low=729.9,
                           close=730.0, volume=1000.0))
        day -= timedelta(minutes=5)
    return out[::-1]


class Case(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.home = os.path.join(folder.name, "live_data")
        self.now, self.fetched, self.broken = at(10, 5), [], {}
        self.behind = timedelta(0)
        self.space = ls.Space(
            self.home, lambda: self.now, self.bars,
            lambda tickers: {}, lambda: (self.now.isoformat(), 17.0))

    def bars(self, symbol):
        self.fetched.append(symbol)
        if symbol in self.broken:
            raise self.broken[symbol]
        return bars_until(self.now - self.behind), []


class TestClock(unittest.TestCase):
    def test_newest_completed_bar(self):
        self.assertIsNone(ls.last_bar(at(9, 34)))
        self.assertEqual(ls.last_bar(at(9, 35)).strftime("%H:%M"), "09:30")
        self.assertEqual(ls.last_bar(at(10, 4)).strftime("%H:%M"), "09:55")
        self.assertEqual(ls.last_bar(at(16, 9)).strftime("%H:%M"), "15:55")
        early = date(2027, 11, 26)
        self.assertEqual(
            ls.last_bar(at(14, 0, day=early)).strftime("%H:%M"), "12:55")

    def test_hours(self):
        self.assertTrue(ls.in_hours(at(16, 20)))
        self.assertFalse(ls.in_hours(at(16, 21)))
        self.assertFalse(ls.in_hours(at(13, 21, day=date(2027, 11, 26))))
        self.assertFalse(ls.in_hours(at(11, 0, day=date(2027, 1, 1))))
        self.assertFalse(ls.in_hours(at(11, 0, day=date(2027, 1, 9))))


class TestScan(Case):
    def test_each_bar_is_fetched_once_and_a_late_bar_is_retried(self):
        self.space.tick()
        self.assertEqual(self.fetched, list(ls.SYMBOLS))
        self.now = at(10, 6)
        self.space.tick()
        self.assertEqual(len(self.fetched), 3)
        self.now, self.behind = at(10, 10), timedelta(minutes=5)
        self.space.tick()
        self.now, self.behind = at(10, 11), timedelta(0)
        self.space.tick()
        self.assertEqual(len(self.fetched), 9)

    def test_page_is_told_when_the_market_has_closed(self):
        for now, is_open in ((at(15, 0), True), (at(16, 19), False)):
            self.now = now
            self.space.tick()
            with open(self.space.live) as handle:
                self.assertEqual(json.load(handle)["market_open"], is_open)

    def test_one_symbol_failing_leaves_the_others(self):
        self.broken["SPY"] = OSError("down")
        result = self.space.tick()["scan"]
        self.assertEqual(list(result["errors"]), ["SPY"])
        self.assertEqual(sorted(self.space.newest), ["IWM", "QQQ"])
        with open(self.space.state) as handle:
            self.assertEqual(sorted(json.load(handle)["symbols"]),
                             ["IWM", "QQQ"])

    def test_yahoo_429_stops_requests_for_a_while(self):
        self.broken["SPY"] = urllib.error.HTTPError("u", 429, "", None, None)
        self.space.tick()
        self.assertEqual(self.fetched, ["SPY"])
        self.now = at(10, 15)
        self.space.tick()
        self.assertEqual(self.fetched, ["SPY"])
        self.now, self.broken = at(10, 21), {}
        self.space.tick()
        self.assertEqual(len(self.fetched), 4)

    def test_signal_reaches_the_ledger_and_the_page(self):
        def scan(bars, cfg, state_out):
            last = bars[-1]
            return [Signal(index=len(bars) - 1, ts=last.ts,
                           direction="CALL", score=9.5, entry=730.0,
                           stop=729.0, tp1=731.0, tp2=732.0, tp3=733.0,
                           atr=1.0, last_sweep=None, liq_bsl=0, liq_ssl=0,
                           components={})]
        conn = lf.connect(self.space.ledger)
        with conn:
            conn.execute("UPDATE meta SET value=? WHERE "
                         "key='forward_start_utc'", (at(9, 30).isoformat(),))
        conn.close()
        with mock.patch.object(ls, "scan", scan):
            result = self.space.tick()
        self.assertEqual(len(result["scan"]["new"]), 3)
        self.assertEqual(len(result["paper"]["signals"]), 3)
        with open(self.space.live) as handle:
            self.assertEqual(json.load(handle)["signals"], 3)

    def test_everything_stays_in_its_own_folder(self):
        before = set(os.listdir(lf.HERE))
        with mock.patch("sqlite3.connect",
                        wraps=lf.sqlite3.connect) as opened:
            self.space.tick()
        self.assertEqual(before, set(os.listdir(lf.HERE)))
        for call in opened.call_args_list:
            self.assertIn(self.home, call.args[0])

    def test_only_one_copy_runs(self):
        with self.space.only_one():
            with self.assertRaises(SystemExit), \
                    ls.Space(self.home).only_one():
                pass


class TestCheck(Case):
    def quotes(self, delay=0, bid=1.50):
        def answer(tickers):
            out = {}
            for ticker in tickers:
                etf = ticker.endswith(".US")
                stamp = (self.now - timedelta(minutes=0 if etf else delay)) \
                    .replace(tzinfo=None).isoformat()
                price = 730.0 if etf else bid
                out[ticker] = {"bbp": price, "bap": price + .02,
                               "bbt": stamp, "bat": stamp, "UTCOffset": -300}
            return out
        return answer

    def states(self):
        with mock.patch.object(ls, "_get", return_value={
                "healthy": True, "version": "1.0.0"}), \
                mock.patch.dict(os.environ, {"NTFY_TOPIC": "t"}):
            return {name.split(" (")[0]: state
                    for name, state, _ in ls.check(self.space)}

    def test_all_working_in_the_session(self):
        self.space.quotes_from = self.quotes()
        self.space.tick()
        self.assertEqual(set(self.states().values()), {"ok"})

    def test_delayed_options_are_a_problem_only_in_the_session(self):
        self.space.quotes_from = self.quotes(delay=15)
        states = self.states()
        self.assertEqual((states["ETF quotes"], states["Option quotes"]),
                         ("ok", "problem"))
        self.now = at(18, 0)
        self.assertEqual(self.states()["Option quotes"], "unknown")

    def test_each_failure_is_reported_on_its_own(self):
        self.broken["SPY"] = OSError("down")
        states = self.states()         # quotes_from answers nothing
        self.assertEqual(
            [k for k, v in states.items() if v == "problem"],
            ["Price bars", "ETF quotes", "Option quotes"])
        self.assertEqual(states["Ledger"], "unknown")

    def test_old_bars_are_a_problem_in_the_session(self):
        self.behind = timedelta(minutes=30)
        self.assertEqual(self.states()["Price bars"], "problem")

    def run_minutes(self, count):
        class Stop(Exception):
            pass
        left = [count]

        def sleep(seconds):
            self.now += timedelta(seconds=seconds)
            left[0] -= 1
            if not left[0]:
                raise Stop
        with mock.patch.object(ls, "notify") as sent, \
                mock.patch("builtins.print"), \
                self.assertRaises(Stop):
            ls.run(self.space, sleep)
        return [call.args[0] for call in sent.call_args_list]

    def test_opening_check_is_sent_once_a_day(self):
        self.now = at(9, 38)
        with mock.patch.object(ls, "check", return_value=[
                ("Page", "ok", "x"), ("VIX", "problem", "y")]):
            sent = self.run_minutes(6)
        self.assertEqual(sent, ["Opening check: VIX"])

    def test_a_lasting_failure_is_told_once_and_so_is_recovery(self):
        self.space.checked_on = self.now.date()
        self.broken = {s: OSError("down") for s in ls.SYMBOLS}
        self.assertEqual(self.run_minutes(5), ["Data problem"])
        self.setUp()
        self.space.checked_on = self.now.date()
        self.broken = {s: OSError("down") for s in ls.SYMBOLS}
        original = self.space.tick

        def tick():
            if self.now >= at(10, 9):
                self.broken = {}
            return original()
        self.space.tick = tick
        self.assertEqual(self.run_minutes(6),
                         ["Data problem", "Data is back"])


class TestAlertsAndPage(Case):
    def test_nothing_is_sent_without_a_topic(self):
        with mock.patch.dict(os.environ, {"NTFY_TOPIC": ""}), \
                mock.patch("urllib.request.urlopen") as sent:
            self.assertFalse(ls.notify("t", "x"))
            sent.assert_not_called()

    def test_failed_alert_is_swallowed_without_naming_the_topic(self):
        with mock.patch.dict(os.environ, {"NTFY_TOPIC": "secret-topic"}), \
                mock.patch("urllib.request.urlopen",
                           side_effect=OSError("secret-topic")), \
                mock.patch("builtins.print") as printed:
            self.assertFalse(ls.notify("t", "x"))
        self.assertNotIn("secret", str(printed.call_args))

    def test_messages(self):
        opened = {"symbol": "SPY", "direction": "CALL", "decision": "opened",
                  "option_ticker": "+SPY.05JAN2027.C730", "option_ask": 1.52,
                  "option_bid": 1.5, "spot": 730.0, "tp1": 731.0,
                  "stop": 729.0, "vix": None, "lag_minutes": .33}
        closed = {"option_ticker": "+SPY.05JAN2027.C730", "status": "closed",
                  "pnl_usd": 56.7, "exit_reason": "TP1", "entry_ask": 1.52,
                  "exit_bid": 2.1, "premium_return": .3714}
        got = ls.messages({"closed": closed, "signals": [
            opened, {**opened, "decision": "position_open"}]})
        self.assertEqual(len(got), 2)
        self.assertEqual(got[0][0], "Closed: SPY.05JAN2027.C730 +56.70 USD")
        self.assertIn("VIX unknown", got[1][1])
        got = ls.messages({"closed": {**closed, "status": "unpriced"},
                           "signals": []})
        self.assertIn("No exit price", got[0][1])

    def test_page_serves_only_its_three_files(self):
        self.space.tick()
        server = ls.serve(self.space, 0)
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        host, port = server.server_address
        self.assertEqual(host, "127.0.0.1")
        base = f"http://127.0.0.1:{port}"
        for path in ("/", "/live_paper.json", "/sniper_state.json?t=1"):
            with urllib.request.urlopen(base + path) as response:
                self.assertTrue(response.read())
        for path in ("/ledger.db", "/../ledger.db", "/live_space.py"):
            with self.assertRaises(urllib.error.HTTPError) as caught:
                urllib.request.urlopen(base + path)
            self.assertEqual(caught.exception.code, 404)
            caught.exception.close()

    def test_topic_is_random_private_and_kept(self):
        path = self.space.settings
        with mock.patch.dict(os.environ, clear=True):
            first = ls.make_topic(path)
            self.assertEqual(os.environ["NTFY_TOPIC"], first)
        self.assertRegex(first, r"^submoa-[0-9a-f]{16}$")
        self.assertEqual(os.stat(path).st_mode & 0o777, 0o600)
        with mock.patch.dict(os.environ, clear=True):
            ls.load_settings(path)
            self.assertEqual(os.environ["NTFY_TOPIC"], first)
        with mock.patch.dict(os.environ, {"NTFY_TOPIC": "mine"}):
            ls.load_settings(path)
            self.assertEqual(os.environ["NTFY_TOPIC"], "mine")

    def test_version_has_a_changelog_entry(self):
        self.assertRegex(ls.VERSION, r"^\d+\.\d+\.\d+$")
        with open(os.path.join(lf.HERE, "CHANGELOG.md")) as handle:
            self.assertIn(f"\n## {ls.VERSION}\n", handle.read())

    def test_one_bad_minute_does_not_end_the_day(self):
        ticks = []

        class Stop(Exception):
            pass

        def tick():
            ticks.append(self.now)
            raise RuntimeError("bad minute")

        def sleep(seconds):
            self.assertLessEqual(seconds, 60)
            self.now += timedelta(seconds=seconds)
            if len(ticks) == 3:
                raise Stop
        self.space.tick, self.now = tick, at(10, 5, 41)
        with mock.patch("builtins.print"), self.assertRaises(Stop):
            ls.run(self.space, sleep)
        self.assertEqual([t.second for t in ticks], [41, 20, 20])


if __name__ == "__main__":
    unittest.main()

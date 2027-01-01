import base64
import contextlib
import hashlib
import io
import json
import os
import re
import sqlite3
import subprocess
import sys
import tempfile
import unittest
import urllib.error
import urllib.parse
import urllib.request
from datetime import date, datetime, timedelta
from unittest import mock

import live_backup
import live_forward as lf
import live_page
import live_phone
import live_rule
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
        self.space.minute_bars_from = None      # nothing asks Yahoo here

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
        def scan(bars, cfg, state_out, *, chart_out=None):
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
                mock.patch.object(ls, "_power", return_value=None), \
                mock.patch.dict(os.environ, {"NTFY_TOPIC": "t"}):
            return {name.split(" (")[0]: state
                    for name, state, _ in ls.check(self.space)}

    def test_all_working_in_the_session(self):
        self.space.quotes_from = self.quotes()
        self.space.tick()
        with mock.patch.object(live_phone, "set_alarm", return_value=True):
            self.space.keep_alarm(self.now)
        self.space.back_up(self.now)
        with mock.patch.dict(os.environ, {"SEC_CONTACT": ""}):
            states = self.states()
        for key in ("SEC", "Insider scan", "Quarterly SEC audit"):
            self.assertEqual(states.pop(key), "unknown")
        self.assertEqual(set(states.values()), {"ok"})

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

    def test_details_are_in_the_owners_time(self):
        self.space.quotes_from = self.quotes()
        self.assertEqual(ls._bars(self.space),
                         ("ok", "newest bar 5 Jan, 16:00"))
        self.now = at(3, 0)
        self.space.vix_from = lambda: (at(16, 15, 0, day=date(
            2027, 1, 4)).isoformat(), 17.0)
        self.assertEqual(ls._vix(self.space), ("ok", "17.00, 11 h old"))

    def power(self, told):
        with mock.patch("subprocess.run") as run:
            if isinstance(told, Exception):
                run.side_effect = told
            else:
                run.return_value.stdout = told
            return ls._power()

    def test_battery(self):
        cell = " -InternalBattery-0 (id=1)\t{}%; {}; 3:00 remaining"
        on_battery = "Now drawing from 'Battery Power'\n"
        self.assertEqual(self.power(
            "Now drawing from 'AC Power'\n" + cell.format(9, "charging")),
            ("ok", "plugged in, battery 9%"))
        self.assertEqual(self.power(
            on_battery + cell.format(30, "discharging"))[0], "ok")
        self.assertEqual(self.power(
            on_battery + cell.format(29, "discharging"))[0], "problem")
        self.assertIsNone(self.power("Now drawing from 'AC Power'\n"))
        self.assertIsNone(self.power(FileNotFoundError()))

    def test_a_low_battery_is_told_once_a_day(self):
        self.space.checked_on = self.now.date()
        low = ("Power (this Mac)", "problem", "battery 20% and not charging")
        with mock.patch.object(ls, "check", return_value=[low]), \
                mock.patch.object(ls, "RECHECK_MINUTES", 2):
            self.space.check_channels()
            self.assertEqual(self.run_minutes(9), ["Plug the Mac in"])
        self.now = at(9, 40, day=date(2027, 1, 6))
        with mock.patch.object(ls, "check", return_value=[low]), \
                mock.patch.object(ls, "RECHECK_MINUTES", 2):
            self.assertEqual(self.run_minutes(6),
                             ["Opening check: Power (this Mac)"])

    def test_each_side_of_the_alarm_and_the_copy(self):
        self.space.tick()
        self.assertEqual((self.states()["Outage alarm"],
                          self.states()["Backup"]), ("unknown", "unknown"))
        with mock.patch.object(live_phone, "set_alarm", return_value=False):
            self.space.keep_alarm(self.now)
        self.assertEqual(self.states()["Outage alarm"], "problem")
        with mock.patch.object(live_phone, "set_alarm", return_value=True):
            self.space.keep_alarm(self.now)
        self.assertEqual(self.states()["Outage alarm"], "ok")
        self.space.back_up(self.now)
        self.now += timedelta(minutes=13)
        self.assertEqual(self.states()["Outage alarm"], "problem")
        self.now += timedelta(days=2)
        self.assertEqual(self.states()["Backup"], "problem")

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


class TestOutageAlarm(Case):
    """ntfy holds one message per session; only silence lets it arrive."""

    def setUp(self):
        super().setUp()
        self.held, self.calls = {}, 0

        def hold(name, due, title, text):
            self.assertLess(due - self.now, timedelta(days=3))
            self.calls += 1
            self.held[name] = due
            return True
        for name, fake in (("set_alarm", hold),
                           ("clear_alarm", self.held.pop)):
            patch = mock.patch.object(live_phone, name, fake)
            patch.start()
            self.addCleanup(patch.stop)

    def follow(self, start, end):
        """Every minute from start to end; nothing may ever fall due."""
        self.now = start
        while self.now < end:
            self.space.keep_alarm(self.now)
            for due in self.held.values():
                self.assertGreater(due, self.now)
            self.now += timedelta(minutes=1)

    def test_a_running_week_never_raises_it(self):
        self.follow(at(8, 0, day=date(2027, 1, 14)),
                    at(8, 0, day=date(2027, 1, 20)))     # long weekend
        self.assertEqual(len(self.held), 1)
        self.assertLess(self.calls, 4 * 100)     # sent over four sessions

    def test_silence_in_the_session_arrives_within_12_minutes(self):
        self.follow(at(9, 0), at(11, 3))
        due = self.held["submoa-2027-01-05"]
        self.assertGreater(due, at(11, 9))
        self.assertLess(due, at(11, 15))

    def test_a_missed_start_arrives_12_minutes_after_the_open(self):
        self.follow(at(15, 50), at(17, 0))
        self.assertEqual(self.held, {
            "submoa-2027-01-06": at(9, 42, 0, day=date(2027, 1, 6))})

    def test_a_long_holiday_gets_an_earlier_reminder(self):
        self.follow(at(16, 10, day=date(2026, 12, 31)),
                    at(16, 30, day=date(2026, 12, 31)))
        due = self.held["submoa-2027-01-04"]
        self.assertEqual(due.astimezone(ET).date(), date(2027, 1, 3))

    def test_a_refusal_is_tried_again_and_keeps_the_old_one(self):
        self.follow(at(9, 0), at(10, 0))
        old = self.space.alarm
        with mock.patch.object(live_phone, "set_alarm", return_value=False):
            self.now = at(10, 6)
            self.space.keep_alarm(self.now)
        self.assertEqual((self.space.alarm, self.space.alarm_refused),
                         (old, True))
        self.space.keep_alarm(self.now)
        self.assertFalse(self.space.alarm_refused)

    def test_stopping_on_purpose_clears_it(self):
        for now in (at(11, 0), at(16, 5), at(20, 0)):
            self.now, self.space.alarm = now, None
            self.held.clear()
            self.space.keep_alarm(now)
            with mock.patch.object(live_phone, "clear_alarm",
                                   lambda name: self.held.pop(name, None)):
                ls.forget_alarm(self.space)
            self.assertEqual(self.held, {})

    def test_the_request_and_its_removal(self):
        mock.patch.stopall()
        with mock.patch.dict(os.environ, {
                "NTFY_TOPIC": "t", "NTFY_URL": "", "NTFY_TOKEN": ""}), \
                mock.patch("urllib.request.urlopen") as sent:
            self.assertTrue(live_phone.set_alarm(
                "submoa-x", at(11, 0, 0), "title", "text"))
            self.assertTrue(live_phone.clear_alarm("submoa-x"))
        first, second = (call.args[0] for call in sent.call_args_list)
        body = json.loads(first.data)
        self.assertEqual((body["sequence_id"], body["delay"]),
                         ("submoa-x", str(int(at(11, 0, 0).timestamp()))))
        self.assertEqual((second.method, second.full_url),
                         ("DELETE", "https://ntfy.sh/t/submoa-x"))


class TestAfterAnOutage(Case):
    def told(self, seen, now):
        self.space.seen, self.now = seen, now
        with mock.patch.object(ls, "tell") as told:
            ls.missed(self.space, now)
        return [call.args for call in told.call_args_list]

    def test_the_gap_is_named_once_it_is_over(self):
        self.assertEqual(self.told(at(10, 5), at(10, 16)), [])
        self.assertIn("from 5 Jan, 16:05 to 5 Jan, 16:40",
                      self.told(at(10, 5), at(10, 40))[0][1])
        self.assertIn("from 5 Jan, 15:30 to", self.told(
            at(16, 0, day=date(2027, 1, 4)), at(10, 40))[0][1])
        self.assertEqual(self.told(at(16, 0, day=date(2027, 1, 4)),
                                   at(9, 35)), [])
        self.assertEqual(self.told(None, at(10, 40)), [])

    def test_the_last_run_is_remembered(self):
        self.space.tick()
        later = ls.Space(self.home)
        later.look_back()
        self.assertEqual(later.seen, self.now)


class TestBackup(Case):
    def test_insider_database_is_copied_and_restored_when_present(self):
        with contextlib.closing(lf.sqlite3.connect(
                self.space.insider)) as conn:
            conn.execute("CREATE TABLE scans(day)")
        path = live_backup.save(self.home, self.now, "1")
        empty = os.path.join(self.copies, "new")
        live_backup.restore(path, empty)
        self.assertIn("insider.db", live_backup.listed(path))
        self.assertEqual(live_backup._counts(os.path.join(
            empty, "insider.db")), {"scans": 0})

    def setUp(self):
        super().setUp()
        self.copies = os.path.join(os.path.dirname(self.home), "copies")
        patch = mock.patch.dict(os.environ, {"BACKUP_DIR": self.copies})
        patch.start()
        self.addCleanup(patch.stop)
        self.space.tick()

    def test_one_copy_after_each_session(self):
        self.now = at(16, 22)
        self.assertTrue(self.space.back_up(self.now))
        self.assertFalse(self.space.back_up(at(23, 0)))
        self.assertFalse(self.space.back_up(at(9, 0, day=date(2027, 1, 6))))
        self.assertTrue(self.space.back_up(
            at(16, 22, day=date(2027, 1, 6))))
        self.assertEqual(live_backup.days(self.copies),
                         ["2027-01-05", "2027-01-06"])

    def test_a_copy_from_the_session_does_not_replace_the_one_after(self):
        self.now = at(12, 0)
        live_backup.save(self.home, self.now, "1")
        self.space.look_back()
        self.assertTrue(self.space.back_up(at(16, 22)))
        self.assertEqual(live_backup.newest(self.home), at(16, 22))

    def test_restored_copy_is_the_same_and_nothing_is_overwritten(self):
        path = live_backup.save(self.home, self.now, "1")
        self.assertEqual(sorted(os.listdir(path)), [
            "ledger.db", "manifest.json", "modules.db", "paper.db"])
        with self.assertRaises(FileExistsError):
            live_backup.restore(path, self.home)
        empty = os.path.join(self.copies, "new")
        live_backup.restore(path, empty)
        for name in live_backup.listed(path):
            self.assertEqual(
                live_backup._counts(os.path.join(self.home, name)),
                live_backup._counts(os.path.join(empty, name)))

    def test_the_module_ledger_never_costs_the_copy_of_the_other_two(self):
        with open(self.space.modules, "r+b") as handle:
            handle.write(b"not a database")
        path = live_backup.save(self.home, self.now, "1")
        self.assertEqual(sorted(os.listdir(path)),
                         ["ledger.db", "manifest.json", "paper.db"])
        self.assertIn("modules.db", live_backup.verify(path)["left_out"])
        os.remove(self.space.modules)
        for name in (*live_backup.FILES, *live_backup.EXTRA):
            for end in ("", "-wal", "-shm"):
                with contextlib.suppress(FileNotFoundError):
                    os.remove(os.path.join(self.home, name + end))
        live_backup.restore(path, self.home)
        self.assertFalse(os.path.exists(self.space.modules))

    def test_a_copy_without_a_module_ledger_is_whole(self):
        for end in ("", "-wal", "-shm"):
            with contextlib.suppress(FileNotFoundError):
                os.remove(self.space.modules + end)
        path = live_backup.save(self.home, self.now, "1")
        self.assertEqual(live_backup.listed(path), live_backup.FILES)
        self.assertNotIn("left_out", live_backup.verify(path))

    def test_a_damaged_copy_is_refused(self):
        path = live_backup.save(self.home, self.now, "1")
        with open(os.path.join(path, "paper.db"), "r+b") as handle:
            handle.seek(4096)
            handle.write(b"x" * 64)
        with self.assertRaises(ValueError):
            live_backup.verify(path)

    def bucket(self, spoil=""):
        """A stand-in for the token service and Cloud Storage."""
        sent = []

        def answer(request, timeout):
            if request.full_url == live_backup.TOKEN:
                self.assertEqual(request.headers["Metadata-flavor"], "Google")
                return io.BytesIO(b'{"access_token": "t"}')
            url = urllib.parse.urlsplit(request.full_url)
            asked = dict(urllib.parse.parse_qsl(url.query))
            self.assertEqual((url.path.split("/")[5],
                              asked["ifGenerationMatch"],
                              request.headers["Authorization"]),
                             ("copies-1", "0", "Bearer t"))
            sent.append(asked["name"])
            data = b"" if spoil and spoil in asked["name"] else request.data
            return io.BytesIO(json.dumps({"md5Hash": base64.b64encode(
                hashlib.md5(data).digest()).decode()}).encode())

        for patch in (mock.patch.dict(os.environ,
                                      {"BACKUP_BUCKET": "copies-1"}),
                      mock.patch("urllib.request.urlopen", answer)):
            patch.start()
            self.addCleanup(patch.stop)
        return sent

    def test_a_bucket_gets_every_copy_with_its_manifest_last(self):
        sent = self.bucket()
        self.assertTrue(self.space.back_up(at(16, 22)))
        self.assertEqual(sent, [f"2027-01-05T162220/{name}" for name in
                                ("ledger.db", "paper.db", "modules.db",
                                 "manifest.json")])
        self.assertIn("also in Google Cloud Storage", ls._copy(self.space)[1])

    def test_a_copy_damaged_on_the_way_is_a_failed_backup(self):
        sent = self.bucket(spoil="paper.db")
        with mock.patch.object(ls, "tell") as told:
            self.assertFalse(self.space.back_up(at(16, 22)))
        self.assertIn("arrived damaged", told.call_args.args[1])
        self.assertNotIn("2027-01-05T162220/manifest.json", sent)
        self.assertEqual(live_backup.days(self.copies), ["2027-01-05"])

    def test_a_failure_is_told_once_and_tried_again(self):
        with mock.patch.object(live_backup, "save",
                               side_effect=OSError("disk full")), \
                mock.patch.object(ls, "tell") as told:
            for minute in (22, 23, 53):
                self.space.back_up(at(16, minute))
        self.assertEqual(told.call_count, 1)
        self.assertEqual(ls._copy(self.space)[0], "problem")
        self.assertTrue(self.space.back_up(at(17, 24)))
        self.assertEqual(ls._copy(self.space)[0], "ok")

    def test_thirty_days_and_the_first_of_each_month_are_kept(self):
        for n in range(100):
            name = str(date(2027, 1, 3) + timedelta(n))
            os.makedirs(os.path.join(self.copies, name))
            with open(os.path.join(self.copies, name, "manifest.json"), "w"):
                pass
        live_backup.prune(self.copies)
        left = live_backup.days(self.copies)
        self.assertEqual(left[:3], ["2027-01-03", "2027-02-01",
                                    "2027-03-01"])
        self.assertEqual((len(left), left[-1]), (33, "2027-04-12"))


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
        got = ls.messages({"closed": [closed], "signals": [
            opened, {**opened, "decision": "position_open"}]})
        self.assertEqual(len(got), 2)
        self.assertEqual(got[0], (
            "Closed: SPY 730 call, +56.70 USD",
            "Target reached. Paid 1.52, sold at 2.10, +37% after commission. "
            "Paper trade, one contract."))
        self.assertEqual(got[1][0], "Opened: SPY 730 call at 1.52")
        self.assertIn("VIX unknown", got[1][1])
        got = ls.messages({"closed": [{**closed, "status": "unpriced"}],
                           "signals": []})
        self.assertIn("No exit price", got[0][1])

    def test_page_serves_only_its_own_files(self):
        self.space.tick()
        server = live_page.serve(self.space, 0)
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        host, port = server.server_address
        self.assertEqual(host, "127.0.0.1")
        base = f"http://127.0.0.1:{port}"
        with urllib.request.urlopen(base) as response:
            page = response.read().decode()
        linked = re.findall(r'(?:src|href)="(/[^"]+)"', page)
        self.assertGreaterEqual(len(linked), 4)
        with urllib.request.urlopen(base + "/style.css") as response:
            fonts = re.findall(r'url\("(/[^"]+)"\)', response.read().decode())
        self.assertEqual(len(fonts), 3)
        for path in (*linked, *fonts, "/live_paper.json", "/chart.json",
                     "/sniper_state.json?t=1"):
            with urllib.request.urlopen(base + path) as response:
                self.assertTrue(response.read())
        for path in ("/ledger.db", "/../ledger.db", "/live_space.py",
                     "/settings.env", "/live.log", "/web/app.js"):
            with self.assertRaises(urllib.error.HTTPError) as caught:
                urllib.request.urlopen(base + path)
            self.assertEqual(caught.exception.code, 404)
            caught.exception.close()

    def test_page_marks_are_the_scanners_own_numbers(self):
        """The page draws fixed marks on its scales; they must be the
        numbers the scanner scores with, or the picture would lie."""
        import scanner
        web = os.path.join(os.path.dirname(os.path.abspath(live_page.__file__)),
                           "web")
        with open(os.path.join(web, "app.js")) as handle:
            app = handle.read()
        with open(os.path.join(web, "instruments.js")) as handle:
            marks = handle.read()
        needed, most = re.search(
            r"const NEEDED = ([\d.]+), MOST = ([\d.]+);", app).groups()
        self.assertEqual(float(needed), scanner.Config().min_score)
        self.assertEqual(float(most), sum(scanner.COMPONENT_MAX.values()))
        chop = re.search(r"const CHOP = ([\d.]+);", marks).group(1)
        self.assertEqual(float(chop), scanner.Config().chop_er)
        # Every condition the scanner scores has a name on the page.
        for name in scanner.COMPONENT_MAX:
            self.assertIn(f"{name}:", app)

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


class TestPageData(Case):
    def live(self):
        with open(self.space.live) as handle:
            return json.load(handle)

    def test_chart_shows_the_newest_session_with_the_scanners_scores(self):
        self.now = at(10, 5)
        bars = bars_until(self.now)
        entries = [
            {"ts": bars[-2].ts.isoformat(), "evaluated": False,
             "gate": "throttle"},
            {"ts": bars[-1].ts.isoformat(), "evaluated": True, "gate": None,
             "call_score": 3.5, "put_score": 8.95,
             "levels": {"pdh": 731.0, "poc": 1.0}}]
        got = live_page.chart(bars, entries)
        self.assertEqual((got["date"], got["slots"], got["previous_close"]),
                         ("2027-01-05", 78, 730.0))
        self.assertEqual([row[0] for row in got["bars"]],
                         [570 + 5 * n for n in range(7)])
        self.assertEqual(got["bars"][-1][6:], [3.5, 8.95, None])
        self.assertEqual(got["bars"][-2][6:], [None, None, "throttle"])
        self.assertEqual(got["levels"], {"pdh": 731.0, "pdl": None,
                                         "orb_high": None, "orb_low": None})

    def test_a_chart_fault_never_costs_a_scan(self):
        with mock.patch.object(live_page, "chart", side_effect=KeyError), \
                contextlib.redirect_stderr(io.StringIO()) as told:
            result = self.space.tick()
        self.assertEqual(result["scan"]["errors"], {})
        self.assertEqual(len(self.space.newest), 3)
        self.assertIn("chart SPY", told.getvalue())

    def test_a_module_fault_never_costs_a_scan(self):
        for fault in (mock.patch.object(ls.live_modules, "run",
                                        side_effect=sqlite3.OperationalError),
                      mock.patch.object(live_page, "modules",
                                        side_effect=KeyError)):
            self.space.newest = {}
            with fault, contextlib.redirect_stderr(io.StringIO()) as told:
                result = self.space.tick()
            self.assertEqual(result["scan"]["errors"], {})
            self.assertEqual(len(self.space.newest), 3)
            self.assertIn("modules: ", told.getvalue())

    def test_a_timeframe_that_fails_is_named_in_the_log(self):
        def broken(symbol):
            raise ValueError("empty Yahoo response")
        self.space.minute_bars_from = broken
        with mock.patch.dict(os.environ, {"MINUTE_BARS": "on"}), \
                contextlib.redirect_stderr(io.StringIO()) as told:
            result = self.space.tick()
        self.assertEqual(result["scan"]["errors"], {})
        self.assertIn("modules SPY 1: ValueError: empty Yahoo response",
                      told.getvalue())

    def test_the_module_pass_gets_every_etf_of_the_scan_at_once(self):
        with mock.patch.object(ls.live_modules, "run", return_value=(
                {}, None)) as passed, \
                mock.patch.object(live_page, "modules", return_value={}):
            self.space.tick()
            self.broken = {"QQQ": ValueError("no")}
            self.now = at(10, 10)
            self.space.tick()
        first, second = (call.args for call in passed.call_args_list)
        self.assertEqual((first[0], list(first[1])),
                         (self.space.modules, list(ls.SYMBOLS)))
        self.assertEqual(list(second[1]), ["SPY", "IWM"])
        self.assertEqual(len(self.fetched), 6)      # no bar is asked twice

    def test_the_page_is_given_the_module_ledger(self):
        self.space.tick()
        with open(self.space.module_page) as handle:
            told = json.load(handle)
        self.assertEqual((told["entries"], told["timeframes"]), (0, []))
        self.assertEqual(len(told["watch"]), len(ls.module_ledger.WATCH))
        listed = live_page.files(self.space)
        self.assertEqual(listed["/modules.json"][0], self.space.module_page)
        self.assertEqual(listed["/insider.json"][0], self.space.insider_page)
        for name in ("/modules.js", "/modules.css", "/insider.js"):
            self.assertTrue(os.path.exists(listed[name][0]))
        with open(listed["/"][0]) as handle:
            page = handle.read()
        for part in ('src="/modules.js"', 'href="/modules.css"',
                     'id="modules"', 'src="/insider.js"', 'id="insider"'):
            self.assertIn(part, page)

    def test_a_page_fault_still_writes_the_running_figures(self):
        with mock.patch.object(live_page, "rule", side_effect=KeyError), \
                contextlib.redirect_stderr(io.StringIO()):
            self.space.tick()
        self.assertEqual(self.live()["signals"], 0)
        self.assertNotIn("rule", self.live())

    def test_market_times(self):
        for now, is_open, opens in (
                (at(10, 0), True, "2027-01-05T09:30"),
                (at(8, 0), False, "2027-01-05T09:30"),
                (at(16, 0), False, "2027-01-06T09:30"),
                (at(17, 0, day=date(2027, 1, 15)), False,
                 "2027-01-19T09:30")):         # weekend and a holiday
            got = live_page.market(now)
            self.assertEqual((got["open"], got["opens_at"][:16]),
                             (is_open, opens))

    def test_bars_in_time_missed_and_waiting(self):
        for minute in (50, 55):
            self.now = at(9, minute)
            self.space.tick()
        self.now = at(10, 7)
        got = live_page.coverage(self.space.ledger, self.now)
        self.assertEqual((got["date"], len(got["bars"])),
                         ("2027-01-05", 69))
        self.assertEqual(got["bars"][:5],
                         ["in_time", "in_time", "missed", "waiting",
                          "waiting"])

    def test_a_day_nobody_ran_is_not_shown_as_missed(self):
        self.now = at(20, 0)
        self.space.tick()
        got = live_page.coverage(self.space.ledger, self.now)
        self.assertEqual((got["date"], set(got["bars"])),
                         ("2027-01-06", {"waiting"}))
        self.now = at(9, 50, day=date(2027, 1, 6))
        self.space.tick()
        got = live_page.coverage(self.space.ledger, at(
            20, 0, day=date(2027, 1, 6)))
        self.assertEqual((got["date"], got["bars"].count("in_time")),
                         ("2027-01-06", 1))

    def test_rule_dates_match_the_rule(self):
        self.now = at(3, 0, day=date(2026, 12, 31))
        self.space.tick(ls.SYMBOLS)
        self.assertEqual(self.live()["rule"]["due"], {
            "40": "2027-03-02", "80": "2027-04-28", "160": "2027-08-23",
            "240": "2027-12-15"})
        self.assertEqual(self.live()["rule"]["starts_at"],
                         "2027-01-04T09:30:00-05:00")

    def test_results_add_up_and_unpriced_trades_are_left_out(self):
        self.space.tick()
        conn = lf.sqlite3.connect(self.space.paper)
        with conn:
            conn.executemany(
                "INSERT INTO positions (symbol,signal_ts,direction,"
                "ledger_id,option_ticker,stop,tp1,risk,opened_at,"
                "entry_spot,entry_ask,status,closed_at,pnl_usd) VALUES "
                "('SPY',?,'CALL',1,'x',1,1,1,'',1,1,?,?,?)",
                [("a", "closed", "1", 50.5), ("b", "unpriced", "2", None),
                 ("c", "closed", "3", -20.25)])
        conn.close()
        got = live_page.history(self.space.paper, self.now)["results"]
        self.assertEqual([r["running_usd"] for r in got], [50.5, 30.25])

    def test_the_page_module_cannot_write_to_a_ledger(self):
        self.space.tick()
        with self.assertRaises(lf.sqlite3.OperationalError):
            live_rule._read(self.space.ledger, "DELETE FROM signals")


class TestCommands(Case):
    def test_insider_command_reads_ledger_then_verdict(self):
        import insider_ledger
        insider_ledger.connect(self.space.insider).close()
        with mock.patch.dict(os.environ, {"SEC_CONTACT": "a@example.invalid"}):
            code, told = self.run_main("insider")
        self.assertEqual(code, 0)
        self.assertIn("Insider purchases: 0", told)
        self.assertIn("COLLECTING", told)

    def test_insider_is_optional(self):
        with mock.patch.dict(os.environ, {"SEC_CONTACT": ""}):
            code, told = self.run_main("insider")
        self.assertEqual(code, 0)
        self.assertIn("not set up", told)
        self.assertFalse(os.path.exists(self.space.insider))

    def test_insider_step_and_alert_only_outside_session(self):
        row = {"symbol": "ABC", "buyer": "Director", "usd": 123456,
               "entry_day": "2023-04-12"}
        result = {"did": ["detect"], "alerts": [row], "errors": []}
        with mock.patch.object(ls.live_insider, "step",
                               return_value=result) as step, \
                mock.patch.object(ls.live_insider, "page",
                                  return_value={"open": [row]}), \
                mock.patch.object(ls, "tell") as tell:
            self.now = at(9, 31, day=date(2023, 4, 11))
            self.space.scan_insider()
            step.assert_not_called()
            self.now = at(22, 20, day=date(2023, 4, 11))
            self.space.scan_insider()
        self.assertEqual(step.call_args.args[0], self.space.insider)
        tell.assert_called_once()
        self.assertIn("ABC", tell.call_args.args[0])
        self.assertIn("Director bought $123,456.00", tell.call_args.args[1])
        self.assertIn("2023-04-12", tell.call_args.args[1])
        with open(self.space.insider_page) as handle:
            self.assertEqual(json.load(handle), {"open": [row]})

    def run_main(self, *argv):
        with contextlib.redirect_stdout(io.StringIO()) as out, \
                contextlib.redirect_stderr(out):
            code = ls.main([*argv, "--home", self.home])
        return code, out.getvalue()

    def test_every_command_is_explained(self):
        with contextlib.redirect_stdout(io.StringIO()) as out:
            self.assertEqual(ls.main([]), 0)
        for name in ls.COMMANDS:
            self.assertIn(f"  {name} ", out.getvalue())

    def test_status(self):
        code, told = self.run_main("status")
        self.assertEqual((code, "not running" in told), (1, True))
        with self.space.only_one(), \
                mock.patch.object(ls, "_power", return_value=None):
            self.assertEqual(self.run_main("status"),
                             (0, "SubMOA is starting\n"))
            self.space.tick()
            code, told = self.run_main("status")
            self.assertEqual(code, 0)
            for part in (f"SubMOA {ls.VERSION} is running", "US market ",
                         "Last update 5 Jan, 16:05", "No open position",
                         "No paper trade has closed yet"):
                self.assertIn(part, told)
            with open(self.space.live) as handle:
                live = json.load(handle)
            live.update(open_positions=[
                {"option_ticker": "+SPY.05JAN2027.P730", "usd_now": -12.3},
                {"option_ticker": "+QQQ.05JAN2027.P669", "usd_now": None}])
            live["paper"].update(closed=2, total_usd_one_contract=5)
            ls.write_json(self.space.live, live)
            told = self.run_main("status")[1]
            self.assertIn("Open: SPY 730 put, -12.30 USD if sold now\n"
                          "Open: QQQ 669 put\n", told)
            self.assertNotIn("No open position", told)
            self.assertIn("Paper trades closed: 2, total +5.00 USD", told)

    def test_modules(self):
        code, told = self.run_main("modules")
        self.assertEqual((code, told), (1, "No module entries yet\n"))
        self.space.tick()
        code, told = self.run_main("modules")
        self.assertEqual(code, 0)
        self.assertIn("0 entries in 0 sessions", told)
        self.assertIn("not a verdict", told)

    def test_backup_and_restore(self):
        self.space.tick()
        code, told = self.run_main("backup")
        path = told.strip().rsplit(": ", 1)[1]
        self.assertEqual((code, os.path.isdir(path)), (0, True))
        code, told = self.run_main("restore", path)
        self.assertEqual((code, "Nothing was restored" in told), (1, True))
        self.assertEqual(self.run_main("restore")[0], 1)
        for name in live_backup.listed(path):
            os.remove(os.path.join(self.home, name))
        code, told = self.run_main("restore", path)
        self.assertEqual((code, "0 signals" in told), (0, True))

    def test_stop_when_nothing_runs(self):
        self.assertEqual(self.run_main("stop"), (0, "SubMOA is not running\n"))

    def test_an_older_copy_is_named_not_killed(self):
        with self.space.only_one(), mock.patch("os.kill") as kill:
            with open(self.space.lock, "w"):
                pass
            code, told = self.run_main("stop")
        kill.assert_not_called()
        self.assertEqual(code, 1)
        self.assertIn("pkill", told)

    def test_the_lock_names_the_running_process_and_survives_a_second(self):
        with self.space.only_one():
            with self.assertRaises(SystemExit), \
                    ls.Space(self.home).only_one():
                pass
            self.assertEqual(self.space.running(), os.getpid())
        self.assertIsNone(self.space.running())

    def test_stop_ends_a_real_process(self):
        code = ("import signal, sys, time, live_space as ls\n"
                "space = ls.Space(sys.argv[1])\n"
                "with space.only_one():\n"
                "    signal.signal(signal.SIGTERM, lambda *_: sys.exit(0))\n"
                "    print('up', flush=True)\n"
                "    time.sleep(60)\n")
        child = subprocess.Popen([sys.executable, "-c", code, self.home],
                                 cwd=lf.HERE, stdout=subprocess.PIPE)
        self.addCleanup(child.stdout.close)
        self.addCleanup(child.kill)
        child.stdout.readline()
        self.assertEqual(self.space.running(), child.pid)
        self.assertEqual(self.run_main("stop"),
                         (0, "SubMOA has stopped\n"))
        self.assertEqual(child.wait(5), 0)


if __name__ == "__main__":
    unittest.main()

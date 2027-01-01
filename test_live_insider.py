"""The real paper ledger, fake providers and a clock in development."""

import fcntl
import json
import os
import tempfile
import unittest
from contextlib import closing
from datetime import date, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

import insider_edgar as edgar
import insider_ledger as db
import insider_rule as rule
import live_insider as live

START = date(2023, 4, 10)
ENV = {"SEC_CONTACT": "research@example.invalid"}


def at(hour, minute, day=START):
    return datetime(day.year, day.month, day.day, hour, minute,
                    tzinfo=rule.ET)


def listing(acc, cik="1", day=START):
    return dict(accession=acc, cik=cik, form="4", filed=day,
                url="https://example.invalid/" + acc + ".txt")


def parsed(row):
    return dict(listing(row["accession"]), issuer_cik=row["cik"],
                symbol="ABC" if row["cik"] == "1" else "XYZ",
                owners=[dict(name="Buyer", cik="10", director=True)],
                trades=[dict(code="P", acquired="A", shares=6000, price=10)])


def prices(symbols, first, last, env, now):
    days = [first + timedelta(days=d) for d in range((last - first).days + 1)]
    bars = [db.Bar(day, 10, 10, 10, 10, 900000, 1)
            for day in days if rule.is_session(day)]
    return dict(source="fake", bars={s: bars for s in symbols}, errors={})


class Paused(Exception):
    pass


class TestSchedule(unittest.TestCase):
    def test_new_york_clock(self):
        self.assertEqual(live.due(at(6, 29), {}), [])
        self.assertEqual(live.due(at(6, 30), {}), ["catch_up"])
        state = {"catch_up": str(START)}
        self.assertEqual(live.due(at(16, 39), state), [])
        self.assertEqual(live.due(at(16, 40), state), ["prices"])
        state["prices"] = str(START)
        self.assertEqual(live.due(at(22, 20), state), ["detect"])
        self.assertEqual(live.due(at(16, 40, date(2023, 4, 8)), {}),
                         ["catch_up"])

    def test_recheck_before_weekend_and_market_holiday(self):
        cases = [
            (date(2023, 4, 17), ["2023-04-14"]),
            (date(2023, 7, 5), ["2023-07-03", "2023-07-04"]),
        ]
        for today, expected in cases:
            with self.subTest(today=today):
                state = {"complete": expected[-1]}
                live.schedule(at(6, 30, today), state, backfill_from=START)
                self.assertEqual([j["day"] for j in state["jobs"]], expected)

    def test_resume_after_outage_and_revisit_gaps(self):
        state = {"complete": "2023-04-13", "holes": ["2023-04-11"]}
        with mock.patch.object(rule, "START", START):
            now = at(6, 30, date(2023, 4, 18))
            live.schedule(now, state)
            live.schedule(now, state)
        self.assertEqual([j["day"] for j in state["jobs"]],
                         ["2023-04-11", "2023-04-14", "2023-04-17"])


class TestStep(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = os.path.join(folder.name, "insider.db")
        start = mock.patch.object(rule, "START", START)
        start.start()
        self.addCleanup(start.stop)
        self.row1, self.row2 = listing("a"), listing("b")
        self.sec = mock.Mock(Paused=Paused)
        self.sec.daily_index.return_value = [self.row1]
        self.sec.latest_feed.return_value = [listing("old", day=date(
            2023, 4, 6)), self.row1, dict(self.row2, form="4/A")]
        self.sec.full_text.return_value = [self.row2]
        self.sec.filing.side_effect = lambda sec, row: row
        self.sec.parse.side_effect = parsed
        self.sec.company_tickers.return_value = {"ABC": "1", "XYZ": "2"}
        self.sources = mock.Mock()
        self.sources.active.return_value = []
        self.api = SimpleNamespace(
            ledger=db, edgar=self.sec, sources=self.sources,
            universe=mock.Mock(), prices=mock.Mock())
        self.api.prices.daily.side_effect = prices
        self.api.universe.snapshot.return_value = dict(
            as_of=START, members={"ABC": dict(cik="1", group="IJH_IJR")})
        self.night = at(22, 20)

    def step(self, now=None, **kwargs):
        return live.step(self.path, now or self.night, "test", ENV,
                         api=self.api, **kwargs)

    def start_detection(self):
        with closing(db.connect(self.path)) as conn:
            db.save(conn, live.KEY, dict(catch_up=str(START),
                                         prices=str(START)))

    def progress(self):
        with closing(db.connect(self.path)) as conn:
            return db.progress(conn, START)

    def test_idle_never_creates_a_file(self):
        self.assertIn("not set up", live.step(
            self.path, self.night, "test", {})["idle"])
        for hour, minute in ((9, 29), (9, 31), (14, 0)):
            self.assertEqual(self.step(at(hour, minute))["did"], [])
        self.assertFalse(os.path.exists(self.path))

    def test_union_sums_once_and_never_fetches_again(self):
        self.start_detection()
        result = self.step()
        self.assertEqual(result["errors"], [])
        self.assertEqual(result["alerts"], [dict(
            symbol="ABC", buyer="Buyer", usd=120000, entry_day="2023-04-11")])
        self.assertEqual(result["fetched"], 2)
        self.assertEqual(self.step()["did"], [])
        morning = self.step(at(6, 30, date(2023, 4, 11)))
        self.assertEqual(morning["alerts"], [])
        self.assertEqual(self.sec.filing.call_count, 2)
        self.assertEqual(len(self.progress()["signals"]), 1)

    def test_cik_resolves_filing_before_prices_and_cross_checks(self):
        self.start_detection()
        members = self.api.universe.snapshot.return_value["members"]
        members["OLD"] = dict(cik="2", group="IJH_IJR")
        self.sec.parse.side_effect = lambda r: dict(
            parsed(r), symbol="NASDAQ:ABC")
        self.sources.active.return_value = ["other"]
        self.sources.check.return_value = dict(
            status="ok", agree=0,
            missing_here=[dict(symbol="OLD", issuer_cik="0000000001")])
        self.sec.recent_for.return_value = []
        result = self.step()
        self.assertEqual(result["errors"], [])
        self.assertEqual(self.sec.recent_for.call_args.args[1], "1")
        self.assertEqual(self.sources.check.call_args.args[2][0]["symbol"],
                         "ABC")
        self.assertEqual(self.api.prices.daily.call_args.args[0], ["ABC"])
        self.assertEqual(len(result["alerts"]), 1)

    def test_price_names_use_late_alias_and_skip_missing_tickers(self):
        rows = [dict(symbol="OLD", pricing_symbol="ABC"), dict(symbol=None),
                dict(symbol="XYZ"), dict(symbol="")]
        self.assertEqual(list(live._price_names(rows)), ["ABC", "XYZ"])

    def test_next_morning_crossing_alerts_once_after_prices_resume(self):
        self.start_detection()
        self.sec.full_text.return_value = []
        self.assertEqual(self.step()["alerts"], [])
        self.assertTrue(self.progress()["formed"])
        self.sec.full_text.return_value = [self.row2]
        self.api.prices.daily.side_effect = live._Yield
        now = at(6, 30, date(2023, 4, 11))
        first = self.step(now, seconds=10)
        self.assertEqual(first["alerts"], [])
        self.assertTrue(first["unfinished"])
        self.api.prices.daily.side_effect = prices
        resumed = self.step(now + timedelta(minutes=1))
        self.assertEqual(resumed["alerts"], [dict(
            symbol="ABC", buyer="Buyer", usd=120000, entry_day="2023-04-11")])
        self.assertEqual(self.step(now + timedelta(minutes=2))["alerts"], [])
        self.assertEqual(self.sec.filing.call_count, 2)
        self.assertEqual(self.progress()["signals"][0]["late"], 0)

    def test_crossing_after_entry_open_is_recorded_without_alert(self):
        self.start_detection()
        self.sec.full_text.return_value = []
        self.step()
        self.sec.full_text.return_value = [self.row2]
        later = self.step(at(16, 22, date(2023, 4, 11)))
        self.assertEqual(later["alerts"], [])
        self.assertEqual(len(self.progress()["purchases"]), 2)
        self.assertEqual(self.progress()["signals"], [])

    def test_nothing_runs_before_start(self):
        self.assertEqual(self.step(at(22, 20, START - live.DAY))["did"], [])
        self.assertFalse(os.path.exists(self.path))
        self.sec.Sec.assert_not_called()

    def test_price_pass_enters_only_after_the_completed_session(self):
        self.start_detection()
        self.step()
        day = date(2023, 4, 11)
        self.step(at(6, 30, day))
        self.assertEqual(self.progress()["signals"][0]["status"], "open")
        result = self.step(at(16, 40, day))
        self.assertEqual(result["errors"], [])
        self.assertEqual(result["enter"], 1)
        page = live.page(self.path, at(16, 40, day), result)
        self.assertEqual(page["counts"]["counted"], 1)
        self.assertEqual(page["open"][0]["mark"], 10)
        self.assertNotIn("signals", page)

    def test_a_trial_is_kept_out_of_the_forward_count(self):
        self.step(backfill_from=START)
        result = self.step(backfill_from=START)
        self.assertEqual(result["alerts"], [])
        data = db.read(self.path)
        self.assertEqual(data["counts"]["backfill"], 1)
        self.assertEqual(data["counts"]["forward"], 0)
        self.assertEqual(self.step(backfill_from=START)["did"], [])

    def test_real_small_purchases_are_kept_but_not_alerted(self):
        day = date(2023, 9, 20)
        path = Path(__file__).parent / "testdata/insider/edgar_form4_buy.txt"
        text = path.read_text(encoding="utf-8")
        row = listing("0001493152-23-033142", day=day)
        self.sec.daily_index.return_value = [row]
        self.sec.latest_feed.return_value = []
        self.sec.full_text.return_value = []
        self.sec.Sec.return_value = edgar.Sec(
            ENV["SEC_CONTACT"], get=lambda url, headers: text)
        self.sec.filing.side_effect = edgar.filing
        self.sec.parse.side_effect = edgar.parse
        self.step(at(16, 40, day), backfill_from=day)
        result = self.step(at(22, 20, day), backfill_from=day)
        self.assertEqual(result["alerts"], [])
        self.assertEqual(result["fetched"], 1)
        with closing(db.connect(self.path)) as conn:
            data = db.progress(conn, day)
        self.assertEqual(data["signals"], [])
        self.assertEqual([p["symbol"] for p in data["purchases"]],
                         ["ABEO", "ABEO"])

    def test_fault_in_an_earlier_price_pass_does_not_block_detection(self):
        with mock.patch.object(db, "pending", side_effect=OSError("down")):
            result = self.step()
        self.assertTrue(result["errors"])
        self.assertEqual(self.step()["fetched"], 2)
        self.assertEqual(self.step()["did"], ["prices 2023-04-10"])

    def test_overlapping_batch_cannot_write_the_same_ledger(self):
        with open(self.path + ".lock", "a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            result = self.step()
        self.assertTrue(result["errors"])
        self.assertFalse(os.path.exists(self.path))

    def test_a_short_batch_resumes_after_a_filing(self):
        self.start_detection()
        self.sec.filing.side_effect = [self.row1, live._Yield, self.row2]
        self.assertTrue(self.step(seconds=10)["unfinished"])
        data = self.progress()
        self.assertEqual((len(data["purchases"]), data["signals"]), (1, []))
        self.assertEqual(self.step()["fetched"], 1)
        self.assertEqual(len(self.progress()["signals"]), 1)
        self.assertEqual(self.sec.daily_index.call_count, 1)

    def test_feed_alone_is_not_complete(self):
        self.start_detection()
        self.sec.daily_index.return_value = None
        self.sec.full_text.side_effect = OSError("sensitive URL")
        self.sec.latest_feed.return_value = [self.row1, self.row2]
        first = self.step()
        self.assertNotIn("sensitive URL", str(first))
        self.assertEqual(first["holes"], [str(START)])
        self.assertFalse(self.progress()["formed"])
        self.sec.full_text.side_effect = None
        second = self.step(at(6, 30, date(2023, 4, 11)))
        self.assertEqual(second["holes"], [])
        self.assertEqual(len(second["alerts"]), 1)

    def test_bad_xml_is_retried_and_does_not_hide_other_buys(self):
        self.start_detection()
        self.sec.daily_index.return_value = [listing("0", "2"), self.row1]
        self.sec.parse.side_effect = lambda r: parsed(r) if r["cik"] == "1" \
            else None
        result = self.step()
        self.assertEqual(self.sec.filing.call_args_list[0].args[1]["cik"], "1")
        self.assertEqual(result["fetched"], 5)
        self.assertEqual(len(result["alerts"]), 1)
        self.assertEqual(self.progress()["failed"], 1)

    def test_a_cross_check_can_only_suggest_a_document(self):
        self.start_detection()
        self.sec.full_text.return_value = []
        self.sources.active.return_value = ["other"]
        self.sources.check.return_value = dict(
            status="ok", agree=0, missing_here=[dict(symbol="ABC", usd=999)])
        self.sec.recent_for.return_value = [self.row2]
        result = self.step()
        self.assertEqual(result["alerts"][0]["usd"], 120000)
        self.sec.recent_for.assert_called_once()

    def test_sec_pause_is_not_a_failed_filing(self):
        self.start_detection()
        self.sec.filing.side_effect = [Paused, self.row1, self.row2]
        self.assertTrue(self.step()["paused"])
        self.assertEqual(self.step()["did"], [])
        self.assertEqual(self.sec.filing.call_count, 1)
        self.assertEqual(self.progress()["remaining"], 2)
        morning = self.step(at(6, 30, date(2023, 4, 11)))
        self.assertEqual(morning["fetched"], 2)

    def test_only_one_provider_pauses_after_a_quota_response(self):
        self.start_detection()
        self.sources.active.return_value = ["one", "two"]
        self.sources.check.side_effect = [
            dict(status="paused"), dict(status="ok", agree=1, missing_here=[])]
        result = self.step()
        self.assertIn("one: paused", result["errors"])
        self.assertEqual(self.sources.check.call_count, 2)
        self.assertEqual(len(result["alerts"]), 1)

    def test_prices_in_batches_stop_on_quota(self):
        self.api.prices.daily.side_effect = None
        self.api.prices.daily.return_value = dict(
            source="yahoo", bars={}, errors={"IJR": "429"}, paused=True)
        result = self.step(at(16, 40))
        self.assertEqual(self.api.prices.daily.call_count, 1)
        self.assertIn("prices: 2 unavailable", result["errors"])

    def test_quarterly_audit_checks_purchases_and_signals(self):
        self.start_detection()
        self.step()
        with closing(db.connect(self.path)) as conn:
            db.save(conn, live.KEY, dict(complete="2023-07-14"))
        self.sec.quarterly_audit.return_value = [dict(
            self.row1, issuer_cik="1", symbol="ABC", owner_cik="10",
            accessions=["a", "b"], usd=120000)]
        result = self.step(at(6, 30, date(2023, 7, 15)))
        if not result.get("audit"):
            result = self.step(at(6, 31, date(2023, 7, 15)))
        self.assertEqual(result["audit"], {"name": "2023 Q2", "problem": ""})
        with closing(db.connect(self.path)) as conn:
            data = json.loads(conn.execute(
                "SELECT comparison FROM source_checks "
                "WHERE source='quarterly_audit'").fetchone()[0])
        self.assertEqual(data["signals"]["agree"], 1)
        self.assertEqual(data["purchases"]["agree"], 1)

    def test_audit_downloads_beside_ledger_and_cleans_stale_directories(self):
        with closing(db.connect(self.path)) as conn:
            db.save(conn, live.KEY, dict(complete="2023-07-15"))
        home = Path(self.path).parent
        stale = home / ".insider-audit-interrupted"
        stale.mkdir()
        (stale / "partial.zip").touch()
        other = home / "other"
        other.mkdir()
        link = home / ".insider-audit-link"
        link.symlink_to(other, target_is_directory=True)
        locations = []

        def audit(sec, year, quarter, folder):
            locations.append(Path(folder))
            (Path(folder) / "partial.zip").touch()
            raise OSError("connection lost")

        self.sec.quarterly_audit.side_effect = audit
        result = self.step(at(6, 30, date(2023, 7, 16)))
        self.assertEqual(result["audit"]["problem"], "OSError")
        location, = locations
        self.assertEqual(location.parent, home)
        self.assertTrue(location.name.startswith(".insider-audit-"))
        self.assertFalse(location.exists())
        self.assertFalse(stale.exists())
        self.assertTrue(other.is_dir())
        self.assertTrue(link.is_symlink())

    def test_tiny_threshold_crossing_still_counts_as_a_miss(self):
        self.start_detection()
        self.sec.full_text.return_value = []
        self.sec.parse.side_effect = lambda row: dict(
            parsed(row), trades=[dict(code="P", acquired="A", shares=10000,
                                     price=9.99)])
        self.step()
        with closing(db.connect(self.path)) as conn:
            db.save(conn, live.KEY, dict(complete="2023-07-15"))
        self.sec.quarterly_audit.return_value = [dict(
            self.row1, issuer_cik="1", symbol="NASDAQ:ABC", owner_cik="10",
            accessions=["a", "b"], usd=100000)]
        now = at(6, 30, date(2023, 7, 16))
        result = self.step(now)
        self.assertIn("threshold", result["audit"]["problem"])
        with closing(db.connect(self.path)) as conn:
            data = json.loads(conn.execute(
                "SELECT comparison FROM source_checks "
                "WHERE source='quarterly_audit'").fetchone()[0])
        self.assertEqual(data["purchases"]["different"], 0)
        self.assertEqual(len(data["crossings"]), 1)
        self.assertEqual(data["signals"]["missing_here"], 1)
        self.assertEqual(data["would_count"], [
            dict(filed=str(START), issuer_cik="1", symbol="NASDAQ:ABC")])
        self.assertEqual(self.api.prices.daily.call_args.args[0], ["ABC"])
        self.assertEqual(self.step(now)["fetched"], 1)
        self.assertEqual(self.progress()["signals"], [])

    def test_unposted_audit_is_visible_and_retried_the_next_day(self):
        with closing(db.connect(self.path)) as conn:
            db.save(conn, live.KEY, dict(complete="2023-07-15"))
        self.sec.quarterly_audit.return_value = None
        now = at(6, 30, date(2023, 7, 16))
        result = self.step(now)
        page = live.page(self.path, now, result)
        path = self.path + ".json"
        with open(path, "w") as handle:
            json.dump(page, handle)
        sec, scan, audit = live.health(path, now, ENV)
        self.assertEqual(audit, ("problem", "2023 Q2: not posted"))
        self.assertEqual((sec[0], scan[0]), ("ok", "ok"))
        self.assertEqual(self.step(now)["did"], [])
        self.sec.quarterly_audit.return_value = []
        result = self.step(now + live.DAY)
        self.assertEqual(result["did"], ["catch_up 2023-07-14"])
        result = self.step(now + live.DAY + timedelta(minutes=1))
        self.assertEqual(result["audit"]["problem"], "")
        self.assertEqual(self.sec.quarterly_audit.call_count, 2)

    def test_bad_database_cannot_stop_the_loop(self):
        result = live.step(self.path + "/missing", self.night, "test",
                           ENV, api=self.api)
        self.assertTrue(result["errors"])

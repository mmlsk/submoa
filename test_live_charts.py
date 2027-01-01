"""Test the read-only path with deterministic bars, a local server and a fake clock."""
import contextlib
import gzip
import io
import json
import os
import sqlite3
import tempfile
import unittest
import urllib.error
import urllib.request
from dataclasses import replace
from datetime import datetime, timedelta
from unittest import mock

import context
import live_charts as charts
import live_forward as lf
import live_page
import live_paper
import live_space
import module_ledger
import scanner

BARS = [replace(b, ts=b.ts.replace(tzinfo=lf.ET))
        for b in scanner.demo_bars(10, seed=43)]
END = BARS[-1].ts
DAY = END.date().isoformat()
AT = datetime(2027, 1, 5, 10, 30, 20, tzinfo=lf.ET)


def quote(at=AT, bid=101.10, ask=101.30):
    return {"bbt": at.replace(tzinfo=None).isoformat(),
            "UTCOffset": -300, "bbp": bid, "bap": ask}


class TestStudies(unittest.TestCase):
    def test_sidecar_never_changes_a_state_or_signal(self):
        plain, extra, shapes = [], [], {}
        a = scanner.scan(BARS, scanner.Config(), plain)
        b = scanner.scan(BARS, scanner.Config(), extra, chart_out=shapes)
        self.assertTrue(a)
        self.assertEqual((a, plain), (b, extra))
        self.assertEqual(len(shapes), 78)
        self.assertEqual({t[:10] for t in shapes}, {DAY})
        frame = charts.frame(BARS, 5, extra, shapes)
        self.assertEqual(len(frame["bars"]), len(frame["studies"]))
        self.assertEqual(frame["maxima"], scanner.COMPONENT_MAX)
        for entry, bar, item in zip(extra[-78:], frame["bars"], frame["studies"]):
            self.assertEqual(bar[0], charts.minute(datetime.fromisoformat(entry["ts"])))
            if entry["evaluated"]:
                self.assertEqual(item["plan"], entry["plan"])
                self.assertEqual(bar[6:8], [entry["call_score"], entry["put_score"]])
                for k, v in {**entry["levels"], **entry["detail"]}.items():
                    self.assertEqual(item[k], v)
                for side in ("call", "put"):
                    self.assertEqual(dict(zip(frame["components"], item[side])),
                                     entry[side + "_components"])
            else:
                self.assertEqual(bar[6:], [None, None, entry["gate"]])
                self.assertNotIn("plan", item)
                self.assertNotIn("call", item)
                self.assertIn("ema20", item)
                self.assertIn("volume", item)
        json.dumps(frame, allow_nan=False)

    def test_confirmation_and_zone_bounds_have_no_lookahead(self):
        def scan(bars):
            out, states = {}, []
            scanner.scan(bars, scanner.Config(), states, chart_out=out)
            return out, charts.frame(bars, 5, states, out)
        whole, frame = scan(BARS)
        self.assertTrue(frame["zones"])
        for cut in (77, 65, 41, 2):
            partial, earlier = scan(BARS[:-cut])
            self.assertEqual(partial, {key: whole[key] for key in partial})
            self.assertEqual(earlier["studies"], frame["studies"][:-cut])
        for z in frame["zones"]:
            born = datetime.fromisoformat(z["born"])
            self.assertGreaterEqual(z["top"], z["bottom"])
            self.assertGreaterEqual(z["last"], z["first"])
            self.assertGreaterEqual(z["first"], charts.minute(born) if born.date() == END.date() else 570)
            actual = [charts.minute(datetime.fromisoformat(at)) for at, s in whole.items()
                      if (z["kind"], z["top"], z["bottom"], z["born"]) in s["zones"]]
            self.assertEqual((z["first"], z["last"]), (min(actual), max(actual)))

    def test_no_candle_inserted_and_no_15m_bucket_over_a_gap(self):
        gap = BARS[:-2] + [BARS[-1]]
        self.assertEqual([b[0] for b in charts.frame(gap, 5)["bars"][-2:]], [945, 955])
        self.assertEqual(charts.frame(context.wider(gap, 15), 15)["bars"][-1][0], 930)
        early = [replace(BARS[-1], ts=datetime(2027, 11, 26, 9, 30, tzinfo=lf.ET))]
        frame = charts.frame(early, 1)
        self.assertEqual(frame["slots"], 210)
        self.assertIsNone(frame["previous_close"])
        self.assertIsNone(frame["studies"][0]["rsi"])

    def test_module_readings_do_not_become_signals_or_plans(self):
        wider, parts = context.wider(BARS, 15), {}
        plain = module_ledger.fires(wider, minutes=15, five=BARS)
        with_view = module_ledger.fires(wider, minutes=15, five=BARS, chart_out=parts)
        self.assertEqual(plain, with_view)
        view = charts.frame(wider, 15, **parts)
        self.assertTrue(any(item.get("call") for item in view["studies"]))
        self.assertTrue(all(b[6:8] == [None, None] for b in view["bars"]))
        self.assertTrue(all("plan" not in item for item in view["studies"]))


class SpaceCase(unittest.TestCase):
    def setUp(self):
        home = tempfile.TemporaryDirectory()
        self.addCleanup(home.cleanup)
        self.now = AT
        self.space = live_space.Space(home.name, lambda: self.now,
                                     lambda s: (BARS, []), lambda _: {},
                                     lambda: (self.now.isoformat(), 15.0))
        self.space.minute_bars_from = None


class TestRecorded(SpaceCase):
    def test_filter_forward_session_no_other_etf_or_backfill(self):
        with contextlib.closing(lf.connect(self.space.ledger)) as db:
            for mode, symbol, at in [("forward", "SPY", END), ("forward", "QQQ", END),
                                     ("backfill", "SPY", END), ("forward", "SPY", END - timedelta(days=1))]:
                db.execute("""INSERT INTO signals(mode,symbol,signal_ts,direction,
                    score,entry,stop,tp1,tp2,tp3,recorded_at,status,outcome_ts)
                    VALUES (?,?,?,'CALL',9.25,100,99,101,102,103,?,'SL',?)""",
                           (mode, symbol, at.isoformat(), at.isoformat(), END.isoformat()))
            db.commit()
        rows = charts.signals(self.space.ledger, "SPY", DAY)
        self.assertEqual(len(rows), 1)
        self.assertEqual((rows[0]["tp3"], rows[0]["status"], rows[0]["outcome_ts"]),
                         (103, "SL", END.isoformat()))
        self.assertFalse(charts.signals(self.space.ledger, "IWM", DAY))

    def test_barrier_uses_bars_held_not_the_last_mark(self):
        chart = {"date": DAY, "bars": [[570], [575], [585], [590], [595]], "frames": {}}
        with contextlib.closing(module_ledger.connect(self.space.modules)) as db:
            for i, state, price, exit_, count in [
                    (0, "closed", 100, "TP", 2), (1, "no_entry", None, None, None),
                    (2, "open", 101, "SL", 1), (3, "open", None, None, None)]:
                ts = END.replace(hour=9, minute=30 + 5 * i).isoformat()
                db.execute("""INSERT INTO fires(definition,module,symbol,direction,
                  timeframe,signal_ts,recorded_at,late,price,atr,regime,regime_detail,
                  context,status,entry,stop,target,barrier,bars_held,through)
                  VALUES('test','orb','SPY','CALL',5,?,?,?,100,1,'unknown','{}','{}',
                         ?,?,99,101,?,?,?)""",
                           (ts, ts, int(i == 0), state, price, exit_, count, END.isoformat()))
            db.commit()
        late, none, touched, pending = charts.setups(self.space.modules, "SPY", chart)
        self.assertEqual((late["entry_minute"], late["exit_minute"], late["late"]), (575, 590, 1))
        self.assertEqual(none["status"], "no_entry")
        self.assertNotIn("entry_minute", none)
        self.assertEqual((touched["status"], touched["barrier"], touched["exit_minute"]),
                         ("open", "SL", 590))
        self.assertNotIn("exit_minute", pending)

    def test_real_tick_uses_the_already_fetched_bars(self):
        def minute_candles(symbol):
            return [replace(b, ts=b.ts + timedelta(minutes=i)) for b in BARS[-78:] for i in range(5)]
        self.now = END + timedelta(minutes=5, seconds=20)
        self.space.minute_bars_from = mock.Mock(side_effect=minute_candles)
        with mock.patch.dict(os.environ, {"MINUTE_BARS": "on"}):
            result = self.space.tick(["SPY"])["scan"]
        self.assertFalse(result["errors"])
        self.space.minute_bars_from.assert_called_once_with("SPY")
        with open(self.space.chart) as handle:
            doc = json.load(handle)["SPY"]
        self.assertEqual(len(doc["frames"]["1"]["bars"]), 390)
        self.assertEqual(len(doc["frames"]["15"]["bars"]), 26)
        self.assertTrue(doc["setups"])
        self.assertTrue(all(s["timeframe"] in (1, 5, 15) for s in doc["setups"]))
        self.assertEqual(set(self.space.chart_basis["SPY"]), {1, 5, 15})
        self.space.minute_bars_from = lambda s: BARS[:-78]
        with mock.patch.dict(os.environ, {"MINUTE_BARS": "on"}):
            self.space.tick(["SPY"])
        self.assertEqual(set(self.space.charts["SPY"]["frames"]), {"15"})
        self.assertNotIn(1, self.space.chart_basis["SPY"])

    def test_chart_never_turns_on_the_minute_ledger(self):
        self.space.minute_bars_from = mock.Mock(return_value=BARS)
        with mock.patch.dict(os.environ, {"MINUTE_BARS": "off"}):
            self.space.tick(["SPY"])
        self.space.minute_bars_from.assert_not_called()
        self.assertFalse(self.space.charts["SPY"]["minute_enabled"])
        self.assertNotIn("1", self.space.charts["SPY"]["frames"])

    def test_bad_ancillary_read_never_takes_the_chart_or_other_ledgers(self):
        with mock.patch.object(charts, "setups", side_effect=sqlite3.Error), \
                contextlib.redirect_stderr(io.StringIO()):
            result = self.space.tick(["SPY"])
        self.assertEqual(result["scan"]["errors"], {})
        self.assertIsNone(self.space.charts["SPY"]["setups"])
        self.assertIsInstance(self.space.charts["SPY"]["signals"], list)
        self.assertTrue(self.space.charts["SPY"]["bars"])
        with mock.patch.object(live_page, "chart", side_effect=ValueError), \
                contextlib.redirect_stderr(io.StringIO()):
            self.space.tick(["SPY"])
        self.assertNotIn("SPY", self.space.charts)
        self.assertNotIn("SPY", self.space.chart_basis)


class TestQuotes(SpaceCase):
    def setUp(self):
        super().setUp()
        self.fetch = mock.Mock(return_value={"SPY.US": quote()})
        self.tape = charts.QuoteTape(self.space, self.fetch)

    def test_one_fixed_request_for_all_tabs_and_only_fresh_mid(self):
        self.fetch.return_value["QQQ.US"] = quote(AT - timedelta(seconds=29))
        first = self.tape.read()
        self.assertAlmostEqual(first["quotes"]["SPY"]["mid"], 101.2)
        self.assertIn("QQQ", first["quotes"])
        self.now += timedelta(seconds=2)
        self.assertNotIn("QQQ", self.tape.read()["quotes"])
        self.fetch.assert_called_once_with(["SPY.US", "QQQ.US", "IWM.US"], timeout=4)
        self.now += timedelta(seconds=30)
        self.assertFalse(self.tape.read()["quotes"])
        self.assertEqual(self.fetch.call_count, 2)

    def test_early_close_weekend_holiday_never_contact_provider(self):
        for day, hour in [((2027, 11, 26), 13), ((2027, 1, 1), 12),
                          ((2027, 1, 2), 11), ((2027, 1, 4), 16), ((2027, 1, 4), 9)]:
            self.now = datetime(*day, hour, 1, tzinfo=lf.ET)
            self.assertEqual(self.tape.read(), {"state": "closed", "quotes": {}})
        self.fetch.assert_not_called()

    def test_bad_ticker_does_not_hide_siblings_or_leak_errors(self):
        for item in [[], "bad", None, {}, quote(bid="NaN"), quote(bid=110),
                     quote(bid=-1), quote(AT + timedelta(seconds=1))]:
            fetch = lambda *a, **kw: {"SPY.US": item, "IWM.US": quote()}
            got = charts.QuoteTape(self.space, fetch).read()
            self.assertEqual(list(got["quotes"]), ["IWM"])
            json.dumps(got, allow_nan=False)
        self.fetch.side_effect = ValueError("private response")
        got = self.tape.read()
        self.assertEqual(got["state"], "unavailable")
        self.assertNotIn("private", str(got))

    def test_provider_and_paper_pauses_are_respected(self):
        error = urllib.error.HTTPError("test", 429, "stop", {}, None)
        self.addCleanup(error.close)
        self.fetch.side_effect = error
        self.assertEqual(self.tape.read()["state"], "paused")
        self.now += timedelta(minutes=14)
        self.assertEqual(self.tape.read()["state"], "paused")
        self.fetch.assert_called_once()
        with contextlib.closing(live_paper.connect(self.space.paper)) as db:
            db.execute("INSERT INTO meta VALUES ('pause_until',?)",
                       ((self.now + timedelta(minutes=12)).isoformat(),))
            db.commit()
        self.now += timedelta(minutes=2)
        self.assertEqual(self.tape.read()["state"], "paused")
        self.fetch.assert_called_once()

    def test_preview_has_no_invented_candle_and_requires_adjacency(self):
        end = AT.replace(minute=25, second=0)
        closes = tuple(b.close for b in BARS[-45:])
        self.space.chart_basis["SPY"] = {5: (end, closes)}
        with mock.patch.object(scanner, "scan", side_effect=AssertionError):
            p = self.tape.read()["quotes"]["SPY"]["preview"]["5"]
        self.assertEqual(set(p), {"after", "ema9", "ema20", "rsi", "macd_hist"})
        self.assertAlmostEqual(p["ema9"], scanner.ema_series([*closes, 101.2], 9)[-1], places=5)
        for offset in (0, 299, 600, 86500):
            self.assertIsNone(charts.preview((end, closes), end + timedelta(seconds=offset), 101, 5))
        self.assertIsNone(charts.preview((end, (1, 2)), AT, 101, 5))


class TestEndpoints(SpaceCase):
    def test_exact_routes_gzip_and_etag_after_atomic_replacement(self):
        self.now = AT.replace(day=1)
        server = live_page.serve(self.space, 0)
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        url = "http://127.0.0.1:%s" % server.server_address[1]
        for name in ("/chart.js", "/chart-plot.js", "/chart.css", "/submoa.pine"):
            with urllib.request.urlopen(url + name, timeout=3) as answer:
                body = answer.read()
                self.assertTrue(body)
                if name.endswith(".pine"):
                    self.assertTrue(body.startswith(b"//@version=6"))
                    self.assertIn(b"force_overlay=true", body)
                    self.assertNotIn(b"strategy.entry(", body)
        with urllib.request.urlopen(url + "/quotes.json?tickers=OTHER", timeout=3) as answer:
            self.assertEqual(json.load(answer)["state"], "closed")
        with self.assertRaises(urllib.error.HTTPError) as exc:
            urllib.request.urlopen(url + "/live_charts.py", timeout=3)
        self.assertEqual(exc.exception.code, 404)
        exc.exception.close()
        payload = {"SPY": charts.frame(BARS, 5)}
        live_space.write_json(self.space.chart, payload)
        request = urllib.request.Request(url + "/chart.json", headers={"Accept-Encoding": "gzip"})
        with urllib.request.urlopen(request, timeout=3) as answer:
            self.assertEqual(gzip.decompress(answer.read()).strip()[:1], b"{")
            tag = answer.headers["ETag"]
        request.add_header("If-None-Match", tag)
        with self.assertRaises(urllib.error.HTTPError) as exc:
            urllib.request.urlopen(request, timeout=3)
        self.assertEqual(exc.exception.code, 304)
        exc.exception.close()
        live_space.write_json(self.space.chart, {"QQQ": {}})
        with urllib.request.urlopen(request, timeout=3) as answer:
            self.assertNotEqual(answer.headers["ETag"], tag)
            self.assertEqual(json.load(answer), {"QQQ": {}})

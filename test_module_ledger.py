import contextlib
import os
import sqlite3
import tempfile
import unittest
from datetime import datetime, timedelta
from unittest import mock

import context
import history_modules
import history_replay as hr
import module_ledger as ml
import regime
import scanner
from scanner import Bar

BARS = scanner.demo_bars(days=23)
DAY = BARS[-1].ts.date()


def bar(minute, open_, high, low, close, day=4):
    return Bar(datetime(2027, 1, day, 9, 30) + timedelta(minutes=minute),
               open_, high, low, close, 1000.0)


def flat(start, end, price=100.0, day=4):
    """Bars that do nothing, from one minute of the session to another."""
    return [bar(m, price, price + 0.1, price - 0.1, price, day)
            for m in range(start, end, 5)]


def fire(minute=0, direction="CALL", atr=1.0):
    return {"module": "orb", "direction": direction, "atr": atr,
            "signal_ts": (datetime(2027, 1, 4, 9, 30)
                          + timedelta(minutes=minute)).isoformat()}


class TestEntries(unittest.TestCase):
    def test_an_entry_uses_nothing_after_its_own_bar(self):
        whole = ml.fires(BARS)
        self.assertGreater(len(whole), 20)
        for cut in (len(BARS) - 60, len(BARS) - 31, len(BARS) - 2):
            last = BARS[cut - 1].ts.isoformat()
            self.assertEqual(
                ml.fires(BARS[:cut]),
                [f for f in whole if f["signal_ts"] <= last])

    def test_a_module_fires_when_it_switches_on_for_one_side_only(self):
        states = []
        scanner.scan(BARS, scanner.Config(min_score=99.0), state_out=states)
        scored = [s for s in states if s["evaluated"]
                  and s["ts"][:10] == DAY.isoformat()]
        at = {s["ts"]: i for i, s in enumerate(scored)}
        fires = [f for f in ml.fires(BARS) if f["module"] in ml.SCORED]
        for f in fires:
            own, other = ("call_components", "put_components") \
                if f["direction"] == "CALL" \
                else ("put_components", "call_components")
            now, before = scored[at[f["signal_ts"]]], \
                scored[at[f["signal_ts"]] - 1]
            least = ml.ON * scanner.COMPONENT_MAX[f["module"]]
            self.assertGreaterEqual(now[own][f["module"]], least)
            self.assertLess(before[own][f["module"]], least)
            self.assertLess(now[other][f["module"]], least)
            self.assertEqual(f["atr"], now["plan"]["atr"])
        keys = [(f["module"], f["direction"], f["signal_ts"]) for f in fires]
        self.assertEqual(len(keys), len(set(keys)))
        self.assertNotIn(scored[0]["ts"], {f["signal_ts"] for f in fires})

    def test_the_trend_module_fires_when_the_label_turns(self):
        readings = {ts.isoformat(): r["label"]
                    for ts, r in regime.read(BARS).items()}
        got = [f for f in ml.fires(BARS) if f["module"] == ml.NOISE]
        self.assertTrue(got)
        for f in got:
            self.assertEqual(readings[f["signal_ts"]], "trend_up"
                             if f["direction"] == "CALL" else "trend_down")
            self.assertEqual(f["regime"]["label"], readings[f["signal_ts"]])

    def test_the_scanner_is_left_as_it_was(self):
        before = scanner.scan(BARS, scanner.Config())
        ml.fires(BARS)
        self.assertEqual(scanner.scan(BARS, scanner.Config()), before)
        self.assertEqual(scanner.Config().min_score, 9.0)

    def test_a_regime_fault_leaves_every_setup_with_unknown(self):
        with mock.patch.object(regime, "read", side_effect=KeyError("x")):
            got = ml.fires(BARS)
        usual = [f for f in ml.fires(BARS) if f["module"] != ml.NOISE]
        self.assertEqual([(f["module"], f["signal_ts"]) for f in got],
                         [(f["module"], f["signal_ts"]) for f in usual])
        self.assertEqual({f["regime"]["label"] for f in got}, {"unknown"})
        self.assertIn("KeyError", got[0]["regime"]["reason"])

    def test_a_context_fault_leaves_every_setup_with_the_reason(self):
        with mock.patch.object(context, "together",
                               side_effect=KeyError("x")):
            got = ml.fires(BARS)
        usual = [f for f in ml.fires(BARS) if f["module"] in ml.SCORED
                 or f["module"] == ml.NOISE]
        self.assertEqual([(f["module"], f["signal_ts"]) for f in got],
                         [(f["module"], f["signal_ts"]) for f in usual])
        self.assertIn("KeyError", got[0]["context"]["reason"])
        self.assertEqual(ml.known(ml.flat(got[0], "SPY"))["others"],
                         "unknown")

    def test_too_few_bars(self):
        self.assertEqual(ml.fires(BARS[:59]), [])


class TestOutcome(unittest.TestCase):
    def test_target(self):
        session = [bar(0, 100, 100, 100, 100),
                   bar(5, 100.2, 100.5, 100, 100.4),
                   bar(10, 100.4, 101.3, 100.3, 101.0)]
        got = ml.outcome(fire(), session)
        self.assertEqual((got["entry"], got["stop"], got["target"]),
                         (100.2, 99.2, 101.2))
        self.assertEqual((got["barrier"], got["r"], got["bars_held"]),
                         ("TP", 1.0, 2))
        self.assertEqual(got["status"], "open")     # the hour is not over
        self.assertNotIn("bp_60", got)

    def test_a_bar_that_touches_both_counts_as_the_stop(self):
        session = [bar(0, 100, 100, 100, 100), bar(5, 100, 101.5, 98.9, 101)]
        got = ml.outcome(fire(), session)
        self.assertEqual((got["barrier"], got["r"]), ("SL", -1.0))
        session = [bar(0, 100, 100, 100, 100), bar(5, 100, 101.5, 98.9, 99)]
        got = ml.outcome(fire(direction="PUT"), session)
        self.assertEqual((got["barrier"], got["r"]), ("SL", -1.0))

    def test_a_gap_through_the_stop_fills_at_the_open(self):
        session = [bar(0, 100, 100, 100, 100), bar(5, 100, 100.2, 99.8, 100),
                   bar(10, 98.5, 98.7, 98.4, 98.6)]
        got = ml.outcome(fire(), session)
        self.assertEqual((got["barrier"], got["r"]), ("SL", -1.5))
        session[2] = bar(10, 101.5, 101.6, 101.4, 101.5)
        got = ml.outcome(fire(direction="PUT"), session)
        self.assertEqual((got["barrier"], got["r"]), ("SL", -1.5))

    def test_a_put_wins_when_price_falls(self):
        session = [bar(0, 100, 100, 100, 100), bar(5, 100, 100.2, 98.9, 99)]
        got = ml.outcome(fire(direction="PUT"), session)
        self.assertEqual((got["barrier"], got["r"]), ("TP", 1.0))

    def test_everything_ends_ten_minutes_before_the_close(self):
        session = flat(0, 390)
        session[-3] = bar(375, 100, 100.6, 99.9, 100.5)     # ends 15:50
        session[-1] = bar(385, 100, 103, 100, 103)          # not used
        got = ml.outcome(fire(), session)
        self.assertEqual((got["status"], got["barrier"], got["bars_held"]),
                         ("closed", "TIME", 75))
        self.assertAlmostEqual(got["r"], 0.5)
        self.assertAlmostEqual(got["bp_close"], 50.0)
        self.assertAlmostEqual(got["bp_60"], 0.0)
        self.assertEqual(got["through"], "2027-01-04T15:45:00")

    def test_an_early_close_ends_earlier(self):
        session = flat(0, 210)                  # a 13:00 close
        session[-3] = bar(195, 100, 100.6, 99.9, 100.5)
        got = ml.outcome(fire(), session[:-1], close_minutes=13 * 60)
        self.assertEqual((got["status"], got["barrier"]), ("closed", "TIME"))
        self.assertAlmostEqual(got["bp_close"], 50.0)
        self.assertEqual(ml.outcome(fire(), session[:-4],
                                    close_minutes=13 * 60)["status"], "open")

    def test_the_hour_is_the_close_of_the_twelfth_bar(self):
        session = flat(0, 70)
        session[12] = bar(60, 100, 100.4, 99.9, 100.3)
        got = ml.outcome(fire(), session)
        self.assertAlmostEqual(got["bp_60"], 30.0)
        self.assertNotIn("bp_close", got)
        self.assertEqual(ml.outcome(fire(), session[:12])["status"], "open")
        self.assertNotIn("bp_60", ml.outcome(fire(), session[:12]))

    def test_results_keep_running_after_a_stop(self):
        session = flat(0, 390)
        session[2] = bar(10, 100, 100.1, 98.9, 99.0)
        session[-3] = bar(375, 100, 102.1, 99.9, 102.0)
        got = ml.outcome(fire(), session)
        self.assertEqual((got["barrier"], got["r"], got["bars_held"]),
                         ("SL", -1.0, 2))
        self.assertAlmostEqual(got["bp_close"], 200.0)

    def test_the_small_stop_has_no_target(self):
        session = flat(0, 390)
        session[-3] = bar(375, 100, 103.1, 99.9, 103.0)     # far past 1 ATR
        got = ml.outcome(fire(), session)
        self.assertEqual(got["barrier"], "TP")              # the old exits
        self.assertAlmostEqual(got["bp_run"], 300.0)        # held to the end
        self.assertAlmostEqual(got["worst_bp"], 10.0)

    def test_the_small_stop_is_half_an_atr(self):
        session = flat(0, 390)
        session[2] = bar(10, 100, 100.1, 99.4, 99.8)        # touches 99.5
        session[-3] = bar(375, 100, 102.1, 99.9, 102.0)
        got = ml.outcome(fire(), session)
        self.assertNotEqual(got["barrier"], "SL")           # 1 ATR held
        self.assertAlmostEqual(got["bp_run"], -50.0)
        self.assertAlmostEqual(got["worst_bp"], 60.0)       # to the end
        gap = flat(0, 390)
        gap[2] = bar(10, 99.2, 99.3, 99.1, 99.2)            # opens beyond
        self.assertAlmostEqual(ml.outcome(fire(), gap)["bp_run"], -80.0)
        put = ml.outcome(fire(direction="PUT"), session)
        self.assertAlmostEqual(put["bp_run"], -50.0)        # 100.5 touched
        self.assertAlmostEqual(put["worst_bp"], 210.0)

    def test_an_open_entry_has_no_small_stop_result_yet(self):
        got = ml.outcome(fire(), flat(0, 70))
        self.assertEqual(got["status"], "open")
        self.assertNotIn("bp_run", got)

    def test_no_entry(self):
        session = flat(0, 390)
        self.assertEqual(ml.outcome(fire(375), session),
                         {"status": "no_entry"})     # nothing left to trade
        missing = session[:1] + session[2:]
        self.assertEqual(ml.outcome(fire(), missing), {"status": "no_entry"})
        self.assertEqual(ml.outcome(fire(), session[:1]), {"status": "open"})
        self.assertEqual(ml.outcome(fire(), []), {"status": "open"})
        later = session[:1] + flat(0, 10, day=5)
        self.assertEqual(ml.outcome(fire(), later), {"status": "no_entry"})


def passes(path, start, end):
    """Run a pass after each of these bars, seen a minute late."""
    for cut in range(start, end + 1):
        ml.run_pass(path, "SPY", {5: BARS[:cut]},
                    BARS[cut - 1].ts + timedelta(minutes=6), "9.9.9")


class TestLedger(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        folder = tempfile.TemporaryDirectory()
        cls.addClassCleanup(folder.cleanup)
        cls.whole = os.path.join(folder.name, "whole.db")
        passes(cls.whole, len(BARS) - 77, len(BARS))    # one whole session

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = os.path.join(folder.name, "modules.db")

    def copy(self):
        """The whole session's ledger, free to be written to."""
        with contextlib.closing(sqlite3.connect(self.whole)) as old, \
                contextlib.closing(sqlite3.connect(self.path)) as new:
            old.backup(new)

    def rows(self, where="1"):
        conn = sqlite3.connect(self.path)
        conn.row_factory = sqlite3.Row
        with contextlib.closing(conn):
            return [dict(r) for r in conn.execute(
                f"SELECT * FROM fires WHERE {where} ORDER BY id")]

    def test_a_session_seen_bar_by_bar_matches_the_replay(self):
        self.copy()
        live = ml.read(self.path)
        session = [b for b in BARS if b.ts.date() == DAY]
        told = [{**f, **ml.outcome(f, session)} for f in ml.fires(BARS)]
        self.assertEqual({r["timeframe"] for r in live}, {5})
        told = [t for t in told if t["status"] == "closed"]
        self.assertGreater(len(live), 20)
        self.assertEqual(len(live), len(told))
        for row, same in zip(live, sorted(
                told, key=lambda t: t["signal_ts"])):
            for name in ("signal_ts", "entry", "barrier", "r", "bars_held",
                         "bp_60", "bp_close"):
                self.assertEqual(row[name], same[name], name)
        self.assertEqual({r["late"] for r in self.rows()}, {0})
        self.assertEqual({r["definition"] for r in live}, {ml.DEFINITION})
        self.assertEqual({r["software"] for r in live}, {"9.9.9"})
        self.assertEqual({r["status"] for r in self.rows()},
                         {"closed", "no_entry"})

    def test_a_second_pass_adds_and_changes_nothing(self):
        self.copy()
        before = self.rows()
        again = ml.run_pass(self.path, "SPY", {5: BARS},
                            BARS[-1].ts + timedelta(hours=3))
        self.assertEqual(again, {"new": 0, "closed": 0, "errors": {}})
        self.assertEqual(self.rows(), before)

    def test_entries_found_afterwards_are_late_and_left_out(self):
        cut = len(BARS) - 20
        ml.run_pass(self.path, "SPY", {5: BARS[:cut]},
                    BARS[cut - 1].ts + timedelta(minutes=6))
        rows = self.rows()
        newest = BARS[cut - 1].ts.isoformat()
        self.assertGreater(len(rows), 10)
        for row in rows:
            self.assertEqual(row["late"], int(row["signal_ts"] != newest))
        ml.run_pass(self.path, "SPY", {5: BARS},
                    BARS[-1].ts + timedelta(hours=1))
        self.assertTrue(all(r["late"] for r in self.rows()[len(rows):]))
        self.assertEqual([r["late"] for r in self.rows()[:len(rows)]],
                         [r["late"] for r in rows])
        self.assertFalse([r for r in ml.read(self.path) if r["late"]])

    def test_a_bar_seen_long_after_it_closed_is_late(self):
        found = {f["signal_ts"] for f in ml.fires(BARS)}
        cut = next(c for c in range(len(BARS), 0, -1)
                   if BARS[c - 1].ts.isoformat() in found)
        at = BARS[cut - 1].ts + timedelta(minutes=5)
        for minutes, late in ((5, 0), (6, 1)):
            path = f"{self.path}.{minutes}"
            ml.run_pass(path, "SPY", {5: BARS[:cut]},
                        at + timedelta(minutes=minutes))
            self.path, keep = path, self.path
            self.assertEqual(self.rows()[-1]["late"], late)
            self.path = keep

    def test_a_closed_entry_is_never_rewritten(self):
        self.copy()
        before = self.rows("status='closed'")
        self.assertTrue(before)
        moved = [Bar(b.ts, b.open * 2, b.high * 2, b.low * 2, b.close * 2,
                     b.volume) for b in BARS]
        ml.run_pass(self.path, "SPY", {5: moved},
                    BARS[-1].ts + timedelta(minutes=6))
        self.assertEqual(self.rows("status='closed'"), before)

    def test_each_symbol_keeps_its_own_entries(self):
        passes(self.path, len(BARS) - 12, len(BARS) - 10)
        ml.run_pass(self.path, "QQQ", {5: BARS[:len(BARS) - 10]},
                    BARS[-11].ts + timedelta(minutes=6))
        ml.run_pass(self.path, "QQQ", {5: BARS},
                    BARS[-1].ts + timedelta(hours=1))
        self.assertTrue(self.rows("symbol='SPY' AND status='open'"))
        self.assertFalse(self.rows("symbol='QQQ' AND status='open'"))

    def test_an_entry_whose_bars_are_gone_is_left_open(self):
        passes(self.path, len(BARS) - 12, len(BARS) - 10)
        opened = self.rows("status='open'")
        self.assertTrue(opened)
        later = [Bar(b.ts + timedelta(days=60), b.open, b.high, b.low,
                     b.close, b.volume) for b in BARS]
        with contextlib.closing(ml.connect(self.path)) as conn, conn:
            self.assertEqual(ml.resolve(conn, "SPY", 5, later), 0)
        self.assertEqual(self.rows("status='open'"), opened)

    def test_reading_cannot_write(self):
        passes(self.path, len(BARS) - 3, len(BARS))
        conn = sqlite3.connect(f"file:{self.path}?mode=ro", uri=True)
        with contextlib.closing(conn), \
                self.assertRaises(sqlite3.OperationalError):
            conn.execute("DELETE FROM fires")


class TestFigures(unittest.TestCase):
    def row(self, day, r, module="orb", **more):
        return {"module": module, "direction": "CALL", "regime": "range",
                "timeframe": 5, "regime_detail": '{"volume": 1.2}',
                "context": '{"agree": 1, "of": 2, "events": ["cpi"]}',
                "signal_ts": f"2027-01-{day:02}T10:00:00",
                "barrier": "TP" if r > 0 else "SL", "r": r,
                "bp_60": r * 10, "bp_close": None, "bp_run": None,
                **more}

    def test_one_session_counts_as_one_piece_of_news(self):
        values = [1.0, 1.0, 1.0, 1.0, -1.0, -1.0]
        apart = ml.clustered(values, [1, 2, 3, 4, 5, 6])
        together = ml.clustered(values, [1, 1, 1, 1, 2, 2])
        self.assertAlmostEqual(apart[0], 1 / 3)
        self.assertAlmostEqual(apart[1], (1 / 3) / (
            (6 / 5 * (4 * (2 / 3) ** 2 + 2 * (4 / 3) ** 2)) ** 0.5 / 6))
        self.assertLess(together[1], apart[1])
        self.assertEqual(ml.clustered([1.0, 2.0], [1, 1]), (1.5, None))
        self.assertEqual(ml.clustered([2.0], [1]), (2.0, None))
        self.assertEqual(ml.clustered([], []), (None, None))

    def test_wins_and_the_cautious_rate(self):
        rows = [self.row(d, 1.0) for d in range(1, 9)] \
            + [self.row(9, -1.0), self.row(10, -1.0),
               self.row(11, 0.2, barrier="TIME")]
        got = ml.figures(rows)
        self.assertEqual((got["entries"], got["sessions"], got["decided"],
                          got["wins"]), (11, 11, 10, 8))
        self.assertEqual(got["win_rate"], 0.8)
        self.assertEqual(got["cautious_win_rate"], 33 / 60)
        self.assertIsNone(got["bp_close"])
        self.assertAlmostEqual(got["bp_60"], 6.2 / 11 * 10)

    def test_only_what_survives_the_number_of_cells_is_marked(self):
        def group(t):
            return {"r_t": t, "bp_60_t": None, "bp_close_t": None,
                    "bp_run_t": None}
        groups = ml.mark({"a": group(4.0), "b": group(2.1), "c": group(0.3),
                          **{str(n): group(0.1) for n in range(30)}})
        self.assertEqual(groups["a"]["marked"], ["r"])
        self.assertEqual(groups["b"]["marked"], [])     # 2.1 alone would pass
        self.assertEqual(ml.mark({"b": group(2.1)})["b"]["marked"], ["r"])

    def test_the_regime_is_seen_from_the_entrys_side(self):
        for label, direction, side in (
                ("trend_up", "CALL", "with_trend"),
                ("trend_up", "PUT", "against_trend"),
                ("trend_down", "PUT", "with_trend"),
                ("trend_down", "CALL", "against_trend"),
                ("range", "CALL", "range"), ("unknown", "PUT", "unknown")):
            self.assertEqual(ml.side({"regime": label,
                                      "direction": direction}), side)

    def test_what_was_known_at_the_entry(self):
        row = self.row(1, 1.0)
        self.assertEqual(ml.known(row), {
            "trend": "range", "others": "differ", "day": "event",
            "volume": "busy"})
        for change, split, value in (
                ({"context": '{"agree": 2, "of": 2, "events": ["opex"]}'},
                 "others", "agree"),
                ({"context": '{"agree": 2, "of": 2, "events": ["opex"]}'},
                 "day", "ordinary"),
                ({"context": '{"agree": 0, "of": 0, "events": null}'},
                 "others", "unknown"),
                ({"context": '{"agree": 0, "of": 0, "events": null}'},
                 "day", "unknown"),
                ({"regime_detail": '{"volume": 0.7}'}, "volume", "quiet"),
                ({"regime_detail": '{"volume": null}'}, "volume", "unknown"),
                ({"context": None}, "day", "unknown")):
            self.assertEqual(ml.known({**row, **change})[split], value)

    def test_each_timeframe_has_its_own_tables(self):
        rows = [self.row(d, 1.0 if d % 3 else -1.0, bp_close=3.0)
                for d in range(1, 21)] \
            + [self.row(d, -1.0, "fvg", regime="trend_up", bp_close=-2.0)
               for d in range(1, 6)] \
            + [self.row(d, 1.0, timeframe=15, bp_close=9.0)
               for d in range(1, 4)] \
            + [self.row(d, 1.0, "rvol_orb") for d in range(1, 3)]
        tables = ml.summary(rows)
        self.assertEqual(list(tables), [5, 15])
        self.assertEqual(tables[5]["modules"]["orb"]["entries"], 20)
        self.assertEqual(tables[15]["modules"]["orb"]["entries"], 3)
        known = tables[5]["known"]
        self.assertEqual(known["trend", "with_trend"]["entries"], 5)
        self.assertEqual(known["day", "event"]["entries"], 25)  # the 13 only
        told = ml.text(rows, "Test")
        self.assertIn("Test: 30 entries in 20 sessions", told)
        for part in (ml.DEFINITION, regime.DEFINITION, context.DEFINITION,
                     "not a verdict", "5-minute bars", "15-minute bars",
                     "Under watch"):
            self.assertIn(part, told)
        self.assertNotIn("1-minute bars", told)
        lines = {}
        for line in told.splitlines():
            lines.setdefault(line[:16].strip(), line)
        self.assertIn("70.0%", lines["orb"])
        self.assertNotIn("vwap", lines)
        self.assertIn("0 entries in 0 sessions", ml.text([]))

    def test_the_cells_under_watch(self):
        rows = [self.row(d, 1.0, "fvg", regime="trend_up") for d in (1, 2)] \
            + [self.row(3, 1.0, "fvg", regime="trend_down"),
               self.row(4, 1.0, "fvg", timeframe=15, regime="trend_up"),
               self.row(5, 1.0, timeframe=15, bp_close=12.0),
               self.row(6, 1.0, bp_close=99.0)]
        (fvg,) = ml.watch(rows)
        self.assertEqual((fvg["entries"], fvg["sessions"], fvg["value"]),
                         (2, 2, 1.0))
        self.assertEqual([cell["entries"] for cell in ml.watch([])], [0])
        whole = {"name": "a whole module", "timeframe": 15, "module": "orb",
                 "side": None, "measure": "bp_close", "past": "", "needs": ""}
        with mock.patch.object(ml, "WATCH", (whole,)):
            (orb,) = ml.watch(rows)
        self.assertEqual((orb["entries"], orb["value"]), (1, 12.0))

    def test_what_failed_on_older_years_is_not_under_watch(self):
        self.assertEqual([cell["module"] for cell in ml.WATCH], ["fvg"])


class TestHistory(unittest.TestCase):
    def test_the_sealed_part_is_refused(self):
        with mock.patch.object(history_modules, "part") as asked, \
                contextlib.redirect_stdout(None), \
                contextlib.redirect_stderr(None):
            self.assertEqual(history_modules.main(["B"]), 2)
            self.assertEqual(history_modules.main([]), 2)
            asked.assert_not_called()
        self.assertNotIn("B", history_modules.OPEN_PARTS)

    def test_each_session_is_scanned_as_it_was_seen_live(self):
        bars = [Bar(b.ts.replace(tzinfo=hr.ET), b.open, b.high, b.low,
                    b.close, b.volume) for b in BARS]
        days = sorted({b.ts.date() for b in bars})[-2:]
        got = history_modules.entries(bars, days)
        want = []
        for day in days:
            until = [b for b in BARS if b.ts.date() <= day]
            session = [b for b in BARS if b.ts.date() == day]
            want += [(f["module"], f["signal_ts"], ml.outcome(f, session)["r"])
                     for f in ml.fires(until)
                     if ml.outcome(f, session)["status"] == "closed"]
        self.assertGreater(len(got), 40)
        self.assertEqual(
            [(g["module"], g["signal_ts"][:19], g["r"]) for g in got], want)
        self.assertEqual({g["regime"]["label"] for g in got}
                         - set(regime.LABELS), set())

    def test_wider_bars_are_built_as_the_live_space_builds_them(self):
        bars = [Bar(b.ts.replace(tzinfo=hr.ET), b.open, b.high, b.low,
                    b.close, b.volume) for b in BARS]
        day = bars[-1].ts.date()
        got = history_modules.entries(bars, [day], 15)
        wide = context.wider(BARS, 15)
        session = [b for b in wide if b.ts.date() == day]
        want = [(f["module"], f["signal_ts"], ml.outcome(f, session)["r"])
                for f in ml.fires(wide, None, 15, BARS)
                if ml.outcome(f, session)["status"] == "closed"]
        self.assertTrue(got)
        self.assertEqual(
            [(g["module"], g["signal_ts"][:19], g["r"]) for g in got], want)
        self.assertEqual({g["timeframe"] for g in got}, {15})

    def test_one_minute_bars_have_four_sessions_behind_them(self):
        ones = [Bar(b.ts.replace(tzinfo=hr.ET), b.open, b.high, b.low,
                    b.close, b.volume) for b in BARS]
        days = sorted({b.ts.date() for b in ones})
        seen = []
        with mock.patch.object(ml, "fires", side_effect=lambda bars, *a:
                               seen.append(bars) or []):
            history_modules.entries(ones, [days[2], days[-1]], 1, ones)
        self.assertEqual(len(seen), 1)          # too little behind the first
        self.assertEqual(sorted({b.ts.date() for b in seen[0]}), days[-5:])

    def test_the_command(self):
        with mock.patch.object(history_modules, "part",
                               return_value=[]) as asked, \
                contextlib.redirect_stdout(None):
            self.assertEqual(history_modules.main(["A", "15"]), 0)
            self.assertEqual(history_modules.main(["C"]), 0)
            self.assertEqual(history_modules.main(["A", "30"]), 2)
            self.assertEqual(history_modules.main(["A", "x"]), 2)
        self.assertEqual([call.args for call in asked.call_args_list],
                         [("A", 15), ("C", 1), ("C", 5), ("C", 15)])


if __name__ == "__main__":
    unittest.main()

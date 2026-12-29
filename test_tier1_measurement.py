"""Tier-1 measurement upgrade tests (picked 2026-12-29).

Recording starts 2026-12-30; earlier snapshots/rows keep v1 fields
exactly. Measurement only: headline premium R unchanged, scenarios
labelled parallels, parity degraded never suppresses.
"""
import json
import os
import sqlite3
import tempfile
import unittest
from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo

import iv_history as ih
import live_forward as lf
import premium_r as pr
from test_premium_r import chain_result

ET = ZoneInfo("America/New_York")
TIER1_TS = datetime(2026, 12, 30, 10, 0, tzinfo=ET)
PLAN = {"stop": 598.0, "tp1": 603.0, "atr": 2.0}


def tier1_chain():
    result = chain_result()
    result["options"][0]["expirationDate"] = int(
        datetime(2026, 12, 30, tzinfo=timezone.utc).timestamp())
    return result


class TestTier1Snapshot(unittest.TestCase):
    def snap(self, ts=TIER1_TS, result=None):
        return pr.snapshot_from_chain(
            result or tier1_chain(), "SPY", "CALL", 600.0,
            "2026-12-30", ts, trade_plan=PLAN)

    def test_greeks_and_required_move_recorded(self):
        snap = self.snap()
        self.assertEqual(snap["status"], "ok")
        self.assertEqual(snap["definition_version"],
                         pr.DEFINITION_VERSION)
        self.assertTrue(0 < snap["delta"] < 1)
        self.assertGreater(snap["gamma"], 0)
        self.assertLess(snap["theta_per_day"], 0)
        self.assertGreater(snap["vega_per_vol_point"], 0)
        self.assertAlmostEqual(snap["premium_pct_of_entry"],
                               1.20 / 600.0, places=6)
        # Breakeven 601.20; required move 1.20 = 0.6 ATR; TP1 3.0 away.
        self.assertAlmostEqual(snap["breakeven_price"], 601.20)
        self.assertAlmostEqual(snap["required_move"], 1.20)
        self.assertAlmostEqual(snap["required_move_atr"], 0.6)
        self.assertAlmostEqual(snap["tp1_distance_in_premium"], 2.5)
        self.assertAlmostEqual(snap["sl_distance_in_premium"],
                               2.0 / 1.20, places=4)
        self.assertTrue(snap["tp1_covers_breakeven"])
        self.assertGreater(snap["expected_move_to_expiry"], 0)

    def test_before_start_date_no_tier1_fields(self):
        snap = pr.snapshot_from_chain(
            chain_result(), "SPY", "CALL", 600.0, "2026-12-28",
            datetime(2026, 12, 28, 10, 0, tzinfo=ET),
            trade_plan=PLAN)
        self.assertEqual(snap["status"], "ok")
        self.assertNotIn("definition_version", snap)
        self.assertNotIn("delta", snap)

    def test_parity_ok_and_degraded_and_unknown(self):
        # Chain fixture: call 1.10/1.20, put 1.00/1.10 at K=600,
        # spot 600 -> theoretical ~0 inside bounds [-0.10, 0.20].
        self.assertEqual(self.snap()["parity_status"], "ok")
        bad = tier1_chain()
        bad["options"][0]["puts"][0].update(bid=5.0, ask=5.10)
        degraded = self.snap(result=bad)
        self.assertEqual(degraded["parity_status"], "degraded")
        self.assertEqual(degraded["status"], "ok")  # never suppresses
        missing = tier1_chain()
        missing["options"][0]["puts"] = []
        self.assertEqual(self.snap(result=missing)["parity_status"],
                         "unknown")

    def test_put_delta_negative_and_breakeven_below_strike(self):
        snap = pr.snapshot_from_chain(
            tier1_chain(), "SPY", "PUT", 600.0, "2026-12-30",
            TIER1_TS, trade_plan={"stop": 602.0, "tp1": 597.0,
                                  "atr": 2.0})
        self.assertLess(snap["delta"], 0)
        self.assertAlmostEqual(snap["breakeven_price"], 600 - 1.10)
        self.assertAlmostEqual(snap["required_move"], 1.10)


class TestTier1Scenarios(unittest.TestCase):
    def setUp(self):
        self.snap = pr.snapshot_from_chain(
            tier1_chain(), "SPY", "CALL", 600.0, "2026-12-30",
            TIER1_TS, trade_plan=PLAN)
        self.outcome = datetime(2026, 12, 30, 11, 0, tzinfo=ET)

    def test_freedom24_and_markup_adj_below_headline(self):
        headline = pr.premium_r(self.snap, "CALL", 600.0, 598.0,
                                1.5, self.outcome)
        scen = pr.premium_r_scenarios(self.snap, "CALL", 600.0,
                                      598.0, 1.5, self.outcome)
        self.assertLess(scen["premium_r_freedom24_adj"], headline)
        self.assertLess(scen["premium_r_markup_adj"], headline)
        # Freedom24 Smart: $0.65/contract = $0.0065/share each side.
        self.assertAlmostEqual(
            pr.FREEDOM24_COMMISSION_PER_SHARE, 0.0065)
        self.assertLess(scen["premium_r_iv_minus5"], headline)
        self.assertGreater(scen["premium_r_iv_plus5"], headline)
        for value in scen.values():
            self.assertGreaterEqual(value, -1.0)

    def test_pre_tier1_snapshot_scenarios_all_none(self):
        old = pr.snapshot_from_chain(
            chain_result(), "SPY", "CALL", 600.0, "2026-12-28",
            datetime(2026, 12, 28, 10, 0, tzinfo=ET))
        scen = pr.premium_r_scenarios(
            old, "CALL", 600.0, 598.0, 1.5,
            datetime(2026, 12, 28, 11, 0, tzinfo=ET))
        self.assertEqual(set(scen.values()), {None})


class TestTier1LiveWiring(unittest.TestCase):
    """resolve_open writes scenario columns; stats count parity."""

    def setUp(self):
        self.db = os.path.join(tempfile.mkdtemp(), "ledger.db")
        self.conn = lf.connect(self.db)

    def tearDown(self):
        self.conn.close()

    def _insert(self, snap, ts="2026-12-30T10:00:00-05:00"):
        cur = self.conn.execute(
            """INSERT INTO signals (mode,symbol,signal_ts,direction,
               score,entry,stop,tp1,tp2,tp3,atr,components,
               recorded_at,expiry_date,dte,premium_detail)
               VALUES ('forward','SPY',?,'CALL',9.0,600,598,603,606,
                       609,2.0,'{}','t','2026-12-30',0,?)""",
            (ts, json.dumps(snap)))
        self.conn.commit()
        return cur.lastrowid

    def test_resolve_writes_scenarios_and_stats(self):
        snap = pr.snapshot_from_chain(
            tier1_chain(), "SPY", "CALL", 600.0, "2026-12-30",
            TIER1_TS, trade_plan=PLAN)
        sid = self._insert(snap)
        from scanner import Bar
        bars = [Bar(ts=datetime(2026, 12, 30, 10, 5, tzinfo=ET),
                    open=600.0, high=603.5, low=599.5, close=603.0,
                    volume=1000)]
        closed = lf.resolve_open(self.conn, "SPY", bars)
        self.assertEqual(len(closed), 1)
        row = self.conn.execute(
            "SELECT * FROM signals WHERE id=?", (sid,)).fetchone()
        self.assertEqual(row["status"], "TP1")
        self.assertIsNotNone(row["premium_r"])
        self.assertIsNotNone(row["premium_r_freedom24_adj"])
        self.assertLess(row["premium_r_freedom24_adj"],
                        row["premium_r"])
        self.assertIsNotNone(row["premium_r_markup_adj"])
        self.assertLess(row["premium_r_markup_adj"], row["premium_r"])
        self.assertIsNotNone(row["premium_r_iv_minus5"])
        self.assertIsNotNone(row["premium_r_iv_plus5"])
        stats = lf.premium_stats(self.conn)
        self.assertEqual(stats["tier1_snapshot_ok"], 1)
        self.assertEqual(stats["parity_degraded"], 0)
        self.assertEqual(stats["main_broker"],
                         "Freedom24 Smart (USD)")
        self.assertEqual(stats["closed_with_freedom24_adj"], 1)
        self.assertIsNotNone(
            stats["expectancy_premium_r_freedom24_adj"])
        self.assertEqual(stats["closed_with_markup_adj"], 1)
        self.assertIsNotNone(
            stats["expectancy_premium_r_markup_adj"])


def _ts(d):
    return int(datetime(d.year, d.month, d.day,
                        tzinfo=timezone.utc).timestamp())


class TestNearestSkew(unittest.TestCase):
    def setUp(self):
        self.db = os.path.join(tempfile.mkdtemp(), "iv.db")

    def _client(self, session):
        nearest_ts = _ts(session + timedelta(days=2))
        month_ts = _ts(session + timedelta(days=30))

        def chain(calls, puts, ts):
            return {"expirationDate": ts,
                    "calls": [{"strike": k, "impliedVolatility": v}
                              for k, v in calls],
                    "puts": [{"strike": k, "impliedVolatility": v}
                             for k, v in puts]}

        class Client:
            def chain(self, symbol, expiry_ts=None):
                nearest = chain(
                    [(100, 0.30), (105, 0.28), (110, 0.29)],
                    [(90, 0.40), (95, 0.35), (100, 0.32)],
                    nearest_ts)
                month = chain(
                    [(100, 0.24), (105, 0.23), (110, 0.235)],
                    [(90, 0.30), (95, 0.27), (100, 0.25)],
                    month_ts)
                picked = month if expiry_ts == month_ts else nearest
                return {"quote": {"regularMarketPrice": 100.0},
                        "expirationDates": [nearest_ts, month_ts],
                        "options": [picked]}
        return Client()

    def test_nearest_skew_recorded_from_start_session(self):
        session = date(2026, 12, 30)
        row = ih.fetch_atm_iv(self._client(session), "SPY",
                              today=session)
        skew = row["skew"]
        self.assertAlmostEqual(skew["nearest_skew_5pct"], 0.35 - 0.28)
        self.assertAlmostEqual(skew["nearest_skew_10pct"],
                               0.40 - 0.29)
        # ~30 DTE series unchanged.
        self.assertAlmostEqual(skew["skew_5pct"], 0.04)
        result = ih.record_today(
            ["SPY"], self.db, polite_delay=0,
            client=self._client(session), session_date=session)
        self.assertAlmostEqual(
            result["recorded"]["SPY"]["nearest_skew_5pct"], 0.07)
        conn = ih.connect(self.db)
        stored = conn.execute(
            "SELECT * FROM iv_skew_history").fetchone()
        conn.close()
        self.assertAlmostEqual(stored["nearest_skew_5pct"], 0.07)
        detail = json.loads(stored["detail"])
        self.assertEqual(detail["nearest_skew"]["status"], "ok")
        self.assertEqual(detail["nearest_skew"]["definition"],
                         ih.NEAREST_SKEW_DEFINITION)

    def test_before_start_nearest_skew_not_recorded(self):
        session = date(2026, 12, 29)
        row = ih.fetch_atm_iv(self._client(session), "SPY",
                              today=session)
        self.assertIsNone(row["skew"]["nearest_skew_5pct"])
        self.assertEqual(
            row["skew"]["detail"]["nearest_skew"]["status"],
            "not_started")

    def test_migration_adds_columns_to_existing_db(self):
        conn = sqlite3.connect(self.db)
        conn.execute(
            "CREATE TABLE iv_skew_history (session_date TEXT, "
            "symbol TEXT, status TEXT, recorded_at TEXT, "
            "PRIMARY KEY (session_date, symbol))")
        conn.commit()
        conn.close()
        conn = ih.connect(self.db)
        cols = {r[1] for r in conn.execute(
            "PRAGMA table_info(iv_skew_history)")}
        conn.close()
        for col in ih.NEAREST_SKEW_COLUMNS:
            self.assertIn(col, cols)


if __name__ == "__main__":
    unittest.main()

import json
import os
import tempfile
import unittest
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

import live_forward as lf
import scanner as sc

ET = ZoneInfo("America/New_York")


class TestMarketCalendar(unittest.TestCase):
    def test_holiday_is_not_open(self):
        christmas = datetime(2026, 12, 25, 11, 0, tzinfo=ET)
        self.assertFalse(lf.market_open(christmas))
        new_year = datetime(2027, 1, 1, 11, 0, tzinfo=ET)
        self.assertFalse(lf.market_open(new_year))

    def test_early_close_christmas_eve(self):
        self.assertEqual(lf.session_close_minutes(date(2026, 12, 24)), 13 * 60)
        self.assertTrue(lf.market_open(
            datetime(2026, 12, 24, 12, 0, tzinfo=ET)))
        self.assertFalse(lf.market_open(
            datetime(2026, 12, 24, 14, 0, tzinfo=ET)))

    def test_new_years_eve_is_full_session(self):
        self.assertEqual(lf.session_close_minutes(date(2026, 12, 31)), 16 * 60)
        self.assertTrue(lf.market_open(
            datetime(2026, 12, 31, 15, 0, tzinfo=ET)))

    def test_weekly_expiry_pulled_back_over_holiday(self):
        # Thu 24 Dec signal: Friday weekly would expire 25 Dec (closed),
        # so it pulls back to Thu 24 Dec, 0 DTE.
        exp, dte = lf.expiry_for("AAPL", date(2026, 12, 24))
        self.assertEqual((exp, dte), ("2026-12-24", 0))
        exp, dte = lf.expiry_for("AAPL", date(2026, 12, 31))
        self.assertEqual((exp, dte), ("2026-12-31", 0))


class TestStateSnapshot(unittest.TestCase):
    def test_snapshot_upsert_and_export(self):
        with tempfile.TemporaryDirectory() as tmp:
            conn = lf.connect(os.path.join(tmp, "ledger.db"))
            bars = sc.demo_bars(days=3)
            # demo bars are naive; snapshot only needs ts/close shape
            state = []
            sc.scan(bars, sc.Config(min_score=9.0), state_out=state)
            payload = lf.write_state_snapshot(conn, "SPY", state, bars)
            self.assertEqual(payload["symbol"], "SPY")
            self.assertIn("call_score", payload)
            self.assertEqual(payload["last_bar_ts"],
                             bars[-1].ts.isoformat())
            # Second write upserts, never duplicates.
            lf.write_state_snapshot(conn, "SPY", state, bars)
            count = conn.execute(
                "SELECT COUNT(*) FROM state_snapshot").fetchone()[0]
            self.assertEqual(count, 1)
            path = os.path.join(tmp, "sniper_state.json")
            data = lf.export_state_json(conn, path)
            with open(path) as fh:
                on_disk = json.load(fh)
            self.assertEqual(on_disk["symbols"]["SPY"]["symbol"], "SPY")
            self.assertIn("forward_stats", data)
            self.assertIn("shadow_stats", data)
            conn.close()

    def test_gated_last_bar_keeps_evaluated_state_labelled(self):
        with tempfile.TemporaryDirectory() as tmp:
            conn = lf.connect(os.path.join(tmp, "ledger.db"))
            bars = sc.demo_bars(days=3)
            state = []
            sc.scan(bars, sc.Config(min_score=9.0), state_out=state)
            evaluated = [e for e in state if e["evaluated"]][-1]
            gated_ts = evaluated["ts"]  # same bar, gated after scoring
            state.append({"ts": gated_ts, "price": 1.0,
                          "evaluated": False, "gate": "chop"})
            payload = lf.write_state_snapshot(conn, "QQQ", state, bars)
            self.assertEqual(payload["gate"], "chop")
            self.assertEqual(payload["gate_ts"], gated_ts)
            self.assertEqual(payload["evaluated_ts"], evaluated["ts"])
            self.assertIn("best_score", payload)  # last evaluated, kept
            conn.close()


class _FakeOptionsClient:
    def chain(self, symbol, expiry_ts=None):
        from datetime import timezone as _tz
        ts = int(datetime(2026, 12, 28, tzinfo=_tz.utc).timestamp())
        return {"quote": {"regularMarketPrice": 600.0},
                "expirationDates": [ts],
                "options": [{"expirationDate": ts,
                             "calls": [{"strike": 600.0, "bid": 1.10,
                                        "ask": 1.20,
                                        "impliedVolatility": 0.20,
                                        "openInterest": 500,
                                        "volume": 50,
                                        "lastPrice": 1.15}],
                             "puts": []}]}


class TestDataQualityAndPremium(unittest.TestCase):
    def _insert_signal(self, conn, signal_ts="2026-12-28T10:00:00-05:00"):
        cur = conn.execute(
            "INSERT INTO signals (mode,symbol,signal_ts,direction,score,"
            "entry,stop,tp1,tp2,tp3,recorded_at,expiry_date,dte) VALUES "
            "('forward','SPY',?,'CALL',9.5,600,599,601.5,602,603,"
            "'2026-12-28T15:05:00+00:00','2026-12-28',0)", (signal_ts,))
        conn.commit()
        return cur.lastrowid

    def test_quality_record_persists_and_rolls_up(self):
        with tempfile.TemporaryDirectory() as tmp:
            conn = lf.connect(os.path.join(tmp, "ledger.db"))
            lf.record_data_quality(conn, {
                "symbol": "SPY", "session_date": "2026-12-28",
                "status": "degraded", "expected_bars": 10,
                "received_bars": 7, "missing_bars": 3, "lag_bars": 3,
                "last_bar_ts": "2026-12-28T09:55:00-05:00",
                "issues": ["tail 3 completed bar(s) behind"]})
            summary = lf.latest_data_quality(conn)
            self.assertEqual(summary["status"], "degraded")
            self.assertEqual(summary["degraded_symbols"], ["SPY"])
            conn.close()

    def test_snapshot_attaches_and_resolve_computes_premium_r(self):
        with tempfile.TemporaryDirectory() as tmp:
            conn = lf.connect(os.path.join(tmp, "ledger.db"))
            sig_id = self._insert_signal(conn)
            new = [{"id": sig_id, "mode": "forward", "symbol": "SPY",
                    "direction": "CALL", "entry": 600.0,
                    "signal_ts": "2026-12-28T10:00:00-05:00",
                    "expiry_date": "2026-12-28"}]
            lf.attach_premium_snapshots(
                conn, new, client=_FakeOptionsClient(),
                now_et=datetime(2026, 12, 28, 10, 7, tzinfo=ET),
                rate_fetcher=lambda session: {
                    "status": "ok", "rate": 0.0435, "tenor": "1Mo",
                    "vintage_date": "2026-12-24",
                    "source": "treasury_par_yield",
                    "retrieved_at_utc": "2026-12-28T15:07:00+00:00",
                    "payload_sha256": "a" * 64})
            self.assertEqual(new[0]["premium"]["status"], "ok")
            self.assertEqual(new[0]["premium"]["risk_free_rate"],
                             0.0435)
            manifest = conn.execute(
                "SELECT source_id, status, vintage, payload_sha256 "
                "FROM provenance_manifest ORDER BY id").fetchall()
            self.assertEqual(
                [(r[0], r[1], r[2]) for r in manifest],
                [("treasury_par_yield", "ok", "2026-12-24"),
                 ("yahoo_options_delayed", "ok", "2026-12-28")])
            self.assertEqual(manifest[0][3], "a" * 64)
            bars = [sc.Bar(
                ts=datetime(2026, 12, 28, 10, 5, tzinfo=ET),
                open=600.2, high=601.6, low=600.0, close=601.5,
                volume=1000)]
            closed = lf.resolve_open(conn, "SPY", bars)
            self.assertEqual(closed[0]["status"], "TP1")
            self.assertIsNotNone(closed[0]["premium_r"])
            self.assertGreater(closed[0]["premium_r"], 0)
            stats = lf.premium_stats(conn)
            self.assertEqual(stats["snapshot_ok"], 1)
            self.assertEqual(stats["closed_with_premium_r"], 1)
            conn.close()

    def test_late_discovery_snapshot_is_unknown(self):
        with tempfile.TemporaryDirectory() as tmp:
            conn = lf.connect(os.path.join(tmp, "ledger.db"))
            sig_id = self._insert_signal(conn)
            new = [{"id": sig_id, "mode": "forward", "symbol": "SPY",
                    "direction": "CALL", "entry": 600.0,
                    "signal_ts": "2026-12-28T10:00:00-05:00",
                    "expiry_date": "2026-12-28"}]
            lf.attach_premium_snapshots(
                conn, new, client=_FakeOptionsClient(),
                now_et=datetime(2026, 12, 28, 15, 0, tzinfo=ET))
            self.assertEqual(new[0]["premium"]["status"], "unknown")
            self.assertIn("not recoverable", new[0]["premium"]["reason"])
            self.assertEqual(lf.premium_stats(conn)["unknown"], 1)
            conn.close()

    def test_pre_start_signal_never_gets_snapshot(self):
        with tempfile.TemporaryDirectory() as tmp:
            conn = lf.connect(os.path.join(tmp, "ledger.db"))
            sig_id = self._insert_signal(
                conn, signal_ts="2026-12-24T10:00:00-05:00")
            new = [{"id": sig_id, "mode": "forward", "symbol": "SPY",
                    "direction": "CALL", "entry": 600.0,
                    "signal_ts": "2026-12-24T10:00:00-05:00",
                    "expiry_date": "2026-12-24"}]
            lf.attach_premium_snapshots(
                conn, new, client=_FakeOptionsClient(),
                now_et=datetime(2026, 12, 24, 10, 7, tzinfo=ET))
            self.assertNotIn("premium", new[0])
            conn.close()


if __name__ == "__main__":
    unittest.main()

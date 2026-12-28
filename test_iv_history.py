import os
import tempfile
import unittest
from datetime import date, timedelta

import iv_history as ih


class TestIvHistory(unittest.TestCase):
    def setUp(self):
        self.db = os.path.join(tempfile.mkdtemp(), "iv.db")

    def seed(self, symbol, ivs, start=date(2026, 11, 2)):
        conn = ih.connect(self.db)
        for i, iv in enumerate(ivs):
            conn.execute(
                "INSERT INTO iv_history (session_date,symbol,atm_iv,recorded_at)"
                " VALUES (?,?,?,?)",
                ((start + timedelta(days=i)).isoformat(), symbol, iv, "t"))
        conn.commit()
        conn.close()
        return start + timedelta(days=len(ivs))

    def test_rank_unknown_until_20_history_sessions(self):
        nxt = self.seed("SPY", [0.20] * 20)  # current + 19 history
        rank, n = ih.iv_rank_asof("SPY", nxt, self.db)
        self.assertIsNone(rank)
        self.assertEqual(n, 20)

    def test_rank_uses_prior_sessions_only(self):
        # 20 history sessions 0.10..0.29, then current 0.20 -> rank ~52.6
        ivs = [0.10 + 0.01 * i for i in range(20)] + [0.20]
        nxt = self.seed("SPY", ivs)
        rank, n = ih.iv_rank_asof("SPY", nxt, self.db)
        self.assertEqual(n, 21)
        self.assertAlmostEqual(rank, 52.6, places=1)
        # A same-day row must not change the rank for that date.
        self.seed("SPY", [0.99], start=nxt)
        rank2, _ = ih.iv_rank_asof("SPY", nxt, self.db)
        self.assertEqual(rank2, rank)

    def test_missing_db_is_unknown_not_crash(self):
        rank, n = ih.iv_rank_asof("MU", date(2026, 12, 17),
                                  os.path.join(tempfile.mkdtemp(), "no.db"))
        self.assertIsNone(rank)
        self.assertEqual(n, 0)

    def test_pick_expiry_closest_to_30dte(self):
        today = date(2026, 12, 17)
        ts = [int(datetime_ts(today + timedelta(days=d))) for d in (2, 22, 29, 44, 90)]
        exp, dte, _ = ih.pick_expiry(ts, today)
        self.assertEqual(dte, 29)
        self.assertIsNone(ih.pick_expiry(ts[:1], today))

    def test_atm_iv_averages_call_and_put_and_rejects_junk(self):
        chain = {"calls": [{"strike": 99, "impliedVolatility": 0.20},
                           {"strike": 100, "impliedVolatility": 0.24},
                           {"strike": 101, "impliedVolatility": 5.0}],
                 "puts": [{"strike": 100, "impliedVolatility": 0.26}]}
        atm, call, put = ih.atm_iv_from_chain(chain, 100.0)
        self.assertAlmostEqual(atm, 0.25)
        self.assertIsNone(ih.atm_iv_from_chain({"calls": [], "puts": []}, 100.0))


    def test_holiday_and_weekend_are_not_session_days(self):
        self.assertFalse(ih.is_session_day(date(2026, 12, 25)))  # Christmas
        self.assertFalse(ih.is_session_day(date(2027, 1, 1)))    # New Year
        self.assertFalse(ih.is_session_day(date(2026, 12, 26)))  # Saturday
        self.assertTrue(ih.is_session_day(date(2026, 12, 24)))   # early close
        self.assertTrue(ih.is_session_day(date(2026, 12, 31)))   # full session

    def test_record_today_skips_holiday_without_client(self):
        result = ih.record_today(["SPY"], self.db,
                                 session_date=date(2026, 12, 25))
        self.assertIn("skipped", result)
        self.assertEqual(result["recorded"], {})
        self.assertEqual(result["errors"], {})


def datetime_ts(d):
    from datetime import datetime, timezone
    return datetime(d.year, d.month, d.day, tzinfo=timezone.utc).timestamp()


if __name__ == "__main__":
    unittest.main()


def _chain(calls, puts, expiry_ts):
    return {"expirationDate": expiry_ts,
            "calls": [{"strike": k, "impliedVolatility": v}
                      for k, v in calls],
            "puts": [{"strike": k, "impliedVolatility": v}
                     for k, v in puts]}


class FakeOptionsClient:
    """Nearest expiry 5 DTE, ~30 DTE expiry 30 DTE, spot 100."""
    def __init__(self, session=date(2026, 12, 28), fail_symbols=()):
        self.nearest_ts = int(datetime_ts(session + timedelta(days=5)))
        self.month_ts = int(datetime_ts(session + timedelta(days=30)))
        self.fail_symbols = fail_symbols

    def chain(self, symbol, expiry_ts=None):
        if symbol in self.fail_symbols:
            raise RuntimeError("yahoo down")
        nearest = _chain([(100, 0.28)], [(100, 0.30)],
                         self.nearest_ts)
        month = _chain([(100, 0.24), (105, 0.23), (110, 0.235)],
                       [(90, 0.30), (95, 0.27), (100, 0.25)],
                       self.month_ts)
        if expiry_ts == self.month_ts:
            return {"quote": {"regularMarketPrice": 100.0},
                    "expirationDates": [self.nearest_ts,
                                        self.month_ts],
                    "options": [month]}
        return {"quote": {"regularMarketPrice": 100.0},
                "expirationDates": [self.nearest_ts, self.month_ts],
                "options": [nearest]}


class TestSkewRecording(unittest.TestCase):
    def setUp(self):
        self.db = os.path.join(tempfile.mkdtemp(), "iv.db")

    def test_skew_points_and_term_slope(self):
        row = ih.fetch_atm_iv(FakeOptionsClient(), "SPY",
                              today=date(2026, 12, 28))
        skew = row["skew"]
        self.assertEqual(skew["status"], "ok")
        self.assertAlmostEqual(skew["put_iv_95"], 0.27)
        self.assertAlmostEqual(skew["call_iv_105"], 0.23)
        self.assertAlmostEqual(skew["skew_5pct"], 0.04)
        self.assertAlmostEqual(skew["skew_10pct"], 0.065)
        self.assertAlmostEqual(skew["nearest_atm_iv"], 0.29)
        self.assertAlmostEqual(skew["term_slope"],
                               row["atm_iv"] - 0.29)
        self.assertEqual(skew["detail"]["put_iv_95"]["strike"], 95)

    def test_sparse_strikes_are_unknown_not_fabricated(self):
        chain = _chain([(130, 0.20)], [(70, 0.40)], 0)
        points, detail = ih.skew_from_chain(chain, 100.0)
        self.assertIsNone(points["skew_5pct"])
        self.assertIn("unknown_reason", detail["put_iv_95"])

    def test_record_today_writes_skew_and_unknown_rows(self):
        client = FakeOptionsClient(fail_symbols={"MU"})
        result = ih.record_today(
            ["SPY", "MU"], self.db, polite_delay=0, client=client,
            session_date=date(2026, 12, 28))
        self.assertEqual(result["skew_status"],
                         {"SPY": "ok", "MU": "unknown"})
        self.assertAlmostEqual(result["recorded"]["SPY"]["skew_5pct"],
                               0.04)
        conn = ih.connect(self.db)
        rows = {r["symbol"]: dict(r) for r in conn.execute(
            "SELECT * FROM iv_skew_history")}
        conn.close()
        self.assertEqual(rows["SPY"]["status"], "ok")
        self.assertAlmostEqual(rows["SPY"]["skew_10pct"], 0.065)
        self.assertEqual(rows["MU"]["status"], "unknown")
        self.assertIsNone(rows["MU"]["skew_5pct"])
        self.assertIn("yahoo down", rows["MU"]["detail"])


class TestTermPointSkips0DTE(unittest.TestCase):
    def test_nearest_expiry_is_next_session_not_0dte(self):
        session = date(2026, 12, 28)
        ts0 = int(datetime_ts(session))
        ts1 = int(datetime_ts(session + timedelta(days=1)))
        ts30 = int(datetime_ts(session + timedelta(days=30)))

        class Client:
            def chain(self, symbol, expiry_ts=None):
                chains = {
                    None: _chain([(100, 0.99)], [(100, 0.99)], ts0),
                    ts1: _chain([(100, 0.28)], [(100, 0.30)], ts1),
                    ts30: _chain([(100, 0.24), (105, 0.23),
                                  (110, 0.235)],
                                 [(90, 0.30), (95, 0.27),
                                  (100, 0.25)], ts30),
                }
                return {"quote": {"regularMarketPrice": 100.0},
                        "expirationDates": [ts0, ts1, ts30],
                        "options": [chains[expiry_ts]]}

        row = ih.fetch_atm_iv(Client(), "SPY", today=session)
        self.assertEqual(row["skew"]["nearest_dte"], 1)
        self.assertAlmostEqual(row["skew"]["nearest_atm_iv"], 0.29)
        self.assertEqual(row["skew"]["status"], "ok")

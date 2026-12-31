import contextlib
import io
import json
import os
import tempfile
import unittest
from datetime import date, datetime, timedelta
from unittest import mock

import history_replay as hr
import live_paper as lp
from scanner import Bar, Signal

DAY = date(2024, 6, 3)
OPEN = datetime(2024, 6, 3, 10, 0, tzinfo=hr.ET)


def at(minutes):
    return OPEN + timedelta(minutes=minutes)


def signal(ts=OPEN, direction="CALL"):
    sign = 1 if direction == "CALL" else -1
    return Signal(0, ts, direction, 9.0, {}, entry=500.2,
                  stop=500.2 - sign, tp1=500.2 + sign, tp2=0, tp3=0, atr=1)


def quiet(start, count, price=500.2):
    """Minutes at one price; `edit` single ones afterwards."""
    return {start + n * hr.MINUTE: Bar(start + n * hr.MINUTE, price, price,
                                       price, price, 1) for n in range(count)}


class TestExit(unittest.TestCase):
    def leave(self, edit, direction="CALL"):
        minutes = quiet(at(5), 400)
        for n, (high, low, close) in edit.items():
            minutes[at(n)] = Bar(at(n), close, high, low, close, 1)
        sig = signal(direction=direction)
        end = hr.close_of(DAY) - timedelta(minutes=lp.EXIT_BEFORE_CLOSE)
        return hr.leave(sig, minutes, at(5), end)

    def test_a_close_beyond_a_level_is_seen_at_the_next_check(self):
        self.assertEqual(self.leave({6: (501.3, 500.2, 501.3)}),
                         (at(7), "TP1"))
        self.assertEqual(self.leave({6: (500.2, 499.0, 499.1)}),
                         (at(7), "SL"))
        self.assertEqual(self.leave({6: (500.2, 499.0, 499.1)}, "PUT"),
                         (at(7), "TP1"))

    def test_a_touch_that_returns_is_seen_when_its_bar_completes(self):
        self.assertEqual(self.leave({6: (501.3, 500.2, 500.2)}),
                         (at(10), "TP1"))

    def test_the_stop_goes_first_when_one_bar_touched_both(self):
        self.assertEqual(self.leave({6: (501.3, 500.2, 500.2),
                                     8: (500.2, 499.0, 500.2)}),
                         (at(10), "SL"))

    def test_without_a_touch_it_ends_ten_minutes_before_the_close(self):
        self.assertEqual(self.leave({}), (datetime(
            2024, 6, 3, 15, 50, tzinfo=hr.ET), "TIME"))

    def test_early_closes_end_early(self):
        self.assertEqual(hr.close_of(date(2024, 7, 3)).hour, 13)
        self.assertFalse(hr.regular(datetime(2024, 7, 3, 13, 0,
                                             tzinfo=hr.ET)))


class TestPlan(unittest.TestCase):
    def test_a_signal_during_a_trade_is_skipped_and_the_slot_reopens(self):
        minutes = quiet(at(5), 400)
        minutes[at(12)] = Bar(at(12), 501.3, 501.3, 501.3, 501.3, 1)
        trades = hr.plan("SPY", [signal(), signal(at(5)), signal(at(15))],
                         minutes)
        self.assertEqual([(t["opened"], t["closed"], t["why"])
                          for t in trades][0], (at(5), at(13), "TP1"))
        self.assertEqual([t["opened"] for t in trades], [at(5), at(20)])

    def test_contract_name(self):
        trade = hr.plan("QQQ", [signal(direction="PUT")], quiet(at(5), 9))[0]
        self.assertEqual(hr.contract(trade, date(2024, 6, 4)),
                         "QQQ240604P00500000")


class TestPrice(unittest.TestCase):
    trade = {"symbol": "SPY", "opened": at(5), "closed": at(9)}

    def test_middle_of_the_minute_with_spread_and_commission(self):
        self.assertEqual(hr.settle(self.trade, {
            at(5): (2.00, 2.10), at(9): (2.50, 2.50)}),
            lp.result(2.06, 2.49)[0])

    def test_an_earlier_trade_is_used_but_never_a_later_one(self):
        self.assertEqual(hr.price({at(1): (1, 2), at(6): (9, 9)}, at(5)), 2)
        self.assertIsNone(hr.price({at(6): (9, 9)}, at(5)))
        self.assertIsNone(hr.price({at(-1): (1, 2)}, at(5)))

    def test_no_entry_is_no_trade_and_no_exit_is_a_full_loss(self):
        self.assertIsNone(hr.settle(self.trade, {at(9): (1, 1)}))
        self.assertEqual(hr.settle(self.trade, {at(3): (2, 2)}),
                         lp.result(2.01, 0)[0])


class TestVerdict(unittest.TestCase):
    days = [DAY + timedelta(n) for n in range(100)]

    def result(self, usd, same=0.9):
        return hr.judge(self.days, [
            {"day": day, "usd": usd(n)} for n, day in enumerate(self.days)],
            same)["result"]

    def test_each_row_of_the_table(self):
        wide = [150, -100]
        self.assertEqual(self.result(lambda n: 20 + n % 3), "SUPPORTED")
        self.assertEqual(self.result(lambda n: -1 - n % 3), "AGAINST")
        self.assertEqual(self.result(lambda n: wide[n % 2] - 20), "UNCLEAR")
        self.assertEqual(self.result(lambda n: 20 + n % 3, same=0.79),
                         "INVALID")
        self.assertEqual(self.result(
            lambda n: 20 + n % 3 if n > 5 else None), "INVALID")

    def test_two_lucky_sessions_do_not_carry_it(self):
        self.assertEqual(self.result(
            lambda n: 5000 + n if n < 2 else 1.5), "UNCLEAR")

    def test_a_gain_under_the_strict_cost_is_not_support(self):
        self.assertEqual(self.result(lambda n: 1.5 + n % 2 / 10), "UNCLEAR")


class TestSeal(unittest.TestCase):
    def run_main(self, *argv):
        with contextlib.redirect_stderr(io.StringIO()) as err, \
                contextlib.redirect_stdout(io.StringIO()):
            return hr.main(list(argv)), err.getvalue()

    def test_b_stays_sealed_and_no_part_is_judged_twice(self):
        with tempfile.TemporaryDirectory() as home, \
                mock.patch.object(hr, "HOME", home), \
                mock.patch.object(hr, "part",
                                  side_effect=AssertionError("opened")):
            self.assertIn("sealed", self.run_main("B")[1])
            for result in ("UNCLEAR", "AGAINST"):
                with open(os.path.join(home, "verdict-A.json"), "w") as f:
                    json.dump({"result": result}, f)
                self.assertEqual(self.run_main("B")[0], 1)
            self.assertIn("once", self.run_main("A")[1])


class TestDownload(unittest.TestCase):
    def test_no_request_reaches_beyond_part_c(self):
        with tempfile.TemporaryDirectory() as home, \
                mock.patch.object(hr, "HOME", home), \
                mock.patch.object(hr, "ask", return_value={}) as ask:
            hr.month("SPY", "5Min", date(2026, 12, 1))
            hr.month("SPY", "5Min", date(2024, 2, 1))
        self.assertEqual([call.kwargs["end"] for call in ask.mock_calls],
                         ["2026-12-30", "2024-02-29"])

    def test_every_page_is_read(self):
        pages = [{"bars": {"SPY": [1]}, "next_page_token": "x"},
                 {"bars": {"SPY": [2]}, "next_page_token": None}]
        asked = []

        def answer(request, timeout):
            asked.append(request.full_url)
            return io.BytesIO(json.dumps(pages[len(asked) - 1]).encode())

        with mock.patch("urllib.request.urlopen", answer), \
                mock.patch("time.sleep"):
            self.assertEqual(hr.ask("/v2/x", symbols="SPY"),
                             {"SPY": [1, 2]})
        self.assertNotIn("page_token", asked[0])
        self.assertIn("page_token=x", asked[1])


if __name__ == "__main__":
    unittest.main()

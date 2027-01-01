"""The frozen rule on synthetic Form 4 filings and development dates."""
import unittest
from datetime import date

import insider_rule as rule
from insider_prices import Bar


D = date(2023, 7, 3)


def filing(day=D, symbol="TEST", issuer="10", owner="12",
           accession="a", usd=100_000):
    person = dict(cik=owner, name="Owner", title="CFO", officer=True)
    trade = dict(code="P", acquired=True, shares=10_000, price=usd / 10_000,
                 day=day, security="Common stock", direct=False)
    return dict(form="4", filed=day, symbol=symbol, issuer_cik=issuer,
                accession=accession, owners=[person], trades=[trade],
                plan=True, issuer="Example",
                accepted=f"{day}T17:00:00-04:00")


def bar(day, price=10, **kwargs):
    return Bar(day, price, price, price, price, 1_000_000, 1)._replace(
        **kwargs)


def window(day=D):
    out = []
    for _ in range(20):
        out.append(bar(day))
        day = rule.session_on(day - rule.DAY)
    return out[::-1]


class Rule(unittest.TestCase):
    def test_first_qualifying_owner_once(self):
        data = filing()
        data["owners"] = [dict(cik="2", ten_percent=True),
                          dict(cik="3", director=True), *data["owners"]]
        row, = rule.purchases(data)
        self.assertEqual(row["owner_cik"], "0000000003")
        self.assertEqual(row["role"], "Director")
        self.assertTrue(row["indirect"])
        self.assertTrue(row["plan"])
        self.assertEqual(rule.purchases(dict(data, form="4/A")), [])
        self.assertEqual(rule.purchases(dict(data, owners=data["owners"][:1])),
                         [])

    def test_only_positive_purchases(self):
        p = filing()
        for change in (dict(acquired=False), dict(code="M"), dict(code="S"),
                       dict(price=None), dict(price=0), dict(shares=-1),
                       dict(shares=float("nan")), dict(price=float("inf"))):
            bad = dict(p["trades"][0], **change)
            self.assertEqual(rule.purchases(dict(p, trades=[bad])), [])

    def test_total_by_owner_and_highest_owner(self):
        a = rule.purchases(filing(usd=51_000))
        b = rule.purchases(filing(usd=49_000, accession="b"))
        c = rule.purchases(filing(usd=102_000, accession="c", owner="45"))
        self.assertEqual(rule.signals(a + a), [])
        self.assertEqual(rule.signals(a + b)[0]["usd"], 100_000)
        top, = rule.signals(a + b + c + a)
        self.assertEqual(top["usd"], 102_000)
        self.assertEqual(top["owner_cik"], "0000000045")
        self.assertEqual(rule.signals(
            a + rule.purchases(filing(usd=60_000, owner="9", accession="d"))
        ), [])

    def test_holidays_and_sessions(self):
        self.assertEqual(rule.entry_day(D), date(2023, 7, 5))
        self.assertEqual(rule.at_close(D).hour, 13)
        self.assertEqual(rule.at_close(date(2023, 11, 24)).hour, 13)
        self.assertEqual(rule.entry_day(date(2023, 4, 6)), date(2023, 4, 10))
        self.assertEqual(rule.entry_day(date(2023, 6, 17)), date(2023, 6, 20))
        self.assertEqual(rule.session_on(date(2023, 6, 18)), date(2023, 6, 16))
        self.assertEqual(rule.exit_day(date(2023, 7, 5)), date(2023, 9, 27))
        self.assertEqual(rule.exit_day(D, lambda d: True), D + 59 * rule.DAY)

    def test_equal_value_owner_is_independent_of_listing_order(self):
        a = rule.purchases(filing(usd=100000.01, owner="1311018"))
        b = rule.purchases(filing(usd=100000.01, owner="1298389",
                                  symbol="TEST-B", accession="b"))
        self.assertEqual(rule.signals(a + b), rule.signals(b + a))
        self.assertEqual(rule.signals(a + b)[0]["owner_cik"], "0001298389")

    def test_eligibility_uses_raw_and_no_future_bars(self):
        target = [bar(b.day, 5, factor=.5) for b in window()]
        bars = target + [bar(rule.entry_day(D), .01)]
        self.assertTrue(rule.eligible(bars, D)[0])
        self.assertTrue(rule.eligible(bars, D + rule.DAY)[0])
        self.assertIsNone(rule.eligible(bars[1:], D)[0])
        bad = target[:-1] + [bar(D, 15, factor=.5)]
        self.assertFalse(rule.eligible(bad, D)[0])
        thin = [b._replace(volume=999999) for b in target]
        self.assertFalse(rule.eligible(thin, D)[0])
        low = [bar(b.day, 4.99, volume=2_000_000) for b in target]
        self.assertFalse(rule.eligible(low, D)[0])

    def test_cost_and_split(self):
        self.assertEqual(rule.cost_bp(5), 10)
        self.assertEqual(rule.cost_bp(None), 10)
        self.assertEqual(rule.cost_bp(4.99), 20)
        self.assertEqual(rule.trade_return(bar(D, 6, factor=.5), bar(D, 3)),
                         (0, -10))
        self.assertEqual(rule.trade_return(bar(D, 4), bar(D, 5)),
                         (2500, 2480))

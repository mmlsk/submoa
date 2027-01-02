from dataclasses import replace
import datetime as dt
import unittest
from . import option_lab as lab
from .fence import Denied


class Options(unittest.TestCase):
    def test_six_synthetic_packages(self):
        for code in lab.SPEC:
            o=lab.fixture(code)
            p=lab.package(**o)
            when=dt.datetime.fromisoformat(p['exit_cut'])
            q={k:replace(v,at=when,received=when) for k,v in o['quotes'].items()}
            r=lab.close_package(p,q,when,when-lab.ONE)
            self.assertEqual(r['state'],'simulation')
            n=p['contracts']*len(p['legs'])
            self.assertAlmostEqual(r['fees'],1.4*n)
            # Crossing .02 spread plus an extra .01 per side on unchanged quotes.
            self.assertAlmostEqual(r['net'],-5.4*n)
            self.assertLessEqual(p['loss'],250)
            self.assertLessEqual(p['cash_reserved'],25000)
            self.assertLess(p['hold_minutes'],p['minutes_to_last_trade'])
            self.assertTrue(all('close' in x['side'] for x in r['close_log']))
            if code=='O30':
                self.assertAlmostEqual(p['debit'],-32)
                self.assertAlmostEqual(p['loss']/p['contracts'],73.6)
                self.assertEqual(len(p['legs']),4)
            if code=='O00':
                self.assertEqual(p['dte'],0)
                self.assertEqual(when.hour*60+when.minute,855)

    def test_bad_quotes(self):
        o=lab.fixture('O03')
        k=next(iter(o['quotes']))
        for patch in [dict(firm=False),dict(kind='last_trade'),dict(na=0),dict(nb=-1),
                      dict(bid=2.),dict(bid=0.),dict(ask=1.7),dict(at=o['now']-3*lab.ONE),
                      dict(at=o['now']+lab.ONE),dict(received=o['now']+lab.ONE),
                      dict(bid=float('nan')),dict(at=o['now']-2*lab.ONE)]:
            with self.assertRaises(lab.Rejected):
                lab.package(**{**o,'quotes':{**o['quotes'],k:replace(o['quotes'][k],**patch)}})

    def test_no_invented_listing_or_substitute(self):
        o=lab.fixture('O14')
        c=o['chain'][0]
        for patch in [dict(expiry='2023-03-31'),dict(listed_at=o['now']+lab.ONE),
                      dict(deliverable='adjusted'),dict(oi=50),dict(right='P'),
                      dict(oi_available=o['now']+lab.ONE),dict(multiplier=10)]:
            with self.assertRaises(lab.Rejected):
                lab.package(**{**o,'chain':[replace(c,**patch)]})
        with self.assertRaises(Denied):
            lab.package(**{**o,'chain':[replace(c,expiry='2025-06-02')]})
        later=replace(c,id='different',strike=c.strike+1)
        o['chain'].append(later)
        o['quotes']={'different':replace(o['quotes'][c.id],id='different')}
        with self.assertRaises(lab.Rejected):
            lab.package(**o)

    def test_funding_assignment_expiry(self):
        o=lab.fixture('O30')
        with self.assertRaises(lab.Rejected):
            lab.package(**o,nav=10000,cash=10000)
        p=lab.package(**o)
        at=dt.datetime.fromisoformat(p['exit_cut'])
        r=lab.close_package(p,{},at,at-lab.ONE,assignment=True)
        self.assertEqual(r['state'],'INVALID')
        self.assertIsNone(r['net'])
        self.assertGreater(r['physical_reserve'],10000)
        r=lab.close_package(p,{},at,at-lab.ONE)
        self.assertEqual(r['adverse_bound'],-p['loss'])
        late=dt.datetime.fromisoformat(p['hard_cut'])+dt.timedelta(days=1)
        self.assertEqual(lab.close_package(p,{},late,late-lab.ONE)['state'],'missing_exit')
        for patch in [dict(can_buy=False),dict(allowed_underlying=False),dict(earnings_clear=False),
                      dict(dividend_clear=False),dict(safe_window_confirmed=False),dict(simultaneous=False),
                      dict(early_assignment_managed=False),dict(can_write_defined=False)]:
            with self.assertRaises(lab.Rejected):
                lab.package(**{**o,'policy':replace(o['policy'],**patch)})
        x=lab.fixture('O00')
        for patch in [dict(expiry_order_ok=False),dict(broker_cut=None),dict(broker_cut=x['now'])]:
            with self.assertRaises(lab.Rejected):
                lab.package(**{**x,'policy':replace(x['policy'],**patch)})
        for kwargs in [dict(drawdown=.02),dict(group=500),dict(all_risk=1000)]:
            with self.assertRaises(lab.Rejected):
                lab.package(**o,**kwargs)

    def test_coverage_and_native_attribution(self):
        self.assertEqual(lab.coverage(0,0,0),'DATA_BLOCKED')
        self.assertEqual(lab.coverage(100,98,94),'INVALID')
        self.assertEqual(lab.coverage(100,98,97,True),'INVALID')
        self.assertEqual(lab.coverage(100,98,95),'quotes_only')
        self.assertTrue(lab.variance_test('O30',.3,.3,[100]*21))
        self.assertTrue(lab.variance_test('O120',.1,.1,[100,105]*10+[100]))
        self.assertAlmostEqual(sum(lab.attribution(10,2,3,-1,4,.1,1,1,0,-6,2).values()),10)

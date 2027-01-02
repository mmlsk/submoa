"""Supplemental boundary assertions. Entirely invented fixtures; no new study cells."""
from dataclasses import replace
from datetime import timedelta
import unittest
from .calendar_us import stamp,TEST
from research_signals import score
from .decisions import gradual
from .bars import Bar
from . import option_lab as opt


class Edges(unittest.TestCase):
    def test_ranking_tie_breaks(self):
        universe=[dict(symbol=f'X{i:02}',season=.002,path_return=.02,persistence=2)
                  for i in range(39,-1,-1)]
        self.assertEqual(score('S01',universe,True,None)[0],['X00'])
        self.assertEqual(score('S04',universe,True,None)[0],['X00','X01'])
        universe[0]['persistence']=60  # not inside the return shortlist
        self.assertEqual(score('S04',universe,True,None)[0],['X00','X01'])
        universe[0]['path_return']=.04
        self.assertEqual(score('S04',universe,True,None)[0],['X39','X00'])

    def test_historical_actions_not_silent_losses(self):
        ds=TEST[:61]
        tape={d:{945:Bar(100,101,99,100,1000,100)} for d in ds}
        tape[ds[-1]][945]=Bar(50,51,49,50,2000,100)
        growth,balance=gradual('XX',tape,ds,{('XX',ds[-1]):dict(split=2,div=1)})
        self.assertAlmostEqual(growth,.01)
        self.assertEqual(balance,1)
        self.assertIsNone(gradual('XX',tape,ds,{('XX',ds[-1]):dict(unsupported='merger')}))
        tape[ds[3]]={}
        self.assertIsNone(gradual('XX',tape,ds,{}))

    def test_early_close_after_holiday(self):
        self.assertEqual(opt.time_left(stamp('2023-11-22',900),stamp('2023-11-24',780)),270)
        self.assertEqual(opt.time_left(stamp('2023-03-10',930),stamp('2023-03-13',600)),60)
        with self.assertRaises(opt.Rejected):
            opt.legal_clock(stamp('2023-11-24',781))

    def test_expiry_and_strike_tie(self):
        o=opt.fixture('O14')
        p=o['chain'][0]
        possible=[replace(p,id='first',strike=99),replace(p,id='high',strike=101),
                  replace(p,id='later',expiry='2023-03-23',last_trade=stamp('2023-03-23',960))]
        ans=opt.pick('O14','SIM',100.,o['known'],list(reversed(possible)))
        self.assertEqual(ans[0][1].id,'first')

    def test_skew_and_impact(self):
        x=opt.fixture('O03')
        k=next(iter(x['quotes']))
        x['quotes'][k]=replace(x['quotes'][k],at=x['now']-timedelta(milliseconds=1750))
        with self.assertRaisesRegex(opt.Rejected,'synchronized'):
            opt.package(**x)
        x=opt.fixture('O00')
        a=opt.package(**x)
        b=opt.package(**x,mult=2)
        self.assertAlmostEqual(b['entry_fee'],2*a['entry_fee'])
        self.assertAlmostEqual(b['debit']-a['debit'],2)

    def test_no_partial_exit_or_option_print_as_nbbo(self):
        o=opt.fixture('O30')
        p=opt.package(**o)
        t=opt.dt.datetime.fromisoformat(p['exit_cut'])
        q={k:replace(v,at=t,received=t,na=1,nb=1) for k,v in o['quotes'].items()}
        self.assertEqual(opt.close_package(p,q,t,t-opt.ONE)['state'],'missing_exit')
        x={k:replace(v,kind='option_trade') for k,v in o['quotes'].items()}
        with self.assertRaises(opt.Rejected):
            opt.package(**{**o,'quotes':x})

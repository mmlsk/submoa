import math,tempfile,unittest
from copy import deepcopy
from datetime import datetime,timedelta,timezone
from .calendar_us import CAL,DAYS,TEST,IDX,stamp
from .fence import Denied,permit
from .decisions import make_frame,previous_slots,compile_frame,etf_features
from .execution import Book,sizing,charge,barrier
from .bars import Bar,book
from research_signals import decision
from .inference import hac,bootstrap,holm,worst_drawdown


def bar(p=100,high=100.8,low=99.9,close=100.1,v=500000):
    return Bar(p,high,low,close,v,1000)


def fake_order(d,hold=0,s='ABC',cell='S04'):
    return dict(symbol=s,cell=cell,role='base',date=d,end=DAYS[IDX[d]+hold],tf=15,entry_m=615,
        cut=915,ref=100,vol=500000,cap=.22,fraction=.045,bar_start=stamp(d,585).isoformat(),
        decision=stamp(d,600).isoformat(),seen=stamp(d,601).isoformat(),
        ready=(stamp(d,601)+timedelta(seconds=5)).isoformat(),event_id='sim/'+s,rationale='example')


class Engine(unittest.TestCase):
    def test_deadlines(self):
        self.assertEqual(CAL['2023-11-24'],780)
        self.assertNotIn('2018-12-05',CAL)
        self.assertIn('2021-12-31',CAL)
        self.assertNotIn('2023-06-19',CAL)
        self.assertEqual(stamp('2023-03-10',570).astimezone(timezone.utc).hour,14)
        self.assertEqual(stamp('2023-03-13',570).astimezone(timezone.utc).hour,13)
        self.assertEqual((len(CAL),len(TEST)),(1993,1509))

    def test_in_memory_boundaries(self):
        for x in [None,'2025-06-02','2025-05-30','2024-02-05','2026-12-29']:
            with self.assertRaises(Denied):
                permit('2020-01-03',x,'bars')
        with self.assertRaises(Denied):
            permit('2024-01-01','2024-01-31','bars')
        part=('2018-02-01','2018-02-28','bars')
        row=dict(t='2018-02-01T14:30:00Z',o=10,h=10,l=10,c=10,v=4,n=3)
        with self.assertRaises(Denied):
            book([row,row],part,5)
        with self.assertRaises(Denied):
            book([dict(row,t='2026-01-07T14:30:00Z')],part,5)
        self.assertEqual(book([dict(row,v=0)],part,5),({},1))

    def test_no_late_bar(self):
        d='2023-11-20'
        f=dict(cell='S03',source='fixture',gate=True,complete=True,threshold=-.01,
               bar_start=stamp(d,595).isoformat(),decision=stamp(d,600).isoformat(),
               observed=stamp(d,601).isoformat(),rows=[dict(symbol='SPY',ref=100,vol=1000,relative=-.05)])
        self.assertEqual(decision(f)['picks'],['SPY'])
        for arg in [dict(rows=[]),dict(source='public_mid'),dict(complete=False),
                    dict(observed=stamp(d,599).isoformat()),dict(provisional=True),
                    dict(observed=stamp(d,605).isoformat()),dict(gate=None),dict(threshold=math.nan)]:
            self.assertEqual(decision({**f,**arg})['state'],'unknown')

    def test_guarded_entry_and_ambiguity(self):
        self.assertEqual(barrier(bar(100,102,98),99,101,False),(99,'tie_stop','interval'))
        self.assertEqual(barrier(bar(89,103,88),99,101,False),(89,'gap_stop','open'))
        self.assertEqual(barrier(bar(100,102,98),99,101,True),(100,'time','open'))
        self.assertAlmostEqual(barrier(bar(90,91,88),99,101,False,True)[0],87.3)

    def test_size_and_gross_cost(self):
        o=fake_order(TEST[0])
        self.assertEqual(sizing(o,25000,25000,500,500)[0],0)
        self.assertEqual(sizing(o,25000,25000,0,1000)[0],0)
        self.assertEqual(sizing(o,25000,90,0,0)[0],0)
        q,r,p=sizing(dict(o,vol=450),25000,25000,0,0)
        self.assertEqual((q,p),(2,True))
        self.assertLessEqual(r,250)
        f=charge('X',100,10,100000)
        self.assertAlmostEqual(sum(f.values()),2+.20+.25+.005)
        self.assertAlmostEqual(sum(charge('X',100,10,100000,False,2).values()),2*sum(f.values()))
        self.assertGreaterEqual(sum(charge('X',3,100000,500000000).values()),300)
        for e in (10,10000,25000,150000):
            for c in (50,100,500,5000,18000):
                q,r,p=sizing(o,e,c,0,0)
                self.assertLessEqual(q*101,c)
                self.assertLessEqual(r,e/100+1e-7)

    def test_book_t2_full_protection(self):
        d=TEST[4];o=fake_order(d)
        series={s:{d:{615:bar(100,102,90)}} for s in ('ABC','DEF','XYZ')}
        b=Book('S04',25000)
        b.session(d,series,{},[o,fake_order(d,s='DEF'),fake_order(d,s='XYZ')])
        self.assertEqual((len(b.trades),b.flags['occupied'],b.flags['stop']),(2,1,2))
        self.assertLessEqual(b.risk_peak,.02)
        cash=b.cash
        self.assertGreater(b.pending,0.)
        b.session(TEST[5],series,{},[])
        self.assertEqual(cash,b.cash)
        b.session(TEST[6],series,{},[])
        self.assertAlmostEqual(b.pending,0.)
        self.assertAlmostEqual(b.cash,b.last)
        b.reconcile()
        b.enter(d,o,bar(),True)
        self.assertTrue(b.flags['daily_limit'])

    def test_missing_entry_and_rejected_exit(self):
        d=TEST[8];x=fake_order(d)
        b=Book('S04',10000)
        b.session(d,{'ABC':{d:{630:bar()}}},{},[x])
        self.assertEqual(b.flags['entry_gap'],1)
        t={m:bar() for m in range(615,915,15)}
        t[930]=bar(92,93,90,92)
        b.session(d,{'ABC':{d:t}},{},[x])
        self.assertEqual(b.trades[0]['exit_reference'],92)
        self.assertEqual(b.flags['deferred_exit'],1)
        self.assertEqual(b.trades[0]['missed_bars'],1)
        d=TEST[-1]
        c=Book('S04',25000)
        c.session(d,{'ABC':{d:{615:bar()}}},{},[fake_order(d)])
        self.assertEqual(c.bad,1)
        self.assertEqual(c.trades[0]['exit_reference'],0.)
        c.reconcile()

    def test_split_div_and_gap(self):
        d,e=TEST[10:12];b=Book('S04',25000)
        t={'ABC':{d:{m:bar() for m in range(570,960,15)},e:{570:bar(42,43,41,42)}}}
        a={('ABC',e):{'split':2,'div':.5}}
        b.run([d,e],t,a,{d:[fake_order(d,1)]})
        trade=b.trades[0]
        self.assertEqual(trade['exit_shares'],2*trade['shares'])
        self.assertAlmostEqual(trade['gross_div'],trade['shares'])
        self.assertEqual(trade['reason'],'gap_stop')
        self.assertAlmostEqual(trade['gross'],-15*trade['shares'])
        b.reconcile()

    def test_perturbed_future(self):
        ds=TEST[:100];j=65
        stocks={s:{d:{k:bar(close=100+.001*i) for k in (570,585,810,825,840,870,885,945)}
                   for d in ds} for i,s in enumerate(map(str,range(35)))}
        for code in ('S01','S02','S04'):
            m={'S01':855,'S02':840,'S04':600}[code]
            def run(t):
                u,v=previous_slots(t,ds)
                frame=make_frame(code,ds,j,t,{},u,v,None,None,None)
                return compile_frame(frame)
            changed=deepcopy(stocks)
            for hist in changed.values():
                for d in ds[j:]:
                    for k in hist[d]:
                        if d>ds[j] or k>=m:
                            hist[d][k]=bar(990,1000,900,981,12)
            self.assertEqual(run(stocks),run(changed))

    def test_inference(self):
        x=[.01,-.01]+[.0]*40
        self.assertAlmostEqual(hac(x)['hac_t'],0)
        self.assertEqual(bootstrap(x),bootstrap(x))
        self.assertEqual(holm(dict(a=.001,b=.04,c=1.)),dict(a=.003,b=.08,c=1.))
        self.assertAlmostEqual(worst_drawdown([-.05,.1,-.2,.3])['drawdown'],-.2)
        self.assertEqual(worst_drawdown([-.05,.1,-.2,.3])['recovery_after_trough_sessions'],1)

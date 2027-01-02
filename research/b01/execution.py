"""Cash-only long book. Prices in USD; modeled execution components debited exactly once."""
from __future__ import annotations
from collections import Counter,defaultdict
import math
from .calendar_us import CAL,DAYS,IDX,TEST,stamp
from .fence import position,Denied
from .decisions import route

PARTS=('ticket','per_share','regulatory','spread','slippage','impact','floor_add')
RUNS=('base','simple','placebo','double','latency','combined','gap')


def charge(s,p,q,vol,is_sale=False,mult=1):
    """One side. price is the raw trigger/open, not an already slipped fill."""
    if p<0 or q<1 or int(q)!=q or vol<=0:
        raise ValueError('bad fee arguments')
    etf=s in ('SPY','QQQ')
    notional=p*q
    spread,slip=(.5,.5) if etf else (1.5,1.)
    half_floor=10 if p<5 else (1 if etf else 2.5)
    a=dict(ticket=2.,per_share=.02*q,regulatory=(.00003*notional+.0002*q) if is_sale else 0.,
           spread=notional*spread/10000,slippage=notional*slip/10000,
           impact=notional*5*math.sqrt(q/vol)/10000)
    a['floor_add']=max(0.,notional*half_floor/10000-sum(a.values()))
    return {k:v*mult for k,v in a.items()}


def sizing(x,equity,available,group,aggregate):
    """Select size before observing the execution price. Reserve at the price collar."""
    s=x['symbol']
    collar=x['ref']*1.01
    distance=collar*x['fraction'] if x['fraction'] else collar-x['stop']
    volume=x['vol']
    budget=min(.01*equity,.02*equity-group,.04*equity-aggregate)
    buying=min(available,x['cap']*equity)
    if min(budget,buying,distance,volume)<=0:
        return 0,0.,False
    def risk(n):
        entry=sum(charge(s,collar,n,volume,False,2).values())
        exit_=sum(charge(s,collar,n,volume,True,2).values())
        return distance*n+entry+exit_,collar*n+entry
    left,right=0,int(min(buying/collar,budget/distance))
    while left<right:
        n=(left+right+1)//2
        loss,pay=risk(n)
        if loss<=budget and pay<=buying:
            left=n
        else:
            right=n-1
    q=min(left,int(.005*volume))
    return q,risk(q)[0] if q else 0.,q<left


def barrier(b,stop,target,cut,gap=False):
    """Return raw sell proxy, reason, clock precision. A resting stop never waits for a scan."""
    if b.o<=stop:
        return b.o*(.97 if gap else 1),'gap_stop','open'
    if target is not None and b.o>=target:
        return target,'target_open','open'
    if cut:
        return b.o,'time','open'
    if b.l<=stop:
        return stop*(.97 if gap else 1),('tie_stop' if target and b.h>=target else 'stop'),'interval'
    if target is not None and b.h>=target:
        return target,'target','interval'
    return None


class Book:
    def __init__(self,cell,capital,scenario='base',veto=None,record=True):
        self.cell=cell
        self.tf=5 if cell in ('S03','C09') else 15
        self.initial=self.cash=self.last=float(capital)
        self.scenario=scenario
        self.veto=veto
        self.record=record
        self.mult=2 if scenario in ('double','combined') else 1
        self.gap=scenario=='gap'
        self.open={}
        self.due=defaultdict(float)
        self.pending=0.
        self.daily=[]
        self.trades=[]
        self.skips=[]
        self.flags=Counter()
        self.orders=0
        self.bad=0
        self.risk_peak=0.
        self.entry_max=0.
        self.min_cash=capital

    def nav(self):
        return self.cash+self.pending+sum(p['q']*p['mark'] for p in self.open.values())

    def defer(self,amt,when):
        self.due[when]+=amt
        self.pending+=amt

    def skip(self,d,x,why):
        self.flags[why]+=1
        if self.record:
            self.skips.append(dict(cell=self.cell,capital=self.initial,scenario=self.scenario,
                date=d,symbol=x['symbol'],event=x['event_id'],reason=why))

    def corporate(self,d,p,action):
        a=action or {}
        ratio=a.get('split',1.)
        if ratio!=1:
            self.flags['held_split']+=1
            exact=p['q']*ratio
            if exact!=int(exact):
                self.flags['fraction_zero_bound']+=1
            p['q']=int(exact)
            p['mark']/=ratio
            p['stop']/=ratio
            if p['target'] is not None:
                p['target']/=ratio
            p['vol']*=ratio
            if not p['q']:
                raise Denied('held reverse split leaves no deployable unit')
        if a.get('div'):
            self.flags['held_dividend']+=1
            div=p['q']*a['div']
            p['gross_div']+=div
            p['net_div']+=div*.70
            self.today_div+=div*.70
            paid=a.get('pay')
            when=IDX.get(paid,10**8)
            self.defer(div*.70,max(IDX[d]+1,when))
            if when==10**8:
                self.flags['div_reserved']+=1
        if a.get('spin'):
            self.flags['spin_zero_bound']+=1
        if a.get('alias'):
            self.flags['name_continuity']+=1
        if 'unsupported' in a:
            self.bad+=1
            self.flags['unsupported_action']+=1

    def enter(self,d,x,b,halt):
        s=x['symbol']
        if s==self.veto:
            return
        self.orders+=1
        if halt:
            return self.skip(d,x,'daily_limit')
        if s in self.open or len(self.open)>=(2 if self.cell=='S04' else 1):
            return self.skip(d,x,'occupied')
        equity=self.nav()
        group=sum(p['planned'] for p in self.open.values())
        q,plan,partial=sizing(x,equity,self.cash,group,group)
        if b is None:
            return self.skip(d,x,'entry_gap')
        if not q:
            return self.skip(d,x,'cash_risk_or_depth')
        if x.get('target') is not None and not x['stop']<b.o<x['target']:
            return self.skip(d,x,'already_through')
        fees=charge(s,b.o,q,x['vol'],False,self.mult)
        paid=b.o*q+sum(fees.values())
        if b.o+sum(fees[k] for k in ('spread','slippage','impact'))/q>x['ref']*1.01:
            return self.skip(d,x,'above_limit')
        if paid>self.cash+1e-7 or plan>.01*equity+1e-7 or plan+group>.02*equity+1e-7:
            raise AssertionError('overspent cash or risk')
        stop=b.o*(1-x['fraction']) if x['fraction'] else x['stop']
        self.cash-=paid
        self.min_cash=min(self.cash,self.min_cash)
        self.today_cost+=sum(fees.values())
        self.today_notional+=b.o*q
        self.entry_max=max(self.entry_max,plan/equity)
        self.risk_peak=max(self.risk_peak,(plan+group)/equity)
        if partial:
            self.flags['partial']+=1
        self.open[s]=dict(order=x,q=q,qty=q,planned=plan,equity=equity,entry=b.o,mark=b.o,vol=x['vol'],
                          stop=stop,initial_stop=stop,target=x.get('target'),entry_cost=fees,
                          gross_div=0.,net_div=0.,partial=partial,missing=0)

    def leave(self,d,m,s,px,reason,precision):
        p=self.open.pop(s)
        x=p['order']
        q=p['q']
        position(x['date'],d,d[:4]+'-12-31')
        fees=charge(s,px,q,p['vol'],True,self.mult)
        exit_cost=sum(fees.values())
        cost=exit_cost+sum(p['entry_cost'].values())
        gross=px*q-p['entry']*p['qty']+p['gross_div']
        withholding=p['gross_div']-p['net_div']
        net=gross-cost-withholding
        self.defer(px*q-exit_cost,IDX[d]+2)
        self.today_cost+=exit_cost
        self.today_notional+=q*px
        self.flags[reason]+=1
        if self.record:
            t=x['date']
            self.trades.append(dict(cell=self.cell,capital=self.initial,scenario=self.scenario,
                symbol=s,side='LONG',dte='shares',event=x['event_id'],year=t[:4],date=t,
                signal_bar=x['bar_start'],decision=x['decision'],observed=x['seen'],ready=x['ready'],
                intended=stamp(t,x['entry_m']).isoformat(),entry_proxy=stamp(t,x['entry_m']).isoformat(),
                planned_time_exit=stamp(x['end'],x['cut']).isoformat(),exit_date=d,
                exit_from=stamp(d,m).isoformat(),exit_to=stamp(d,m+self.tf if precision=='interval' else m).isoformat(),
                precision=precision,reason=reason,price_source='trade bars + assumed frictions',
                shares=p['qty'],exit_shares=q,planned_risk=p['planned'],pre_nav=p['equity'],
                stop=p['initial_stop'],target=p['target'],partial=p['partial'],missed_bars=p['missing'],
                entry_reference=p['entry'],exit_reference=px,entry_notional=p['entry']*p['qty'],
                entry_debit=p['entry']*p['qty']+sum(p['entry_cost'].values()),
                exit_credit=px*q-exit_cost,entry_friction=sum(p['entry_cost'].values()),
                exit_friction=exit_cost,gross=gross,friction=cost,gross_div=p['gross_div'],
                withholding=withholding,net=net,r=net/p['planned'],
                trade_bps=net/(p['entry']*p['qty'])*1e4,rationale=x['rationale'],
                **{k:p['entry_cost'][k]+fees[k] for k in PARTS}))

    def session(self,d,tape,events,orders):
        i=IDX[d];tf=self.tf;end=CAL[d]
        settle=self.due.pop(i,0.)
        self.pending-=settle
        self.cash+=settle
        self.today_cost=self.today_notional=self.today_div=0.
        for s,p in self.open.items():
            self.corporate(d,p,events.get((s,d)))
        active=bool(self.open)
        lost=False
        exposure=0.
        by_m=defaultdict(list)
        for x in orders:
            by_m[x['entry_m']].append(x)
        start=570 if self.open else min(by_m,default=end)
        for m in range(start,end,tf):
            if not self.open and not by_m:
                break
            # Mark existing holdings at the first print, not this bar's closing price.
            for s,p in self.open.items():
                b=tape[s].get(d,{}).get(m)
                if b:
                    p['mark']=b.o
            lost=lost or self.nav()<=self.last*.98
            for x in by_m.pop(m,[]):
                self.enter(d,x,tape[x['symbol']].get(d,{}).get(m),lost)
                lost=lost or self.nav()<=self.last*.98
            active=active or bool(self.open)
            for s,p in list(self.open.items()):
                b=tape[s].get(d,{}).get(m)
                past=(d,m)>=(p['order']['end'],p['order']['cut'])
                if not b:
                    p['missing']+=1
                    self.flags['missing_held_bar']+=1
                    if past:
                        self.flags['deferred_exit']+=1
                    exposure+=p['q']*p['mark']*tf
                    continue
                hit=barrier(b,p['stop'],p['target'],past,self.gap)
                if not hit or hit[2]=='interval':
                    exposure+=p['q']*b.o*tf
                if hit:
                    self.leave(d,m,s,*hit)
                else:
                    p['mark']=b.c
            lost=lost or self.nav()<=self.last*.98
        if by_m:
            raise Denied('order not aligned')
        if self.open and (i+1==len(CAL) or DAYS[i+1][:4]!=d[:4]):
            for s in list(self.open):
                self.leave(d,end,s,0.,'unpriced_max_loss','bound')
                self.bad+=1
        nav=self.nav()
        if nav<=0 or self.cash<-.0001:
            raise Denied('account insolvency')
        if lost:
            self.flags['loss_lock_days']+=1
        if self.record:
            self.daily.append(dict(cell=self.cell,capital=self.initial,scenario=self.scenario,date=d,
                fold=d[:4],equity=nav,ret=nav/self.last-1,pnl=nav-self.last,cash=self.cash,
                receivable=self.pending,positions=len(self.open),active=int(active),friction=self.today_cost,
                net_div=self.today_div,turnover=self.today_notional/self.last,
                exposure=exposure/((end-570)*self.last),lock=int(lost)))
        self.last=nav

    def run(self,days,tape,events,orders):
        routed=route(orders,self.scenario,self.scenario in ('latency','combined'))
        for d in days:
            self.session(d,tape,events,routed.get(d,[]))
        return self

    def reconcile(self):
        if self.open:
            raise AssertionError('not flat')
        if self.record:
            profit=sum(t['net'] for t in self.trades)
            if abs(self.last-self.initial-profit)>.0001:
                raise AssertionError('cash flows disagree with final marks')
            if abs(sum(d['friction'] for d in self.daily)-sum(t['friction'] for t in self.trades))>.0001:
                raise AssertionError('frictions booked twice')
        return dict(minimum_settled=self.min_cash,peak_group_risk=self.risk_peak,
                    peak_single_risk=self.entry_max,opportunities=self.orders,
                    price_coverage=1-self.flags['entry_gap']/self.orders if self.orders else None,
                    invalid_outcomes=self.bad,flags=dict(self.flags))

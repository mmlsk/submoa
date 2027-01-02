"""Paired calendar-time statistics. All functions in decimal returns unless labeled."""
from functools import lru_cache
import math,random,statistics as st
from .rules import BLOCK,H,RESAMPLES,SEED
from .execution import PARTS
from .calendar_us import TEST

def ratio(a,b):
    return a/b if b else None

def series(book):
    return [r['ret'] for r in book.daily]

def pair(x,y):
    if len(x)!=len(y):
        raise ValueError('unpaired days')
    return [a-b for a,b in zip(x,y)]

def worst_drawdown(returns):
    nav=peak=1.
    high=trough=ref=0
    level=1.
    dd=0.
    recovery=None
    for j,r in enumerate(returns,1):
        nav*=1+r
        if nav>=peak:
            peak=nav
            high=j
        if nav/peak-1<dd:
            dd=nav/peak-1
            trough=j
            ref=high
            level=peak
            recovery=None
        elif trough and recovery is None and nav>=level:
            recovery=j-trough
    return dict(drawdown=dd,dd_peak_index=ref,dd_trough_index=trough,
                recovery_after_trough_sessions=recovery,unrecovered=bool(dd and recovery is None))

def path_stats(x):
    avg=st.fmean(x)
    end=math.prod(1+r for r in x)
    n=len(x)
    return dict(net_return=end-1,cagr=end**(252/n)-1,annual_arithmetic=252*avg,
                sharpe=ratio(avg*math.sqrt(252),st.stdev(x)) if n>1 else None,
                sortino=ratio(avg*math.sqrt(252),math.sqrt(st.fmean(min(v,0)**2 for v in x))),
                worst_day=min(x),es95=st.fmean(sorted(x)[:math.ceil(.05*n)]),**worst_drawdown(x))

def trade_stats(trades):
    vals=[x['net'] for x in trades]
    win=[a for a in vals if a>0]
    loss=[a for a in vals if a<0]
    return dict(trades=len(vals),entry_dates=len({t['date'] for t in trades}),
            gross_usd=sum(t['gross'] for t in trades),friction_usd=sum(t['friction'] for t in trades),
            withheld_usd=sum(t['withholding'] for t in trades),net_usd=sum(vals),
            win_rate=ratio(len(win),len(vals)),win_usd=st.fmean(win) if win else None,
            loss_usd=st.fmean(loss) if loss else None,
            payoff=st.fmean(win)/-st.fmean(loss) if win and loss else None,
            profit_factor=ratio(sum(win),-sum(loss)),
            expectancy_usd=st.fmean(vals) if vals else None,
            expectancy_bp=st.fmean(x['trade_bps'] for x in trades) if vals else None,
            expectancy_r=st.fmean(x['r'] for x in trades) if vals else None,
            gross_trade_bp=st.fmean(x['gross']/x['entry_notional']*1e4 for x in trades) if vals else None)

def hac(x,lag=H):
    n=len(x)
    avg=st.fmean(x)
    z=[a-avg for a in x]
    gamma0=st.fmean(a*a for a in z)
    longrun=gamma0
    for k in range(1,min(lag+1,n)):
        longrun+=2*(1-k/(lag+1))*math.fsum(a*b for a,b in zip(z,z[k:]))/n
    se=math.sqrt(max(0,longrun)/n)
    t=avg/se if se>1e-15 else None
    return dict(hac_t=t,hac_se_daily=se,hac_p=math.erfc(t/math.sqrt(2))/2 if t is not None else 1.,
                n_eff=min(n,n*gamma0/longrun) if longrun>0 else 0.,
                mde80_annual=(3+st.NormalDist().inv_cdf(.80))*se*252 if t is not None else None)

@lru_cache(maxsize=2)
def draws(n):
    r=random.Random(SEED)
    k=math.ceil(n/BLOCK)
    return [tuple(r.randrange(n-BLOCK+1) for _ in range(k)) for _ in range(RESAMPLES)]

def bootstrap(x):
    n=len(x)
    acc=[0.]
    for val in x:
        acc.append(acc[-1]+val)
    full=[b-a for a,b in zip(acc,acc[BLOCK:])]
    last=n%BLOCK or BLOCK
    partial=[b-a for a,b in zip(acc,acc[last:])]
    means=sorted((math.fsum(full[j] for j in row[:-1])+partial[row[-1]])/n for row in draws(n))
    def pct(p):
        j=(len(means)-1)*p
        lo=int(j)
        return means[lo]+(means[lo+1]-means[lo])*(j-lo)
    avg=st.fmean(x)
    p=(1+sum(y-avg>=avg for y in means))/(len(means)+1)
    return dict(lower=252*pct(.025),upper=252*pct(.975),block_p=p)

def holm(ps):
    last=0.
    out={}
    for i,key in enumerate(sorted(ps,key=lambda s:(ps[s],s))):
        last=max(last,min(1.,(len(ps)-i)*ps[key]))
        out[key]=last
    return out

def occupied(daily):
    return len({i//BLOCK for i,d in enumerate(daily) if d['active']})

def trimmed(x,n):
    return st.fmean(sorted(x)[:-n])*252

def facts(book,y):
    x=series(book);z=pair(x,y)
    q=path_stats(x)
    q.update(trade_stats(book.trades))
    q.update(hac(z))
    q.update(bootstrap(z))
    sorted_days=sorted(z,reverse=True)
    half=next(i for i,d in enumerate(TEST) if d[:4]=='2020')
    q.update(cell=book.cell,capital=book.initial,terminal=book.last,n=len(z),
        mean_daily_excess=st.fmean(z),annual_excess=252*st.fmean(z),
        first_half=252*st.fmean(z[:half]),last_half=252*st.fmean(z[half:]),
        top5_excess_sum=sum(sorted_days[:5]),top5_share_signed=ratio(sum(sorted_days[:5]),sum(z)),
        top5_share_positive=ratio(sum(sorted_days[:5]),sum(r for r in z if r>0)),
        top1_trimmed=trimmed(z,math.ceil(len(z)*.01)),top2_trimmed=trimmed(z,2),
        active=sum(d['active'] for d in book.daily),blocks=occupied(book.daily),
        turnover=sum(d['turnover'] for d in book.daily)*252/len(x),
        intraday_exposure=st.fmean(d['exposure'] for d in book.daily),
        overnight_sessions=sum(d['positions']>0 for d in book.daily),
        worst_day_date=TEST[x.index(min(x))],p_raw=max(q['hac_p'],q['block_p']))
    bp_unit=sum(t['entry_notional']+t['exit_reference']*t['exit_shares'] for t in book.trades)/20000
    friction={k:sum(t[k] for t in book.trades) for k in PARTS}
    q['cost']=friction
    q['avg_spread_bp_rt']=ratio(friction['spread'],bp_unit)
    q['break_even_spread_bp_rt']=ratio(friction['spread']+q['net_usd'],bp_unit)
    q['account']=book.reconcile()
    return q

def decide(q,option=False):
    if option:
        return 'DATA_BLOCKED'
    a=q['account']
    valid=not a['invalid_outcomes'] and (a['price_coverage'] or 0)>=.95 and q['coverage_ok']
    enough=q['blocks']>=30 and q['active']>=60 and q['hac_t'] is not None
    q['gates']=dict(intact=valid,eligible=q['cell']!='S03',sample=enough,absolute=q['net_usd']>0,
        material=q['annual_excess']>=.05,sharpe=(q['sharpe'] or 0)>=1,drawdown=q['drawdown']>=-.15,
        halves=min(q['first_half'],q['last_half'])>0,t=(q['hac_t'] or 0)>=3,holm=q['holm']<=.05,
        trim=q['top1_trimmed']>0,stress=q['combined_trim2']>0)
    if not valid:
        return 'INVALID'
    if all(q['gates'].values()):
        return 'DEV_ONLY'
    if q['net_usd']<=0 or q['annual_excess']<=0 or q['upper']<.05:
        return 'REJECTED'
    if q['cell']=='S03':
        return 'DATA_BLOCKED'
    return 'INCONCLUSIVE'

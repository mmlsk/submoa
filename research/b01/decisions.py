"""Causal feature joins. All labels/prices after the cut belong to execution.py."""
from __future__ import annotations
from datetime import datetime,timedelta
from statistics import median,fmean
from math import prod,ceil
from .calendar_us import CAL, DAYS, TEST, IDX,stamp
from .fence import position,digest,permit,Denied
from research_signals import decision, SPECS, DEFINITION


def etf_features(etfs):
    # A separate price proxy; never use the adjusted passive series as input.
    rel={}
    for i in range(22,len(DAYS)):
        d=DAYS[i]
        a,b=DAYS[i-22],DAYS[i-2]
        try:
            def ret(s):
                return etfs[s][b][CAL[b]-5].c/etfs[s][a][CAL[a]-5].c-1
            rel[d]=ret('SPY')-ret('TLT')
        except KeyError:
            continue
    folds={}
    for year in range(2018,2024):
        train=[d for d in DAYS if int(d[:4])<year][:-1]
        xs=sorted(rel[d] for d in train if d in rel)
        if len(xs)<200:
            raise Denied('insufficient calibration')
        folds[year]=dict(last=train[-1],n=len(xs),q25=xs[ceil(.25*len(xs))-1])
    return rel,folds


def two_slots(bars,m):
    x,y=bars.get(m),bars.get(m+15)
    if x is not None and y is not None:
        return (y.c/x.o-1,x.v*x.c+y.v*y.c)


def previous_slots(stocks,days):
    """Cache per-date statistics. No scalar is fitted across test dates."""
    slots={};volume={}
    for d in days:
        xs={}
        for s,history in stocks.items():
            bars=history.get(d,{})
            x=two_slots(bars,870)
            if x:
                xs[s]=x[0]
            vol=two_slots(bars,810)
            if vol:
                volume[s,d]=vol[1]
        if len(xs)>=30:
            center=median(xs.values())
            for s,r in xs.items():
                slots[s,d]=r-center
    return slots,volume


def gradual(s,history,past,events):
    ratios=[]
    if len(past)!=61:
        return None
    for a,b in zip(past,past[1:]):
        first=history.get(a,{}).get(CAL[a]-15)
        last=history.get(b,{}).get(CAL[b]-15)
        if not first or not last:
            return None
        e=events.get((s,b),{})
        if 'unsupported' in e:
            return None
        ratios.append((last.c*e.get('split',1)+e.get('div',0))/first.c)
    return prod(ratios)-1,sum((x>1)-(x<1) for x in ratios)


def month_tail(d):
    i=IDX[d]
    return len(DAYS)<=i+4 or DAYS[i+4][:7]!=d[:7]


def make_frame(code,days,j,stocks,events,slots,volume,etfs,rel,folds):
    d=days[j]
    m,tf,stop,cap=SPECS[code]
    at=stamp(d,m)
    gate=True
    rows=[]
    threshold=None
    complete=True
    if code in ('S01','S02'):
        gate=j>=21 and CAL[d]==960
    if code=='S04':
        gate=j>=65 and (j-65)%16==0 and j+15<len(days)
    if code=='S03':
        gate=month_tail(d)
        prior=etfs['SPY'][d]
        complete=all(k in prior for k in range(570,m,tf))
        threshold=folds[int(d[:4])]['q25']
        if complete and d in rel:
            b=prior[m-tf]
            rows=[dict(symbol='SPY',relative=rel[d],ref=b.c,vol=b.v)]
    elif gate:
        past=days[j-21:j-1]
        for s,hist in stocks.items():
            current=hist.get(d,{})
            b=current.get(m-tf)
            if 570 not in current or not b:
                continue
            r=dict(symbol=s,ref=b.c,vol=b.v)
            if code=='S01':
                x=[slots[s,k] for k in past if (s,k) in slots]
                if len(x)<18:
                    continue
                r.update(season=fmean(x))
            elif code=='S02':
                x=[volume[s,k] for k in past if (s,k) in volume]
                current_pair=two_slots(current,810)
                if len(x)<18 or not current_pair or median(x)<=0:
                    continue
                r.update(shock=current_pair[0],flow=current_pair[1]/median(x))
            else:
                result=gradual(s,hist,days[j-62:j-1],events)
                if result is None:
                    continue
                r.update(path_return=result[0],persistence=result[1])
            rows.append(r)
    return dict(cell=code,source='development',bar_start=(at-timedelta(minutes=tf)).isoformat(),
                decision=at.isoformat(),observed=(at+timedelta(seconds=60)).isoformat(),
                gate=gate,rows=rows,complete=complete,threshold=threshold)


def ticket(frame,res,row,role):
    code=frame['cell']
    m,tf,stop,cap=SPECS[code]
    at=datetime.fromisoformat(frame['decision'])
    d=at.date().isoformat()
    end=DAYS[IDX[d]+14] if code=='S04' else d
    position(d,end,d[:4]+'-12-31')
    cut={'S01':900,'S02':915,'S03':CAL[end]-15,'S04':CAL[end]-45}[code]
    return dict(cell=code,role=role,date=d,bar_start=frame['bar_start'],decision=frame['decision'],
        seen=frame['observed'],ready=(at+timedelta(seconds=65)).isoformat(),
        symbol=row['symbol'],side='LONG',dte='shares',tf=tf,ref=row['ref'],vol=row['vol'],
        fraction=stop,cap=cap,entry_m=m+tf,cut=cut,end=end,rationale=res['reason'],
        field_hash=digest(row),event_id=f"{DEFINITION}/{code}/{d}/{row['symbol']}/{role}")


def compile_frame(frame):
    r=decision(frame)
    rows={row['symbol']:row for row in frame['rows']}
    orders={tag:[ticket(frame,r,rows[s],tag) for s in r[k]] for tag,k in
            [('base','picks'),('simple','alternative')]}
    summary=dict(date=frame['decision'][:10],cell=frame['cell'],cut=frame['decision'],
                seen=frame['observed'],n=len(rows),calendar=frame['gate'],state=r['state'],
                picks=';'.join(r['picks']),alternative=';'.join(r['alternative']),
                reason=r['reason'],features=digest(frame))
    return orders,summary


def yearly(days,stocks,events,etfs,rel,folds):
    slots,volume=previous_slots(stocks,days)
    result={k:{'base':{},'simple':{}} for k in SPECS}
    summary=[]
    for j,d in enumerate(days):
        for code in SPECS:
            frame=make_frame(code,days,j,stocks,events,slots,volume,etfs,rel,folds)
            orders,audit=compile_frame(frame)
            for role in orders:
                result[code][role][d]=orders[role]
            summary.append(audit)
    return result,summary


def canonical_orders(rows,etfs):
    decisions={};audit=[]
    for d in TEST:
        pick=[]
        for row in sorted(rows[d],key=lambda r:(r['minute'],r['symbol']!='SPY')):
            s,m=row['symbol'],row['minute']
            if row['side']!='CALL':
                reason='unverified borrow, no share short'
            elif pick:
                reason='one signal per day'
            elif m+10>=CAL[d]-15:
                reason='late'
            else:
                b=etfs[s][d][m]
                event=f"C09/{d}/{s}/{m}"
                start=stamp(d,m)
                reason='eligible'
                pick.append(dict(cell='C09',date=d,symbol=s,side='LONG',dte='shares',tf=5,
                    ref=b.c,vol=b.v,entry_m=m+10,cut=CAL[d]-15,end=d,cap=.47,role='base',
                    bar_start=start.isoformat(),decision=(start+timedelta(minutes=5)).isoformat(),
                    seen=(start+timedelta(minutes=6)).isoformat(),
                    ready=(start+timedelta(minutes=6,seconds=5)).isoformat(),
                    fraction=None,stop=row['stop'],target=row['target'],rationale='9/13 CALL',
                    field_hash=digest(row),event_id=event))
            audit.append(dict(date=d,symbol=s,minute=m,side=row['side'],reason=reason))
        decisions[d]=pick
    return decisions,audit


def route(orders,role,lag=False):
    bydate={}
    for d,arr in orders.items():
        for order in arr:
            x=dict(order)
            if role=='placebo':
                if x['cell']=='S04':
                    x['date']=DAYS[IDX[d]+1]
                    x['end']=DAYS[IDX[x['end']]+1]
                    x['cut']=CAL[x['end']]-45
                elif x['cell']=='S03':
                    x['entry_m']+=60
                else:
                    x['entry_m']+=30
                    x['cut']+=30
            if lag:
                x['entry_m']+=x['tf']
                x['cut']+=x['tf']
            position(x['date'],x['end'],d[:4]+'-12-31')
            if x['cut']>=CAL[x['end']] or stamp(x['date'],x['entry_m'])<=datetime.fromisoformat(x['ready']):
                raise Denied('unreachable clock')
            bydate.setdefault(x['date'],[]).append(x)
    return bydate

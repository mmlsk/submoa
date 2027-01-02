"""Offline option feasibility and quote arithmetic. No client, live API or order sink.

This is a rejection-first harness. Demonstrations and unit tests are *synthetic*.
Never accept a purported real-data surface without an independently audited importer.
"""
from __future__ import annotations
import datetime as dt
import json,math,statistics as st
from dataclasses import dataclass,replace,asdict
from .calendar_us import CAL,DAYS,IDX,stamp
from .fence import permit,position,Denied,NY
from .rules import OPTIONS

SPEC={r[0]:r for r in OPTIONS}
ONE=dt.timedelta(seconds=1)


class Rejected(ValueError):
    pass


def require(condition,why):
    if not condition:
        raise Rejected(why)


@dataclass(frozen=True)
class Contract:
    id:str
    root:str
    right:str
    expiry:str
    strike:float
    listed_at:dt.datetime
    last_trade:dt.datetime
    oi:int
    oi_session:str
    oi_available:dt.datetime
    multiplier:int=100
    deliverable:str='100 ordinary shares'
    currency:str='USD'
    active:bool=True


@dataclass(frozen=True)
class Quote:
    id:str
    at:dt.datetime
    received:dt.datetime
    bid:float
    ask:float
    nb:int
    na:int
    kind:str='synthetic_NBBO'
    firm:bool=True


@dataclass(frozen=True)
class Controls:
    can_buy:bool=False
    can_write_defined:bool=False
    allowed_underlying:bool=False
    simultaneous:bool=False
    early_assignment_managed:bool=False
    earnings_clear:bool=False
    dividend_clear:bool=False
    safe_window_confirmed:bool=False
    expiry_order_ok:bool=False
    broker_cut:dt.datetime|None=None


def aware(x):
    return isinstance(x,dt.datetime) and x.utcoffset() is not None


def legal_clock(x):
    require(aware(x),'timezone unknown')
    d=x.astimezone(NY).date().isoformat()
    permit(d,d,'quote')
    require(d in CAL and stamp(d,570)<=x<stamp(d,CAL[d]),'outside regular session')
    return d


def time_left(at,cut):
    """Remaining scheduled RTH minutes, not DTE or holding horizon."""
    d=legal_clock(at)
    last=cut.astimezone(NY).date().isoformat()
    permit(d,last,'calendar')
    require(last in CAL,'expiry not on approved calendar')
    return sum(max(0,(min(stamp(s,CAL[s]),cut)-max(stamp(s,570),at)).total_seconds()/60)
               for s in DAYS[IDX[d]:IDX[last]+1])


def pick(code,root,spot,known,listing):
    _,parent,lo,hi,goal,structure,legs,age,_=SPEC[code]
    today=legal_clock(known)
    require(spot>0 and math.isfinite(spot),'underlying unavailable')
    pool=[]
    for c in listing:
        if c.root!=root or not c.active or not aware(c.listed_at) or c.listed_at>known:
            continue
        permit(today,c.expiry,'listing')
        n=(dt.date.fromisoformat(c.expiry)-dt.date.fromisoformat(today)).days
        if lo<=n<=hi:
            pool.append((abs(n-goal),c.expiry,c))
    require(pool,'no listed expiry')
    expiry=min(x[:2] for x in pool)[1]
    require(expiry in CAL,'not a session expiry')
    out=[]
    for right,qty,k in legs:
        candidates=[c for _,day,c in pool if day==expiry and c.right==right]
        require(candidates,'missing leg listing')
        c=min(candidates,key=lambda a:(round(abs(a.strike-spot*k),10),a.strike,a.id))
        require(c.currency=='USD' and c.multiplier==100 and c.deliverable=='100 ordinary shares',
                'nonstandard deliverable')
        require(aware(c.last_trade) and c.last_trade.astimezone(NY).date().isoformat()==expiry
                and c.last_trade>known and c.strike>0 and math.isfinite(c.strike),'invalid contract')
        require(IDX[today]>0 and c.oi_session==DAYS[IDX[today]-1] and c.oi>=100 and
                aware(c.oi_available) and c.oi_available<=known,'open interest missing, stale or future')
        out.append((qty,c))
    require(len({c.id for _,c in out})==len(out),'duplicate strike / identifier')
    strikes=[c.strike for _,c in out]
    if len(strikes)>1:
        sig=-1 if code=='O120' else 1
        require(all((b-a)*sig>0 for a,b in zip(strikes,strikes[1:])),'unordered wings')
    return tuple(out)


def marked(legs,quotes,now,ready,age,side,mult=1):
    d=legal_clock(now)
    require(legal_clock(ready)==d and ready<=now,'execution clock')
    require(side in ('open','close') and mult in (1,2),'invalid direction/stress')
    log=[];times=[];depth=[];debit=0.
    for weight,c in legs:
        q=quotes.get(c.id)
        require(q is not None and q.id==c.id and q.kind=='synthetic_NBBO' and q.firm,'no firm synchronized quote')
        require(aware(q.at) and aware(q.received) and ready<=q.at<=q.received<=now<c.last_trade
                and (now-q.at).total_seconds()<=age,'stale, premature or future quote')
        require(math.isfinite(q.bid) and math.isfinite(q.ask) and 0<q.bid<=q.ask,'crossed or invalid')
        mid=(q.bid+q.ask)/2
        require(q.ask-q.bid<=min(.2,mid*.10)+1e-10,'wide')
        require(min(q.na,q.nb)>=1 and int(q.na)==q.na and int(q.nb)==q.nb,'no size')
        direction=weight*(1 if side=='open' else -1)
        px=mid+direction*mult*((q.ask-q.bid)/2+.01)
        require(px>0,'no attainable premium')
        times.append(q.at)
        depth.append(q.na if direction>0 else q.nb)
        debit+=px*100*direction
        log.append(dict(contract=c.id,right=c.right,k=c.strike,expiry=c.expiry,
                        side=('buy' if direction==1 else 'sell')+'_to_'+side,
                        bid=q.bid,ask=q.ask,quote=q.at.isoformat(),seen=q.received.isoformat(),
                        price=round(px,6)))
    require(max(times)-min(times)<=ONE,'legs not synchronized')
    return debit,min(depth),log,len(legs)*.70*mult


def package(code,root,spot,chain,quotes,known,ready,now,exit_time,policy,nav=25000,cash=25000,
            group=0.,all_risk=0.,drawdown=0.,mult=1):
    require(code in SPEC and all(aware(x) for x in (known,ready,now)) and known<=ready<=now,'invalid time')
    require(policy.can_buy and policy.allowed_underlying,'no product permission')
    require(policy.safe_window_confirmed and policy.earnings_clear and policy.dividend_clear,'unsafe event window')
    require(drawdown<.02 and min(nav,cash)>0 and min(group,all_risk)>=0,'account risk stop')
    require(aware(policy.broker_cut) and aware(exit_time),'broker cutoff unknown')
    today=legal_clock(now)
    require(legal_clock(known)==today,'signal not current')
    require(math.isfinite(spot) and spot>0,'invalid spot')
    legs=pick(code,root,spot,known,chain)
    if any(w<0 for w,_ in legs):
        require(policy.can_write_defined and policy.early_assignment_managed and
                policy.simultaneous,'no bounded simultaneous workflow')
    end=min(c.last_trade for _,c in legs)
    expiry=legs[0][1].expiry
    hard=min(stamp(expiry,CAL[expiry]),end,policy.broker_cut)-dt.timedelta(minutes=45)
    require(code!='O00' or policy.expiry_order_ok,'0DTE access unverified')
    if code=='O00':
        require(policy.broker_cut.astimezone(NY).date().isoformat()==today,'wrong expiry cutoff')
        exit_time=min(exit_time,hard)
    require(now<exit_time<=hard,'no safe exit buffer')
    position(today,legal_clock(exit_time),today[:4]+'-12-31')
    spend,size,open_log,fee=marked(legs,quotes,now,ready,SPEC[code][7],'open',mult)
    strikes=[c.strike for _,c in legs]
    if code=='O30':
        width=100*max(strikes[1]-strikes[0],strikes[3]-strikes[2])
        require(-width<spend<0,'not a net credit')
        risk=width+spend+2*fee
    else:
        require(spend>0 and (len(strikes)==1 or spend<100*abs(strikes[1]-strikes[0])),'invalid debit')
        risk=spend+2*fee
    # Physical delivery is an additional feasibility constraint, not reusable collateral.
    reserve=max([100*c.strike for _,c in legs]+[0.])
    need=max(risk,reserve+fee+max(spend,0))
    limit=min(.01*nav,.02*nav-group,.04*nav-all_risk)
    count=min(int(limit//risk),int(cash//need),int(size))
    require(count>=1,'risk or assignment funding')
    dte=(dt.date.fromisoformat(expiry)-dt.date.fromisoformat(today)).days
    return dict(code=code,evidence='synthetic unit test, never a fill',contracts=count,legs=legs,
        debit=spend,entry_fee=fee,loss=risk*count,cash_reserved=count*need,
        open_log=open_log,asof=known.isoformat(),ready=ready.isoformat(),fill=now.isoformat(),
        exit_cut=exit_time.isoformat(),hard_cut=hard.isoformat(),dte=dte,
        minutes_to_last_trade=time_left(now,end),hold_minutes=time_left(now,exit_time),mult=mult)


def close_package(pos,quotes,at,ready,assignment=False):
    n=pos['contracts']
    try:
        require(not assignment,'assignment: reserve physical settlement and invalidate')
        require(aware(ready) and aware(at) and
                dt.datetime.fromisoformat(pos['fill'])<ready<=at<=dt.datetime.fromisoformat(pos['hard_cut']),
                'late liquidation')
        cash,size,log,fee=marked(pos['legs'],quotes,at,ready,SPEC[pos['code']][7],'close',pos['mult'])
        require(size>=n,'incomplete exit')
        return dict(state='simulation',at=at.isoformat(),close_log=log,fees=n*(pos['entry_fee']+fee),
                    net=-n*(pos['debit']+cash+pos['entry_fee']+fee))
    except (Rejected,Denied) as exc:
        return dict(state='INVALID' if assignment else 'missing_exit',reason=str(exc),net=None,
                    adverse_bound=-pos['loss'],physical_reserve=pos['cash_reserved'])


def coverage(eligible,entered,exited,systematic=False):
    require(exited<=entered<=eligible and exited>=0,'bad counts')
    if not eligible:
        return 'DATA_BLOCKED'
    return 'INVALID' if systematic is not False or min(entered,exited)/eligible<.95 else 'quotes_only'


def variance_test(code,call_iv,put_iv,prices):
    require(code in ('O30','O120') and len(prices)==21 and
            all(math.isfinite(v) and v>0 for v in (*prices,call_iv,put_iv)),'variance inputs')
    rv=252*st.variance(math.log(b/a) for a,b in zip(prices,prices[1:]))
    excess=((call_iv+put_iv)/2)**2-rv
    return excess>.02 if code=='O30' else excess<-.02


def attribution(net,delta,gamma,theta,vega,ds,days,iv_points,hedge,gap,cost):
    """Aggregate signed dollar Greeks, vega per vol point. Gap disjoint from ds."""
    parts=dict(delta=delta*ds,gamma=.5*gamma*ds**2,theta=theta*days,vega=vega*iv_points,
               hedging=hedge,gap=gap,friction=-cost)
    parts['residual']=net-sum(parts.values())
    return parts


def fixture(code):
    d='2023-03-01' if code in ('O30','O120') else '2023-03-06'
    start=855 if code=='O14' else 600
    now=stamp(d,start+(15 if code in ('O14','O60') else 5))
    exp=dict(O00=d,O03='2023-03-10',O14='2023-03-17',O30='2023-04-06',
             O60='2023-05-05',O120='2023-07-07')[code]
    end=stamp(exp,CAL[exp])
    timing=dict(O00=(0,945),O03=(0,945),O14=(0,900),O30=(4,900),O60=(14,915),O120=(41,900))
    hold,m=timing[code]
    target=stamp(DAYS[IDX[d]+hold],m)
    cut=stamp(exp,900) if code=='O00' else end
    chain=[];quotes={}
    for i,(right,w,k) in enumerate(SPEC[code][6]):
        name=f'SIM/{right}/{k:.2f}/{exp}'
        chain.append(Contract(name,'SIM',right,exp,round(100*k,2),stamp('2023-01-03',600),end,
                              250,DAYS[IDX[d]-1],stamp(d,573)))
        mid=(.45 if w>0 else .65) if code=='O30' else (1.4 if w>0 else .8)
        quotes[name]=Quote(name,now-dt.timedelta(milliseconds=400),now,mid-.01,mid+.01,5,5)
    return dict(code=code,root='SIM',spot=100.,chain=chain,quotes=quotes,known=stamp(d,start),
                ready=stamp(d,start+1)+dt.timedelta(seconds=5),now=now,exit_time=target,
                policy=Controls(can_buy=True,can_write_defined=True,allowed_underlying=True,
                    simultaneous=True,early_assignment_managed=True,earnings_clear=True,
                    dividend_clear=True,safe_window_confirmed=True,expiry_order_ok=True,broker_cut=cut))


def demonstration():
    for code in SPEC:
        inputs=fixture(code)
        p=package(**inputs)
        at=dt.datetime.fromisoformat(p['exit_cut'])
        q={k:replace(v,at=at,received=at) for k,v in inputs['quotes'].items()}
        close=close_package(p,q,at,at-ONE)
        print(json.dumps({**{k:v for k,v in p.items() if k!='legs'},'exit':close,
                          'no_bid':close_package(p,{},at,at-ONE)},sort_keys=True))

if __name__=='__main__':
    demonstration()

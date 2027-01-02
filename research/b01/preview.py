"""Loopback only. All bars invented from a deterministic formula. Temporary home only."""
from __future__ import annotations
from datetime import timedelta
from pathlib import Path
import contextlib, json, math, sqlite3, tempfile
from .calendar_us import DAYS,CAL,IDX,stamp
from . import decisions
from .execution import Book
from .bars import Bar as TradeBar

import live_research as sidecar
import live_space as ls
import live_page
from scanner import Bar

DATE='2023-08-31'

def candles(s):
    offset={'SPY':0,'QQQ':1,'IWM':2}[s]
    p=105.+40*offset
    bars=[]
    for i,d in enumerate(DAYS[IDX[DATE]-18:IDX[DATE]+1]):
        for j,m in enumerate(range(570,CAL[d],5)):
            change=.064*math.sin((j+offset*2)*.53+i)+.040*math.sin(j/4.7+offset)+.045*math.cos(j*2+i)
            if d==DATE:
                change+=.046 if 5<=j<34 or j>58 else -.039
            c=round(p+change,2)
            hi=round(max(c,p)+.035+.032*abs(math.cos(j*.7)),2)
            lo=round(min(c,p)-.05-.032*abs(math.sin(i+j)),2)
            bars.append(Bar(stamp(d,m),p,hi,lo,c,120000+int(85000*math.cos(j/16)**2)))
            p=c
    return bars


def synthetic_feed(data):
    def provide(s,last,now):
        if s!='SPY':
            raise LookupError('no secondary fixture')
        day={b.ts.hour*60+b.ts.minute:TradeBar(b.open,b.high,b.low,b.close,b.volume,1000)
             for b in data[s] if b.ts.date().isoformat()==DATE and b.ts<=last}
        b=day[595]
        frame=dict(cell='S03',source='fixture',gate=True,complete=True,threshold=-.018,
            bar_start=stamp(DATE,595).isoformat(),decision=stamp(DATE,600).isoformat(),
            observed=stamp(DATE,601).isoformat(),rows=[dict(symbol=s,relative=-.041,ref=b.c,vol=b.v)])
        byrole,summary=decisions.compile_frame(frame)
        x=byrole['base'][0]
        note=dict(phase='observation',name='Month-end rebalancing',ready=x['ready'],
              intended=stamp(DATE,605).isoformat(),time_exit=stamp(DATE,945).isoformat(),
              fill=None,price=None,invalidation=None,risk=None,quantity=None,costs=None,
              decision_minute=600,level=b.c,exit_minute=None,entry_minute=None,exit_price=None,
              price_label='Synthetic USD / share',outcome='Unfilled',benchmark='Mechanical last four sessions',
              option=dict(evidence='DATA_BLOCKED',leg='O00 · long call, same-day ATM',
                          premium=None,reason='No verified listing, NBBO or broker cutoff. No leg selected.'))
        if now>=stamp(DATE,960):
            bm=Book('S03',25000).run([DATE],{s:{DATE:day}},{},{DATE:[x]})
            bm.reconcile()
            r=bm.trades[0]
            note.update(phase='resolution',fill=r['entry_proxy'],
                price=r['entry_reference'],invalidation=r['stop'],quantity=r['shares'],
                risk=r['planned_risk'],costs=r['friction'],entry_minute=605,
                exit_minute=int(r['exit_from'][11:13])*60+int(r['exit_from'][14:16]),
                exit_price=r['exit_reference'],exit_from=r['exit_from'],exit_to=r['exit_to'],
                outcome='Simulated '+r['reason']+' exit',net=r['net'],
                benchmark='Mechanical last four sessions · identical on this fixture')
        return frame,note
    return provide


def preview_space(home,enable=True,fault=False):
    allbars={s:candles(s) for s in ls.SYMBOLS}
    at=[stamp(DATE,601)]
    def bars(s):
        return [b for b in allbars[s] if b.ts+timedelta(minutes=5)<=at[0]],[]
    def failed(*args):
        raise OSError('synthetic interruption')
    lab=sidecar.Recorder(home,failed if fault else synthetic_feed(allbars),fixture=True) if enable else None
    space=ls.Space(str(Path(home)/'scanner-fixture'),lambda:at[0],bars,
                   lambda tickers:{},lambda:(at[0].isoformat(),16.25))
    space.research = lab
    space.minute_bars_from=None
    for m in (601,961):
        at[0]=stamp(DATE,m)
        output=space.tick(list(ls.SYMBOLS))
        if output['scan']['errors']:
            raise RuntimeError(output['scan']['errors'])
        if lab:
            lab.flush()
    return space


def snapshot(space):
    lab=space.research
    report=json.loads(lab.snapshot.read_text())
    with contextlib.closing(sqlite3.connect(f'file:{lab.db}?mode=ro',uri=True)) as db:
        events=[json.loads(r[0]) for r in db.execute('select body from observations order by seq')]
    return dict(snapshot=report,events=events,chart_date=space.charts['SPY']['date'],
                snapshot_readonly=lab.snapshot.stat().st_mode&0o777==0o444)


def main():
    import argparse
    ap=argparse.ArgumentParser()
    ap.add_argument('--port',type=int,default=18746)
    ap.add_argument('--trace',action='store_true')
    ap.add_argument('--fault',action='store_true')
    args=ap.parse_args()
    with tempfile.TemporaryDirectory(prefix='submoa-synthetic-') as temp:
        space=preview_space(temp,True,args.fault)
        try:
            if args.trace:
                print(json.dumps(snapshot(space),sort_keys=True,indent=2))
                return
            # A display-only idle notice. No insider read or scheduler.
            assert not Path(space.insider).exists()
            ls.write_json(space.insider_page, {
                'idle': 'Insider ledger not loaded in the offline fixture.'})
            server=live_page.serve(space,args.port)
            print(f'Fixture only: http://127.0.0.1:{server.server_address[1]}/',flush=True)
            try:
                import threading
                threading.Event().wait()
            except KeyboardInterrupt:
                pass
            finally:
                server.shutdown()
                server.server_close()
        finally:
            space.research.finish()


if __name__=='__main__':
    main()

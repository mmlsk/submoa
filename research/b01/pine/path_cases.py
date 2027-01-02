"""Path QA, not a search. Synthetic fills only."""
import json
import sys
from math import floor
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[3]))
from research.b01.calendar_us import TEST, CAL, stamp
from research.b01.decisions import gradual
from research.b01.bars import Bar


def synthetic(days):
    tape = {}
    for i, d in enumerate(days):
        tape[d] = {}
        for j, m in enumerate(range(570, CAL[d], 15)):
            slope = .13 * min(i, 108) - .22 * max(0, min(i, 156) - 108) + .17 * max(0, i - 156)
            p = round(96 + slope + (i % 6) * .036 + (j % 4) * .03, 2)
            o, c = p, round(p + (.01 if j % 2 else -.02), 2)
            h, l = round(p + .09, 2), round(p - .11, 2)
            if (i, m) in ((65, 615), (203, 630)):
                l = round(l - 7, 2)  # same-bar protection, then an ordinary held stop
            if (i, m) == (84, 570):
                o = l = round(o - 8, 2)  # gap through an already resting stop
            vol = 1000 if i == 97 and m == 585 else 90000
            tape[d][m] = Bar(o, h, l, c, vol, 100)
    return 'SIM', tape


def reference():
    kind = 'synthetic'
    days = [d for d in TEST if d.startswith('2023')]
    s, tape = synthetic(days)
    bars, expected, trades, active, prev, atr = [], [], [], None, None, None
    for i, d in enumerate(days):
        for m in range(570, CAL[d], 15):
            b = tape[d][m]
            ts = int(stamp(d, m).timestamp() * 1000)
            bars.append(dict(openTime=ts, closeTime=ts+900000, open=b.o,
                             high=b.h, low=b.l, close=b.c, volume=b.v))
            k = len(bars) - 1
            movement = max(b.h, prev if prev is not None else b.h) - min(b.l, prev if prev is not None else b.l)
            atr = movement if atr is None else atr + (movement-atr)/14
            prev = b.c
            state = dict(raw=0, submit=0, timed=0, atr=atr, ret=None, bal=None, ticks=None, stop=None)
            if i >= 65 and (i-65) % 16 == 0 and i+15 < len(days) and m == 585:
                ret, bal = gradual(s, tape, days[i-62:i-1], {})
                state.update(raw=int(ret > 0), ret=ret, bal=bal)
                ticks = floor(.045*b.c/.01+.5000000001)
                if ret > 0 and 5 <= b.c <= 180 and b.v >= 5000:

                    assert active is None
                    active = dict(signal=k, entry=k+2, ticks=ticks, cut=i+14)
            if active:
                if k == active['entry']-1:
                    state.update(submit=1, ticks=active['ticks'])
                if k == active['entry']:
                    active['price'] = round(b.o+.06, 2)
                    active['stop'] = round(active['price']-.01*active['ticks'], 2)
                if k >= active['entry']:
                    level = active['stop']
                    reason, px = None, None
                    if b.o <= level:
                        reason, px = 'gap', b.o
                    elif i == active['cut'] and m == CAL[d]-45:
                        reason, px = 'time', b.o
                    elif b.l <= level:
                        reason, px = 'entry_stop' if k == active['entry'] else 'stop', level
                    if reason:
                        active.update(exit=k, why=reason, sale=round(px-.06, 2))
                        trades.append(active)
                        active = None
                    else:
                        state.update(stop=level, timed=int(i == active['cut'] and m == CAL[d]-60))
            expected.append(state)
    assert active is None
    return dict(kind=kind, ticker=s, sessions=len(days), bars=bars, expected=expected, trades=trades)


if __name__ == '__main__':
    if sys.argv[1:]:
        raise SystemExit('Synthetic fixtures only')
    print(json.dumps(reference(), allow_nan=False))

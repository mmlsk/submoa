"""In-memory bar type and validation. No file discovery or provider."""
import datetime as dt
import math
from typing import NamedTuple

from .calendar_us import CAL
from .fence import Denied, NY, permit


class Bar(NamedTuple):
    o:float
    h:float
    l:float
    c:float
    v:int
    n:int


def book(rows,part,minutes=0,utc_start=None):
    """Do not repair duplicates. An invalid trade print has no executable price."""
    lo,hi,purpose=part
    permit(lo,hi,purpose)
    out={}
    last=None
    invalid=0
    for row in rows:
        at=dt.datetime.fromisoformat(row['t'])
        if at.utcoffset() is None or (last and last>=at):
            raise Denied('naive, duplicate or unordered stamp')
        if utc_start is not None and at.astimezone(dt.UTC).date().isoformat()<utc_start:
            raise Denied('bar before UTC partition')
        last=at
        at=at.astimezone(NY)
        d=at.date().isoformat()
        if not lo<=d<=hi:
            raise Denied('bar outside authorized file partition')
        m=at.hour*60+at.minute
        if d not in CAL:
            if not minutes or 570<=m<960:
                raise Denied('unexpected session')
            continue
        if minutes and not 570<=m<CAL[d]:
            continue
        if at.second or at.microsecond or (minutes and (m-570)%minutes) or (not minutes and m):
            raise Denied('misaligned clock')
        b=Bar(*(row[k] for k in ('o','h','l','c','v','n')))
        if not (all(math.isfinite(x) and x>0 for x in b) and
                b.l<=min(b.o,b.c)<=max(b.o,b.c)<=b.h):
            invalid+=1
            continue
        out.setdefault(d,{})[m]=b
    return out,invalid

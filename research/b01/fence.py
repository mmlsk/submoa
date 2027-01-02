"""Study perimeter. No data reader, order client or implicit fallback here."""
import datetime as dt
import hashlib
import json
import os
import re
from pathlib import Path
from zoneinfo import ZoneInfo

NY = ZoneInfo('America/New_York')
DEV = ('2016-02-01', '2023-12-29')
A = ('2024-02-05', '2025-05-30')
PURPOSES = frozenset(('bars', 'cash', 'benchmark', 'quote', 'action', 'labels',
                     'warmup', 'listing', 'fill', 'calendar', 'decision', 'event'))


class Denied(PermissionError):
    pass


def day(value):
    if isinstance(value, dt.datetime):
        if value.utcoffset() is None:
            raise Denied('timezone required')
        value = value.astimezone(NY).date()
    if isinstance(value, dt.date):
        return value.isoformat()
    if not isinstance(value, str) or not re.fullmatch(r'\d{4}-\d{2}-\d{2}', value):
        raise Denied('explicit ISO US session dates required')
    try:
        return dt.date.fromisoformat(value).isoformat()
    except ValueError as exc:
        raise Denied('invalid date') from exc


def permit(start=None, end=None, purpose=None):
    """All production callers are DEV-only. No string or config can turn on A."""
    lo, hi = day(start), day(end)
    if purpose not in PURPOSES or not (DEV[0] <= lo <= hi <= DEV[1]):
        raise Denied('outside DEV or not on purpose list')
    return lo, hi


def position(opened, closed, fold_end):
    lo, hi = permit(opened, closed, 'fill')
    if hi > day(fold_end) or lo[:4] != hi[:4]:
        raise Denied('label or exposure crosses partition')
    return lo, hi


def file_in(root, name, allowed, start, end, purpose):
    """Check named origin, *before* opening even for a checksum. No glob or symlink."""
    lo, hi = permit(start, end, purpose)
    root = Path(root)
    if root.absolute() != root.resolve() or name not in allowed:
        raise Denied('unregistered origin')
    if allowed[name] != (lo, hi, purpose):
        raise Denied('partition not as registered')
    f = root / name
    if ('submoa-history' in f.parts or '..' in f.parts or not f.is_relative_to(root)
            or f.absolute() != f.resolve() or not f.is_file() or f.stat().st_nlink != 1):
        raise Denied('unsafe path')
    return f


def sha(f):
    with Path(f).open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def digest(obj):
    return hashlib.sha256(json.dumps(obj,sort_keys=True,allow_nan=False,
                                    separators=(',', ':')).encode()).hexdigest()


def _once(path, obj):
    with open(path, 'x', encoding='utf8') as f:
        f.write(json.dumps(obj, sort_keys=True, allow_nan=False) + '\n')
        f.flush()
        os.fsync(f.fileno())
    fd = os.open(Path(path).parent, os.O_RDONLY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def choose(rows):
    eligible = [x for x in rows if x.get('status') == 'DEV_ONLY' and x.get('intact')
                and x.get('gates') and all(v is True for v in x['gates'].values())]
    return min(eligible, key=lambda x:(-x['lower'],x['turnover'],x['id']), default=None)


def issue(directory, rows, hashes):
    """One local selection. No production reader for A is installed unless justified."""
    winner = choose(rows)
    if not winner or set(hashes) != {'code','definition','data','protocol'} or not all(
            re.fullmatch('[a-f0-9]{64}', x) for x in hashes.values()):
        raise Denied('no intact winner / binding')
    ticket = dict(winner=winner['id'], hashes=hashes, dates=list(A), batch=digest(rows))
    _once(Path(directory)/'A.ticket', ticket)
    return ticket


def consume(directory, ticket, hashes, evaluator):
    """O_EXCL before callback. A failed callback still burns the one look."""
    p = Path(directory)
    if (json.loads((p/'A.ticket').read_text()) != ticket or ticket['hashes'] != hashes
            or ticket['dates'] != list(A)):
        raise Denied('invalid ticket or binding')
    _once(p/'A.spent', dict(ticket=digest(ticket), when=dt.datetime.now(dt.UTC).isoformat()))
    return evaluator(*A)

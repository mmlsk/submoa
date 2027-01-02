"""Read-only chart exports for the live space. No orders or signal logic.

The timeframe is always explicit. Only the 5-minute scanner has a score
and a hypothetical plan. Module brackets come from fires, never from a
price or a threshold in the browser. The quote sampler is separate from
both: it cannot contribute a bar to any scan.
"""
import math
import os
import threading
from datetime import datetime, timedelta

import live_forward as lf
import live_paper
import live_rule
import scanner

OPEN = 9 * 60 + 30
POLL = 10
FRESH = 30
REFERENCE = ("orb_high", "orb_low", "pdh", "pdl")
COMPONENTS = tuple(scanner.COMPONENT_MAX)


def minute(at):
    return at.hour * 60 + at.minute


def regular(at):
    # live_forward.market_open() includes extra post-close time for
    # closing positions. The chart must stop showing quotes at the bell.
    local = at.astimezone(lf.ET)
    return (lf._is_session_day(local.date())
            and OPEN <= minute(local) < lf.session_close_minutes(local.date()))


def momentum(closes):
    return {"ema9": scanner.ema_series(closes, 9),
            "ema20": scanner.ema_series(closes, 20),
            "rsi": scanner.rsi_series(closes),
            "macd_hist": scanner.macd_hist_series(closes)}


def frame(bars, minutes, entries=(), geometry=None):
    """One confirmed session. Aligned columns have one item per actual
    bar, not one per clock slot. Never interpolate over missing bars.
    Study warm-up uses prior sessions, but those sessions aren't served.
    """
    last = bars[-1].ts
    day = last.date()
    first = next(i for i, b in enumerate(bars) if b.ts.date() == day)
    opened = last.replace(hour=9, minute=30, second=0, microsecond=0)
    scored = {e["ts"]: e for e in entries}
    closes = [b.close for b in bars]
    vwap, upper, lower = scanner.vwap_series(bars)
    columns = {**momentum(closes), "vwap_upper": upper, "vwap_lower": lower,
               "atr": scanner.atr_series(bars),
               "htf_15m": scanner.htf_bias_series(bars, 15),
               "htf_1h": scanner.htf_bias_series(bars, 60)}
    rows, levels, studies, zones = [], {}, [], {}
    for i in range(first, len(bars)):
        b = bars[i]
        ts = b.ts.isoformat()
        entry = scored.get(ts, {})
        levels = entry.get("levels") or levels
        signal = entry if minutes == 5 else {}
        rows.append([minute(b.ts), *(round(v, 4) for v in (
            b.open, b.high, b.low, b.close, vwap[i])),
            signal.get("call_score"), signal.get("put_score"), entry.get("gate")])
        item = {key: round(series[i], 6) for key, series in columns.items()}
        if i < 14:
            item["rsi"] = None
        item["volume"] = b.volume if math.isfinite(b.volume) else None
        # These prices are fixed within the session once known. Keep
        # them on a later gated bar, never before their first observation.
        for key in (*REFERENCE, "open_price", "prior_open_price"):
            if key in levels:
                item[key] = levels[key]
        if i >= 20:
            item["efficiency_ratio"] = round(scanner.efficiency_ratio(closes, i), 4)
        if columns["atr"][i] > 0:
            item["vwap_dist_atr"] = round(abs(b.close - vwap[i]) / columns["atr"][i], 4)
        if entry.get("evaluated"):
            # The exact stored reading wins, including its precision.
            item.update(entry.get("detail", {}))
            item.update(entry.get("levels", {}))
            if minutes == 5:
                item["plan"] = entry.get("plan")
                item["edge"] = entry.get("edge")
            for side in ("call", "put"):
                parts = entry.get(side + "_components", {})
                item[side] = [parts.get(k) for k in COMPONENTS]
        # Each zone is stored once, with the first/last *visible* bar.
        # A pre-session zone may extend in from the left, not from a
        # future bar. A zone never starts two bars before confirmation.
        shape = (geometry or {}).get(ts)
        if shape:
            item["swing_high"], item["swing_low"] = shape["high"], shape["low"]
            for kind, top, bottom, born in shape["zones"]:
                zone = zones.setdefault((kind, born), {
                    "kind": kind, "top": top, "bottom": bottom, "born": born,
                    "first": minute(b.ts)})
                zone["last"] = minute(b.ts)
        studies.append(item)
    return {"date": day.isoformat(), "opens_at": opened.isoformat(),
            "minutes": minutes, "slots": (lf.session_close_minutes(day) - OPEN) // minutes,
            "previous_close": closes[first - 1] if first else None,
            "levels": {k: levels.get(k) for k in REFERENCE},
            "bars": rows, "studies": studies, "zones": list(zones.values()),
            "components": list(COMPONENTS) if scored else [],
            "maxima": scanner.COMPONENT_MAX if scored else {}}


def signals(path, symbol, day):
    """The entire plotted session, not just the last 30 across all ETFs."""
    return live_rule._read(path, """
        SELECT id, signal_ts, direction, score, entry, stop, tp1, tp2, tp3,
               status, outcome_ts, recorded_at
        FROM signals WHERE mode='forward' AND symbol=?
        AND signal_ts>=? AND signal_ts<? ORDER BY signal_ts,id
    """, (symbol, day, day + "Z"))


def setups(path, symbol, chart):
    """Keep late and no-entry rows labelled. 'through' is not the
    barrier time: reconstruct its coordinate from the stored bar count
    and the actual available slots, not clock arithmetic over gaps.
    """
    day = chart["date"]
    events = live_rule._read(path, """
        SELECT id,module,timeframe,signal_ts,recorded_at,direction,late,
               status,entry,stop,target,barrier,bars_held,through
        FROM fires WHERE symbol=? AND signal_ts>=? AND signal_ts<?
        ORDER BY signal_ts,id
    """, (symbol, day, day + "Z"))
    frames = {5: chart, **{int(k): v for k, v in chart["frames"].items()}}
    for event in events:
        length = event["timeframe"]
        view = frames.get(length)
        if not view or event["entry"] is None:
            continue
        start = minute(datetime.fromisoformat(event["signal_ts"])) + length
        seen = [bar[0] for bar in view["bars"] if bar[0] >= start]
        event["entry_minute"] = start
        count = event["bars_held"]
        if count and len(seen) >= count and seen[0] == start and (
                not event["through"] or seen[count - 1] <= minute(
                    datetime.fromisoformat(event["through"]))):
            event["exit_minute"] = seen[count - 1] + length
    return events


def basis(bars):
    """An immutable, in-memory input for the optional midpoint preview."""
    return bars[-1].ts, tuple(bar.close for bar in bars)


def preview(base, at, mid, minutes):
    """Indicative only: one fresh midpoint after an adjacent closed bar.
    Do not invent highs, lows or volume. Never fill gaps or carry across
    sessions, and never call scan() or any trading code here.
    """
    end, closes = base
    age = (at - end).total_seconds()
    if (not minutes * 60 <= age < 2 * minutes * 60
            or end.date() != at.astimezone(lf.ET).date() or len(closes) < 26):
        return None
    return {"after": end.isoformat(), **{
        k: round(v[-1], 6) for k, v in momentum([*closes, mid]).items()}}


class QuoteTape:
    """A single short-lived public ETF request shared by all page tabs.

    The browser cannot supply symbols, a URL or an account. The request
    only runs in an HTTP worker, on demand during regular hours. No data
    from this cache can be used to open or close a position.
    """

    def __init__(self, space, fetch=None):
        self.space = space
        self.fetch = fetch or live_paper.fetch_quotes
        self.lock = threading.Lock()
        self.until, self.latest = None, {}

    def _paused(self, now):
        if not os.path.isfile(self.space.paper):
            return False
        rows = live_rule._read(self.space.paper,
                               "SELECT value FROM meta WHERE key='pause_until'")
        return bool(rows and now < datetime.fromisoformat(rows[0]["value"]))

    def read(self):
        # A fixture must never trigger the public quote client, even if
        # the optional research page failed to initialize.
        lab = getattr(self.space, "research", None)
        if getattr(lab, "fixture_preview", False) is True:
            return lab.read()
        with self.lock:
            now = self.space.clock()
            if not regular(now):
                self.latest, self.until = {}, None
                return {"state": "closed", "quotes": {}}
            if self.until and now < self.until:
                # A nearly stale quote can expire before the next poll.
                return {**self.latest, "quotes": {
                    key: value for key, value in self.latest["quotes"].items()
                    if 0 <= (now - datetime.fromisoformat(value["at"])
                             ).total_seconds() <= FRESH}}
            status, quotes = "available", {}
            try:
                if self._paused(now):
                    status = "paused"
                else:
                    raw = self.fetch([f"{s}.US" for s in live_paper.SYMBOLS],
                                     timeout=4)
                    now = self.space.clock()
                    for symbol in live_paper.SYMBOLS:
                        try:
                            q = self._item(symbol, raw.get(f"{symbol}.US"), now)
                            if q:
                                quotes[symbol] = q
                        except (ValueError, KeyError, TypeError, OverflowError):
                            continue
            except Exception as exc:
                # No provider response or URL belongs in a page error.
                status = "paused" if getattr(exc, "code", None) in (403, 429) else "unavailable"
            wait = 60 * live_paper.PAUSE_MINUTES if status == "paused" else POLL
            self.until = now + timedelta(seconds=wait)
            self.latest = {"state": status, "as_of": now.isoformat(),
                           "max_age_s": FRESH, "quotes": quotes}
            return self.latest

    def _item(self, symbol, raw, now):
        if not isinstance(raw, dict):
            return None
        quote = live_paper.parse_quote(raw, now)
        if not quote or not quote["at"] or not live_paper._usable(quote):
            return None
        at = quote["at"].astimezone(lf.ET)
        if not 0 <= quote["age"] <= FRESH or not regular(at) or not regular(now):
            return None
        mid = live_paper._mid(quote)
        if not math.isfinite(mid):
            return None
        out = {"at": at.isoformat(), "mid": mid, "bid": quote["bid"],
               "ask": quote["ask"], "preview": {}}
        for minutes, base in self.space.chart_basis.get(symbol, {}).items():
            values = preview(base, at, mid, minutes)
            if values:
                out["preview"][str(minutes)] = values
        return out

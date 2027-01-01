"""Daily bars for the insider-buying rule, from Yahoo or Alpaca.

Each bar holds raw prices and volume as traded that day, plus
factor = adjusted close / raw close. Thresholds (close >= 5 USD, dollar
volume) use the raw prices; returns use raw price times factor. A
later dividend or split changes the factor of earlier bars, so every
pass keeps what it was given (the ledger stores the provider and the
pass). Symbols use the SEC/Yahoo form with a dash (BRK-B).

Yahoo is the default. Alpaca is used when ALPACA_KEY and ALPACA_SECRET
are in the environment; the keys are sent as headers and never printed
or stored. ALPACA_FEED (default sip) picks the feed.

What the sources cannot do:
- Yahoo (v8 chart, unofficial, no key): names that were delisted or
  renamed are gone (404 or empty); only one symbol per request; the
  quote prices are split-adjusted, so raw prices are rebuilt here by
  undoing the split events, which is exact only if Yahoo lists every
  split; adjusted close covers splits and cash dividends, not
  spin-offs. It answers 429 when pressed; then the pass stops.
- Alpaca: history from 2016; free and paper accounts may read only
  the IEX feed for recent data (a few per cent of volume, so volume
  and some prices differ from the consolidated tape) and SIP only
  when older than 15 minutes; adjustment "all" also applies spin-offs
  and its corporate-action data can lag a day. Renamed symbols are
  found only under the name of the request date.
- Both return a provisional bar for a day still trading (Yahoo also
  revises it for a while after the close), so a bar for today is kept
  only from FINAL_AFTER (16:20 ET; early closes are earlier, so this
  is safe) and never for a later day. Neither is a record of the
  tape: both revise.
- Yahoo's response lists only the splits inside the window, so raw
  prices are exact only when the window ends at the latest session;
  a split after `last` stays folded into the bars.
- Factors are provider-specific (Alpaca "all" includes spin-offs,
  Yahoo does not): one trade's return must use one provider.
- 5xx and other errors are recorded per symbol, without retry; the
  next scheduled pass asks again.

Any request touching the sealed research period raises ValueError.
"""
import json
import math
import os
import urllib.error
import urllib.parse
import urllib.request
from collections import namedtuple
from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo

Bar = namedtuple("Bar", "day open high low close volume factor")
SEALED = (date(2025, 6, 2), date(2026, 9, 30))
ET = ZoneInfo("America/New_York")
YAHOO = ("https://query1.finance.yahoo.com/v8/finance/chart/{}?"
         "period1={}&period2={}&interval=1d&events=div%2Csplits"
         "&includeAdjustedClose=true")
ALPACA = "https://data.alpaca.markets/v2/stocks/bars?"
BROWSER = {"User-Agent": "Mozilla/5.0"}
PER_REQUEST = 50           # Alpaca symbols in one request
FINAL_AFTER = (16, 20)     # ET: a day's bar counts from this time


class Paused(Exception):
    """The provider said 429; stop this pass (repo rule 7)."""


def guard(first, last):
    """Raise if [first, last] touches the sealed period."""
    if first > last:
        raise ValueError("first day after last day")
    if first <= SEALED[1] and last >= SEALED[0]:
        raise ValueError("request %s..%s touches the sealed period "
                         "%s..%s" % (first, last, *SEALED))


def _get(url, headers=None, timeout=30):
    """Bytes at a URL; HTTP errors raise urllib.error.HTTPError."""
    request = urllib.request.Request(url, headers=headers or {})
    with urllib.request.urlopen(request, timeout=timeout) as response:
        return response.read()


def _epoch(day, hour):
    moment = datetime(day.year, day.month, day.day, hour, tzinfo=ET)
    return int(moment.timestamp())


def yahoo_url(symbol, first, last):
    """The chart request: 04:00 ET on the first day to 20:00 on the last."""
    return YAHOO.format(urllib.parse.quote(symbol), _epoch(first, 4),
                        _epoch(last, 20))


def _day(seconds):
    return datetime.fromtimestamp(seconds, timezone.utc).astimezone(ET)


def yahoo_bars(body, first, last):
    """Bars from one chart response, with splits undone."""
    chart = json.loads(body)["chart"]
    if chart.get("error"):
        raise LookupError(str(chart["error"].get("description")
                              or chart["error"])[:200])
    result = (chart.get("result") or [None])[0]
    if not result or not result.get("timestamp"):
        return []
    quote = result["indicators"]["quote"][0]
    adjusted = ((result["indicators"].get("adjclose") or [{}])[0]
                .get("adjclose"))
    if adjusted is None:
        raise LookupError("no adjusted close")
    splits = [(_day(s["date"]).date(), s["numerator"] / s["denominator"])
              for s in (result.get("events") or {})
              .get("splits", {}).values()]
    bars = []
    for i, stamp in enumerate(result["timestamp"]):
        day = _day(stamp).date()
        values = [quote[k][i] for k in ("open", "high", "low", "close")]
        if not first <= day <= last or None in values or not adjusted[i]:
            continue
        ratio = math.prod(r for d, r in splits if d > day)
        volume = quote["volume"][i] or 0
        o, h, low, c = (v * ratio for v in values)
        bars.append(Bar(day, o, h, low, c, round(volume / ratio),
                        adjusted[i] / c))
    return bars


def _yahoo(symbols, first, last, get):
    bars, errors = {}, {}
    for n, symbol in enumerate(symbols):
        try:
            body = get(yahoo_url(symbol, first, last), BROWSER)
            bars[symbol] = yahoo_bars(body, first, last)
            if not bars[symbol]:
                errors[symbol] = "no bars"
        except urllib.error.HTTPError as exc:
            exc.close()
            if exc.code == 429:
                for rest in symbols[n:]:
                    errors[rest] = "not asked: Yahoo said 429"
                return bars, errors, True
            errors[symbol] = "HTTP %s" % exc.code
        except Exception as exc:   # one failure never ends a pass
            errors[symbol] = "%s: %s" % (type(exc).__name__,
                                         str(exc)[:200])
    return bars, errors, False


def alpaca_symbol(symbol):
    """BRK-B -> BRK.B, Alpaca's form."""
    return symbol.replace("-", ".")


def alpaca_url(symbols, first, last, adjustment, feed, token=None):
    query = {"symbols": ",".join(alpaca_symbol(s) for s in symbols),
             "timeframe": "1Day", "start": first.isoformat(),
             "end": last.isoformat(), "adjustment": adjustment,
             "feed": feed, "limit": 10000}
    if token:
        query["page_token"] = token
    return ALPACA + urllib.parse.urlencode(query)


def alpaca_pages(get, symbols, first, last, adjustment, env):
    """symbol (Alpaca form) -> {day: bar dict}, following page tokens."""
    headers = {"APCA-API-KEY-ID": env["ALPACA_KEY"],
               "APCA-API-SECRET-KEY": env["ALPACA_SECRET"]}
    feed = env.get("ALPACA_FEED", "sip")
    found, token = {}, None
    for _ in range(1000):
        page = json.loads(get(alpaca_url(symbols, first, last, adjustment,
                                         feed, token), headers))
        for symbol, rows in (page.get("bars") or {}).items():
            for row in rows:
                day = datetime.fromisoformat(
                    row["t"].replace("Z", "+00:00")).astimezone(ET).date()
                found.setdefault(symbol, {})[day] = row
        token = page.get("next_page_token")
        if not token:
            return found
    raise RuntimeError("Alpaca pages did not end")


def _alpaca(symbols, first, last, get, env):
    bars, errors = {}, {}
    for n in range(0, len(symbols), PER_REQUEST):
        chunk = symbols[n:n + PER_REQUEST]
        try:
            raw = alpaca_pages(get, chunk, first, last, "raw", env)
            adj = alpaca_pages(get, chunk, first, last, "all", env)
        except urllib.error.HTTPError as exc:
            exc.close()
            text = "HTTP %s" % exc.code
            if exc.code == 429:
                for rest in symbols[n:]:
                    errors[rest] = "not asked: Alpaca said 429"
                return bars, errors, True
            for symbol in chunk:
                errors[symbol] = text
            continue
        except Exception as exc:
            for symbol in chunk:
                errors[symbol] = "%s: %s" % (type(exc).__name__,
                                             str(exc)[:200])
            continue
        for symbol in chunk:
            days = raw.get(alpaca_symbol(symbol), {})
            same = adj.get(alpaca_symbol(symbol), {})
            series = [Bar(d, r["o"], r["h"], r["l"], r["c"], r["v"],
                          same[d]["c"] / r["c"])
                      for d, r in sorted(days.items())
                      if first <= d <= last and d in same and r["c"]]
            bars[symbol] = series
            if not series:
                errors[symbol] = "no bars"
    return bars, errors, False


def provider(env=os.environ):
    """alpaca when both keys are set, else yahoo."""
    if env.get("ALPACA_KEY") and env.get("ALPACA_SECRET"):
        return "alpaca"
    return "yahoo"


def final(day, now):
    """True when the bar of day can no longer be provisional."""
    now = now.astimezone(ET)
    if day != now.date():
        return day < now.date()
    return (now.hour, now.minute) >= FINAL_AFTER


def daily(symbols, first, last, get=None, env=os.environ, now=None):
    """Daily bars for symbols over first..last (dates, inclusive).

    Returns {"source", "bars", "errors", "paused"}; paused is True when
    the provider said 429 and the rest was not asked. Bars of days not
    yet over at now (default: the clock) are dropped.
    """
    guard(first, last)
    now = now or datetime.now(ET)
    symbols = list(dict.fromkeys(symbols))
    source = provider(env)
    if source == "alpaca":
        bars, errors, paused = _alpaca(symbols, first, last,
                                       get or _get, env)
    else:
        bars, errors, paused = _yahoo(symbols, first, last, get or _get)
    bars = {s: [b for b in series if final(b.day, now)]
            for s, series in bars.items()}
    return {"source": source, "bars": bars, "errors": errors,
            "paused": paused}

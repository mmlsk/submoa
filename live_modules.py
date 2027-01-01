"""The live side of the module ledger. Records only.

After a scan the live space hands over the 5-minute bars it fetched. From
them come the 15-minute bars, and each ETF is read beside the others.
1-minute bars are the one thing fetched here, and only with
MINUTE_BARS=on: one more Yahoo request for each ETF and scan. If Yahoo
refuses, the 1-minute ledger waits an hour and the scan itself is not
slowed or paused.

Because the scan runs once every five minutes, only the newest 1-minute
bar is seen in time. The four before it are recorded late and left out
of the figures, so live 1-minute figures grow from one bar in five.
"""
import json
import os
import urllib.request
from datetime import datetime, timedelta, timezone

import context
import live_forward as lf
import module_ledger
from scanner import Bar, valid_bar

MINUTE_RANGE = "5d"             # the session and the four before it
PAUSE = timedelta(hours=1)      # after Yahoo refuses the 1-minute bars
URL = ("https://query1.finance.yahoo.com/v8/finance/chart/{}"
       "?interval=1m&range=" + MINUTE_RANGE + "&includePrePost=false")


def minute_bars(symbol, timeout=20, now=None):
    """Completed regular-session 1-minute bars, oldest first."""
    ask = urllib.request.Request(URL.format(symbol),
                                 headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(ask, timeout=timeout) as response:
        data = json.load(response)
    result = (data.get("chart", {}).get("result") or [None])[0]
    if not result or not result.get("timestamp"):
        raise ValueError(f"{symbol}: empty Yahoo response")
    quote = result["indicators"]["quote"][0]
    now, bars = now or datetime.now(timezone.utc), []
    for i, stamp in enumerate(result["timestamp"]):
        prices = [quote[name][i] for name in ("open", "high", "low", "close")]
        if None in prices or not valid_bar(*map(float, prices)):
            continue
        start = datetime.fromtimestamp(stamp, timezone.utc)
        if start + timedelta(minutes=1) > now:
            continue                            # still forming
        bar = Bar(start.astimezone(lf.ET), *map(float, prices),
                  float(quote["volume"][i] or 0))
        if lf._is_regular(bar):
            bars.append(bar)
    return sorted(bars, key=lambda bar: bar.ts)


def wanted():
    """Is the 1-minute ledger switched on? Only with MINUTE_BARS=on."""
    return os.environ.get("MINUTE_BARS", "").strip().lower() == "on"


def run(path, seen, now, software, minute_bars_from=minute_bars,
        paused_until=None, *, frames_out=None):
    """One module pass for every ETF of this scan: {symbol: 5-minute bars}.

    Returns ({symbol: what run_pass told}, when 1-minute bars may be
    asked for again). One ETF failing leaves the others.
    """
    told = {}
    for symbol, five in seen.items():
        frames = {5: five, 15: context.wider(five, 15)}
        studies = {} if frames_out is not None else None
        fault = None
        if minute_bars_from and wanted() and not (
                paused_until and now < paused_until):
            try:
                frames[1] = minute_bars_from(symbol)
            except Exception as exc:
                fault = f"{type(exc).__name__}: {exc}"
                if getattr(exc, "code", None) == 429:
                    paused_until = now + PAUSE
        try:
            told[symbol] = module_ledger.run_pass(
                path, symbol, frames, now, software,
                [bars for other, bars in seen.items() if other != symbol],
                studies_out=studies)
        except Exception as exc:
            told[symbol] = {"new": 0, "closed": 0, "errors": {
                "all": f"{type(exc).__name__}: {exc}"}}
        if fault:
            told[symbol]["errors"][1] = fault
        if frames_out is not None:
            frames_out[symbol] = {k: (bars, studies.get(k, {}))
                                  for k, bars in frames.items() if k != 5}
    return told, paused_until

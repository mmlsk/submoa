"""Third-party cross-checks of the SEC insider-purchase path.

Each source here is used only to find Form 4 purchases the SEC path
may have missed. Its values are never stored as signal values: a
difference goes to source_checks and makes the caller fetch the SEC
document (spec decision 2.1).

candidates(name, day) gives one dict per purchase filed on day:
{"source", "symbol", "filed" (ISO date), "owner", "role", "usd",
"url", "issuer_cik"}, or None when the source cannot answer.
compare() matches on the filing date and the issuer CIK when both sides
carry one, otherwise on normalise()d symbols. check() runs one source
for a day and never raises. For execbuys, check() first ignores rows
of ten-percent owners only and rows under MIN_USD unless the owner's
rows for that issuer and day reach it (counted in "ignored"), and
lists the signals ExecBuys does not carry as "not_confirmed" (filed,
symbol, issuer_cik): not shown by the outside list as open-market.

What the sources cannot do (see insider/SOURCES.md):
- execbuys needs no key but holds only the last 90 days, built once a
  day after the SEC daily index (about 22:00 ET); it covers open-market
  purchases (code P) only. Licence CC BY 4.0: any page or file that
  shows ExecBuys rows (source_checks included) must credit
  "ExecBuys.com" with a link to https://execbuys.com/datasets/.
- finnhub is per symbol (FINNHUB_KEY), so it can confirm that a signal
  exists or not; it cannot find a name outside the list it is given.
  Its from/to filter is the trade date, so LOOKBACK days are asked for
  and the filing date is matched here.
- fmp (FMP_KEY) on the free plan gives only the latest 100 filings, so
  it answers for the current day only.
- secapi (SECAPI_KEY) is market-wide by filing date; the free key is
  100 calls in total.
- Keys go in headers, never in a URL. A 429 pauses the source for the
  rest of the pass. Days inside the sealed research period are refused.
"""
import json
import os
import time
import urllib.error
import urllib.request
from datetime import date, timedelta

SEALED = (date(2025, 6, 2), date(2026, 9, 30))
MIN_USD = 100_000
LOOKBACK = 45                   # days from a trade to a late filing
EXECBUYS = "https://execbuys.com/data/execbuys_open_market_90d.json"
FINNHUB = ("https://finnhub.io/api/v1/stock/insider-transactions"
           "?symbol={}&from={}&to={}")
FMP = ("https://financialmodelingprep.com/stable/insider-trading/latest"
       "?page=0&limit=100")
SECAPI = "https://api.sec-api.io/insider-trading"


class Paused(Exception):
    """The source answered 429; skip it for the rest of the pass."""


def _get(url, headers=None, data=None, timeout=30):
    """Bytes at a URL; HTTP errors raise urllib.error.HTTPError."""
    request = urllib.request.Request(url, data=data, headers=headers or {})
    with urllib.request.urlopen(request, timeout=timeout) as response:
        return response.read()


def _agent(env):
    """A polite User-Agent with the operator's contact when known."""
    contact = env.get("SEC_CONTACT", "").strip()
    return "submoa-insider-check " + (contact or "(no contact)")


def _json(get, url, headers, data=None):
    """Parsed JSON from get; a 429 raises Paused."""
    try:
        body = get(url, headers=headers, data=data)
    except urllib.error.HTTPError as error:
        error.close()
        if error.code == 429:
            raise Paused("429 from " + url.split("?")[0])
        raise RuntimeError("HTTP {} from {}".format(
            error.code, url.split("?")[0]))
    return json.loads(body)


def _iso(value):
    """The date part of a date or timestamp string, or None."""
    text = str(value or "")[:10]
    try:
        return date.fromisoformat(text).isoformat()
    except ValueError:
        return None


def normalise(symbol):
    """Upper, trimmed, text after the last ':', '.' and '/' as '-'."""
    text = str(symbol or "").strip().upper().rsplit(":", 1)[-1].strip()
    return text.replace(".", "-").replace("/", "-")


def _cik(value):
    """A CIK as a 10-digit string, or None."""
    text = str(value or "").strip()
    return text.zfill(10) if text.isdigit() and int(text) else None


def _url_cik(url):
    """The CIK folder of an EDGAR archive URL, or None."""
    part = str(url or "").split("/edgar/data/", 1)
    return _cik(part[1].split("/", 1)[0]) if len(part) == 2 else None


def sealed(day):
    """True if day lies inside the sealed research period."""
    return SEALED[0] <= day <= SEALED[1]


def _row(source, symbol, filed, owner, role, usd, url, issuer_cik=None):
    """One candidate dict in the shared shape."""
    return {"source": source, "symbol": normalise(symbol),
            "filed": filed, "owner": owner, "role": role,
            "usd": round(float(usd), 2) if usd is not None else None,
            "url": url, "issuer_cik": _cik(issuer_cik)}


def execbuys(day, get, key, symbols, env):
    """Open-market purchases filed on day, from the ExecBuys 90-day file."""
    doc = _json(get, EXECBUYS, {"User-Agent": _agent(env)})
    lo, hi = _iso(doc.get("window_from")), _iso(doc.get("window_to"))
    if not lo or not hi or not lo <= day.isoformat() <= hi:
        raise LookupError("day outside the ExecBuys window")
    names = doc["columns"]
    out = []
    for values in doc["records"]:
        rec = dict(zip(names, values)) if isinstance(values, list) \
            else values
        if _iso(rec.get("filing_date")) != day.isoformat():
            continue
        traded = _iso(rec.get("trade_date"))
        if traded and sealed(date.fromisoformat(traded)):
            continue
        out.append(_row("execbuys", rec.get("ticker"), day.isoformat(),
                        rec.get("insider"), rec.get("role"),
                        rec.get("value_usd"), rec.get("sec_url"),
                        _url_cik(rec.get("sec_url"))))
    return out


def finnhub(day, get, key, symbols, env):
    """Purchases (code P) filed on day for each symbol, from Finnhub."""
    out = []
    first = day - timedelta(days=LOOKBACK)
    if sealed(first):
        first = SEALED[1] + timedelta(days=1)
    for symbol in symbols:
        url = FINNHUB.format(symbol, first.isoformat(), day.isoformat())
        doc = _json(get, url, {"X-Finnhub-Token": key,
                               "User-Agent": _agent(env)})
        for rec in doc.get("data") or []:
            if rec.get("transactionCode") != "P" or \
                    _iso(rec.get("filingDate")) != day.isoformat():
                continue
            change = float(rec.get("change") or 0)
            price = float(rec.get("transactionPrice") or 0)
            if change <= 0:
                continue
            out.append(_row("finnhub", doc.get("symbol") or symbol,
                            day.isoformat(), rec.get("name"), None,
                            change * price, None))
    return out


def fmp(day, get, key, symbols, env):
    """Purchases filed on day among the latest 100 FMP filings."""
    rows = _json(get, FMP, {"apikey": key, "User-Agent": _agent(env)})
    if not isinstance(rows, list):
        raise ValueError("FMP answer is not a list")
    dates = sorted(d for d in (_iso(r.get("filingDate")) for r in rows)
                   if d)
    if not dates or dates[0] > day.isoformat():
        raise LookupError("day older than the FMP latest page")
    out = []
    for rec in rows:
        kind = str(rec.get("transactionType") or "")
        if _iso(rec.get("filingDate")) != day.isoformat() or \
                not kind.startswith("P") or \
                rec.get("acquisitionOrDisposition") != "A":
            continue
        usd = float(rec.get("securitiesTransacted") or 0) * \
            float(rec.get("price") or 0)
        out.append(_row("fmp", rec.get("symbol"), day.isoformat(),
                        rec.get("reportingName"), rec.get("typeOfOwner"),
                        usd, rec.get("url")))
    return out


def secapi(day, get, key, symbols, env):
    """Form 4 filings on day with a code P line, from SEC-API.io."""
    text = day.isoformat()
    query = {"query": "documentType:4 AND filedAt:[{0} TO {0}] AND "
             "nonDerivativeTable.transactions.coding.code:P".format(text),
             "from": 0, "size": 50,
             "sort": [{"filedAt": {"order": "desc"}}]}
    out = []
    while True:
        doc = _json(get, SECAPI,
                    {"Authorization": key, "User-Agent": _agent(env),
                     "Content-Type": "application/json"},
                    data=json.dumps(query).encode())
        page = doc.get("transactions") or []
        for rec in page:
            usd = 0.0
            table = rec.get("nonDerivativeTable") or {}
            for line in table.get("transactions") or []:
                amounts = line.get("amounts") or {}
                if (line.get("coding") or {}).get("code") == "P" and \
                        amounts.get("acquiredDisposedCode") == "A":
                    usd += float(amounts.get("shares") or 0) * \
                        float(amounts.get("pricePerShare") or 0)
            if usd <= 0 or _iso(rec.get("filedAt")) != text:
                continue
            owner = rec.get("reportingOwner") or {}
            out.append(_row("secapi",
                            (rec.get("issuer") or {}).get("tradingSymbol"),
                            text, owner.get("name"),
                            _role(owner.get("relationship") or {}), usd,
                            rec.get("accessionNo"),
                            (rec.get("issuer") or {}).get("cik")))
        total = doc.get("total") or {}
        total = total.get("value", 0) if isinstance(total, dict) else total
        query["from"] += len(page)
        if not page or query["from"] >= min(int(total or 0), 500):
            return out


def _role(relation):
    """A short role text from an SEC-API relationship dict."""
    parts = [name for flag, name in (("isDirector", "Director"),
                                     ("isOfficer", "Officer"),
                                     ("isTenPercentOwner", "10%"))
             if relation.get(flag)]
    return ", ".join(parts) or None


SOURCES = {
    "execbuys": {"needs": None, "fetch": execbuys, "scope": "market",
                 "per_min": 1, "history_days": 90,
                 "terms": "CC BY 4.0, attribution ExecBuys.com",
                 "filter": True,
                 "attribution": "Data: ExecBuys.com "
                                "(https://execbuys.com/datasets/), CC BY 4.0"},
    "finnhub": {"needs": "FINNHUB_KEY", "fetch": finnhub,
                "scope": "symbol", "per_min": 30, "history_days": None,
                "terms": "personal use, no redistribution"},
    "fmp": {"needs": "FMP_KEY", "fetch": fmp, "scope": "market",
            "per_min": 5, "history_days": 0,
            "terms": "personal licence; free: latest page only"},
    "secapi": {"needs": "SECAPI_KEY", "fetch": secapi, "scope": "market",
               "per_min": 10, "history_days": None,
               "terms": "personal plan; free key is 100 calls total"},
}


def active(env=os.environ):
    """Names of the sources whose key is present or that need none."""
    return [name for name, spec in SOURCES.items()
            if spec["needs"] is None or env.get(spec["needs"], "").strip()]


def _attempt(name, day, get, env, symbols):
    """(rows, status, reason) for one source and day; never raises."""
    spec = SOURCES.get(name)
    if spec is None:
        return None, "unavailable", "unknown source"
    if sealed(day):
        return None, "unavailable", "day inside the sealed period"
    key = env.get(spec["needs"], "").strip() if spec["needs"] else None
    if spec["needs"] and not key:
        return None, "unavailable", spec["needs"] + " not set"
    if spec["scope"] == "symbol" and not symbols:
        return None, "unavailable", "per-symbol source needs symbols"
    try:
        rows = spec["fetch"](day, get or _get, key, list(symbols or ()),
                             env)
    except Paused as error:
        return None, "paused", _scrub(str(error), key)
    except Exception as error:  # an isolated source: report, go on
        return None, "unavailable", _scrub(
            type(error).__name__ + ": " + str(error)[:200], key)
    return rows, "ok", ""


def _scrub(text, key):
    """text with the key, if any, replaced by ***."""
    return text.replace(key, "***") if key else text


def candidates(name, day, get=None, env=os.environ, symbols=None):
    """Purchases a source shows as filed on day, or None."""
    return _attempt(name, day, get, env, symbols)[0]


def compare(signals, candidates):
    """Agreement of signals and candidates on the filing date.

    A candidate and a signal of the same filing date match when both
    carry an issuer CIK and the CIKs are equal; otherwise when their
    normalised symbols are equal. agree counts matched signals.
    """
    def day(row):
        return _iso(row.get("filed"))

    def same(sig, cand):
        if day(sig) != day(cand):
            return False
        a, b = _cik(sig.get("issuer_cik")), _cik(cand.get("issuer_cik"))
        if a and b:
            return a == b
        return normalise(sig.get("symbol")) == normalise(cand.get("symbol"))
    matched = [s for s in signals if any(same(s, c) for c in candidates)]
    missing_here, seen = [], []
    for row in candidates:
        if any(same(s, row) for s in signals):
            continue
        if any(same(row, c) for c in seen):
            continue
        seen.append(row)
        missing_here.append(row)
    return {"agree": len(matched), "missing_here": missing_here,
            "missing_there": [s for s in signals if s not in matched]}


def ignore(rows, min_usd=MIN_USD):
    """(kept, ignored): drop ten-percent-only rows and small buyers.

    A row under min_usd stays when the same owner's rows for that
    issuer and filing date sum to at least min_usd.
    """
    def ten_only(row):
        parts = [p.strip().lower() for p in
                 str(row.get("role") or "").split(",") if p.strip()]
        return bool(parts) and all(p.startswith("10%") or
                                   p.startswith("ten percent")
                                   for p in parts)
    totals = {}
    for row in rows:
        key = (_iso(row.get("filed")), row.get("issuer_cik") or
               normalise(row.get("symbol")), row.get("owner"))
        totals[key] = totals.get(key, 0.0) + float(row.get("usd") or 0)
    kept, ignored = [], {"ten_percent_only": 0, "under_min_usd": 0}
    for row in rows:
        key = (_iso(row.get("filed")), row.get("issuer_cik") or
               normalise(row.get("symbol")), row.get("owner"))
        if ten_only(row):
            ignored["ten_percent_only"] += 1
        elif totals[key] < min_usd:
            ignored["under_min_usd"] += 1
        else:
            kept.append(row)
    return kept, ignored


def check(name, day, signals, get=None, env=os.environ, symbols=None,
          budget_s=50, max_symbols=10, clock=time.monotonic):
    """One source against the day's signals; never raises.

    A per-symbol source checks at most max_symbols names (the signals'
    own when symbols is None) and stops once budget_s has passed; the
    rest are counted in symbols_skipped and their signals are left out
    of missing_there.
    """
    out = {"source": name, "day": day.isoformat(), "status": "ok",
           "reason": "", "agree": 0, "missing_here": [],
           "missing_there": [], "symbols_checked": [],
           "symbols_skipped": 0}
    try:
        day_signals = [s for s in signals
                       if _iso(s.get("filed")) == day.isoformat()]
        scope = SOURCES.get(name, {}).get("scope")
        if scope != "symbol":
            rows, out["status"], out["reason"] = _attempt(
                name, day, get, env, symbols)
            if rows is not None:
                if SOURCES[name].get("filter"):
                    rows, out["ignored"] = ignore(rows)
                out.update(compare(day_signals, rows))
                if SOURCES[name].get("filter"):
                    out["not_confirmed"] = [
                        {"filed": _iso(s.get("filed")),
                         "symbol": s.get("symbol"),
                         "issuer_cik": s.get("issuer_cik")}
                        for s in out["missing_there"]]
            return out
        wanted = symbols if symbols is not None else \
            [s.get("symbol") for s in day_signals]
        wanted = list(dict.fromkeys(normalise(s) for s in wanted if s))
        start, rows = clock(), []
        for symbol in wanted[:max_symbols]:
            if clock() - start > budget_s:
                break
            part, status, reason = _attempt(name, day, get, env, [symbol])
            if part is None:
                out["status"], out["reason"] = status, reason
                if status == "paused" or not out["symbols_checked"]:
                    break
                continue
            out["symbols_checked"].append(symbol)
            rows.extend(part)
        out["symbols_skipped"] = len(wanted) - len(out["symbols_checked"])
        if out["symbols_checked"]:
            checked = set(out["symbols_checked"])
            mine = [s for s in day_signals
                    if normalise(s.get("symbol")) in checked]
            out.update(compare(mine, rows))
            if out["status"] == "unavailable":
                out["status"] = "ok"  # partial; reason keeps the error
    except Exception as error:  # check() must never raise
        out["status"] = "unavailable"
        spec = SOURCES.get(name) or {}
        out["reason"] = _scrub(type(error).__name__ + ": " +
                               str(error)[:200],
                               env.get(spec.get("needs") or "", ""))
    return out


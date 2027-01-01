"""The stock universe of the insider-buying rule, from iShares holdings.

The universe on a day is what IJH (S&P MidCap 400), IJR (S&P SmallCap
600) and IWM (Russell 2000) publish as held, without any name IVV
(S&P 500) holds. Names in IJH or IJR form the group IJH_IJR; names only
in IWM form IWM_EXCL. Each ticker is mapped to an SEC CIK with the
SEC's company_tickers.json so Form 4 filings can be matched by issuer.

What the source cannot do:
- iShares publishes a fund's holdings after the close, dated the last
  trading day; early in the morning the file may still be the one from
  two sessions back. The date inside the file ("Fund Holdings as of")
  is the one that counts, never the download time.
- The file has no CUSIP column and no exchange-independent identifier;
  tickers are BlackRock's, with the share-class dot removed ("BRKB").
  Classes are put back with the SEC map: a ticker the SEC does not know
  whose last letter is A, B or C becomes "BRK-B" if the SEC knows that.
  Nasdaq class tickers such as RUSHB are real tickers and stay.
- Banks that file with the FDIC or OCC instead of the SEC (Hingham,
  TowneBank, Northeast Bank in the 2026-12-31 files) have no CIK, so
  their insiders' Form 4s are not on EDGAR: they stay members with
  cik None and a no_cik problem.
- Escrow lines, CVRs, vesting rights and names without a ticker ("-") are
  listed as problems, not members.
- company_tickers.json is today's snapshot: a ticker reused by a new
  company maps to the new one, and a holding company reorganisation
  gives a new CIK. For a current holdings file that is right; for an
  old file it is not. Share classes (GOOG/GOOGL, FOX/FOXA) share one
  CIK. Unmapped names and names that differ from the SEC title are
  reported in "problems", never dropped silently.
- BlackRock's terms allow personal use; the module reads the file and
  keeps only tickers, names and the date.
"""
import csv
import io
import json
import os
import re
import urllib.request
from datetime import date, datetime

import insider_prices

PORTFOLIO = {"IJH": 239763, "IJR": 239774, "IWM": 239710, "IVV": 239726}
BASE = ("https://www.blackrock.com/varnish-api/blk-one01-product-data/"
        "product-data/api/v1/get-fund-document?appType=PRODUCT_PAGE"
        "&appSubType=ONE&targetSite=one&locale=en_US&portfolioId={}"
        "&userType=individual&component=holdings")
FUNDS = {fund: BASE.format(pid) for fund, pid in PORTFOLIO.items()}
SEC_TICKERS = "https://www.sec.gov/files/company_tickers.json"
BROWSER = {"User-Agent": "Mozilla/5.0"}
CLASSES = "ABC"
WORDS = {"INC", "CORP", "CORPORATION", "CO", "LTD", "PLC", "THE", "CLASS",
         "HOLDINGS", "GROUP", "COMPANY", "TRUST", "REIT", "LP", "SA", "NV",
         "A", "B", "C", "ORD", "SHS", "NEW", "DE", "COM", "INCORPORATED"}


def _get(url, headers=None, timeout=60):
    """Bytes at a URL; HTTP errors raise urllib.error.HTTPError."""
    request = urllib.request.Request(url, headers=headers or {})
    with urllib.request.urlopen(request, timeout=timeout) as response:
        return response.read()


def url(fund, as_of=None):
    """The holdings file of one fund; as_of asks for a dated file."""
    if as_of is None:
        return FUNDS[fund]
    insider_prices.guard(as_of, as_of)
    return FUNDS[fund] + "&asOfDate=" + as_of.strftime("%Y%m%d")


def parse(text):
    """The date and the equity rows of one holdings CSV."""
    lines = text.lstrip("\ufeff").splitlines()
    as_of = None
    start = None
    for i, line in enumerate(lines):
        if line.startswith("Fund Holdings as of"):
            value = next(csv.reader([line]))[1].strip()
            as_of = datetime.strptime(value, "%b %d, %Y").date()
        if line.startswith("Ticker,"):
            start = i
            break
    if as_of is None or start is None:
        raise ValueError("not an iShares holdings file")
    rows, seen = [], set()
    for row in csv.DictReader(io.StringIO("\n".join(lines[start:]))):
        if (row.get("Asset Class") or "").strip() != "Equity":
            continue
        ticker = (row.get("Ticker") or "").strip().upper()
        name = (row.get("Name") or "").strip()
        if (ticker, name) in seen:
            continue
        seen.add((ticker, name))
        rows.append({"ticker": ticker, "name": name,
                     "cusip": (row.get("CUSIP") or "").strip() or None,
                     "class": share_class(name)})
    return {"as_of": as_of, "rows": rows}


def share_class(name):
    """The class letter in a name such as 'BROWN FORMAN CORP CLASS B'."""
    found = re.search(r"\bCLASS ([A-Z])\b", name)
    return found.group(1) if found else None


def holdings(fund, get=None, as_of=None):
    """One fund's equity holdings: {"as_of", "rows"}."""
    body = (get or _get)(url(fund, as_of), BROWSER)
    if isinstance(body, bytes):
        body = body.decode("utf-8-sig", "replace")
    result = parse(body)
    insider_prices.guard(result["as_of"], result["as_of"])
    return result


def _tickers(rows):
    return {row["ticker"] for row in rows}


def pooled(ijh, ijr, iwm, ivv):
    """Ticker -> group, from the four funds' rows (or holdings dicts)."""
    ijh, ijr, iwm, ivv = (_tickers(x["rows"] if isinstance(x, dict) else x)
                          for x in (ijh, ijr, iwm, ivv))
    groups = {t: "IJH_IJR" for t in (ijh | ijr) - ivv}
    for ticker in iwm - ijh - ijr - ivv:
        groups[ticker] = "IWM_EXCL"
    return {t: groups[t] for t in sorted(groups) if usable(t)}


def usable(ticker):
    """A ticker that can name a listed share."""
    return bool(re.fullmatch(r"[A-Z]{1,5}([.-][A-Z]{1,2})?", ticker))


def sec_tickers(get=None, env=os.environ):
    """Ticker -> 10-digit CIK from SEC company_tickers.json."""
    contact = env.get("SEC_CONTACT")
    if not contact:
        raise ValueError("SEC_CONTACT is not set")
    body = (get or _get)(SEC_TICKERS,
                         {"User-Agent": "SubMOA research " + contact})
    table, titles = {}, {}
    for item in json.loads(body).values():
        ticker = str(item["ticker"]).upper()
        table.setdefault(ticker, "%010d" % int(item["cik_str"]))
        titles.setdefault(ticker, str(item.get("title", "")))
    sec_tickers.titles = titles
    return table


def normalise(ticker, tickers):
    """The SEC/Yahoo form of an iShares ticker, or None if unknown."""
    dashed = ticker.replace(".", "-").replace("/", "-")
    if dashed in tickers:
        return dashed
    if len(ticker) > 1 and ticker[-1] in CLASSES and "-" not in dashed:
        candidate = ticker[:-1] + "-" + ticker[-1]
        if candidate in tickers:
            return candidate
    return None


def _words(name):
    return {w for w in re.findall(r"[A-Z0-9]+", name.upper())
            if w not in WORDS and len(w) > 1}


def similar(a, b):
    """True when two company names share a distinctive word."""
    wa, wb = _words(a), _words(b)
    if not wa or not wb:
        return True
    return bool(wa & wb) or any(x in y or y in x
                                for x in wa for y in wb
                                if min(len(x), len(y)) >= 4)


def snapshot(get=None, tickers=None, titles=None, env=os.environ,
             files=None):
    """Today's pooled universe with CIKs and a list of problems.

    tickers is ticker -> CIK (insider_edgar.company_tickers); titles,
    ticker -> SEC company name, adds a name check. files, fund -> text,
    replaces the download (tests, or a file saved earlier).
    """
    problems = []
    funds = {}
    for fund in FUNDS:
        if files is not None:
            funds[fund] = parse(files[fund])
        else:
            funds[fund] = holdings(fund, get)
    days = {f: h["as_of"] for f, h in funds.items()}
    if len(set(days.values())) > 1:
        problems.append({"problem": "funds_dated_differently",
                         "detail": {f: d.isoformat()
                                    for f, d in days.items()}})
    if tickers is None:
        try:
            tickers = sec_tickers(get, env)
            titles = getattr(sec_tickers, "titles", None)
        except Exception as exc:   # unknown is not no: keep going
            problems.append({"problem": "no_sec_map",
                             "detail": type(exc).__name__ + ": "
                             + str(exc)[:200]})
            tickers = {}
    names = {}
    for fund in ("IVV", "IJH", "IJR", "IWM"):
        for row in funds[fund]["rows"]:
            names.setdefault(row["ticker"], row["name"])
            if not usable(row["ticker"]) and fund != "IVV":
                problems.append({"problem": "no_listed_ticker",
                                 "fund": fund, "ticker": row["ticker"],
                                 "name": row["name"]})
    ivv = {normalise(t, tickers) or t for t in _tickers(funds["IVV"]["rows"])}
    groups = pooled(funds["IJH"], funds["IJR"], funds["IWM"], [])
    members, by_cik = {}, {}
    for raw, group in groups.items():
        symbol = normalise(raw, tickers)
        if symbol in ivv or raw in ivv:
            continue
        if symbol is None:
            members[raw] = {"group": group, "cik": None,
                            "name": names[raw], "ishares": raw}
            problems.append({"problem": "no_cik", "ticker": raw,
                             "name": names[raw]})
            continue
        member = {"group": group, "cik": tickers[symbol],
                  "name": names[raw], "ishares": raw}
        members[symbol] = member
        by_cik.setdefault(member["cik"], []).append(symbol)
        title = (titles or {}).get(symbol)
        if title and not similar(names[raw], title):
            problems.append({"problem": "name_differs", "ticker": symbol,
                             "name": names[raw], "sec": title,
                             "cik": member["cik"]})
    for cik, symbols in by_cik.items():
        if len(symbols) > 1:
            problems.append({"problem": "shared_cik", "cik": cik,
                             "tickers": sorted(symbols)})
    as_of = max(days.values())
    return {"as_of": as_of, "funds": {f: d.isoformat()
                                      for f, d in days.items()},
            "members": dict(sorted(members.items())),
            "problems": problems}

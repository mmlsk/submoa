"""Prior-close Treasury short rate for premium-R valuation.

Desk2Quant-reel borrow step 1 (picked 2026-12-26, before premium
R's first recording on the 2026-12-28 session): the Black-Scholes
exit value in premium_r.py uses r = prior-close 1-month Daily
Treasury Par Yield instead of r=0, removing the directional bias
(r=0 understates CALL exit value and overstates PUT exit value by
roughly 3-5% of weekly ATM premium at a ~4.35% short rate).

No-lookahead rule: the curve for session T is published that
evening, so only a curve dated strictly before the signal session
may be used, at most 7 calendar days old (holiday gaps). Tenor
fallback is 3-month; if no usable curve exists the rate falls back
to a labelled constant 0.04 — never silently to 0 — and the
snapshot records status='fallback' with the reason.

Source: US Treasury Daily Par Yield Curve Rates XML feed
(home.treasury.gov), no key. Par yield is used as the continuously
compounded rate approximation; at 0-7 day option tenors the
compounding-convention difference is far below the spread.
"""
import hashlib
import urllib.request
import xml.etree.ElementTree as ET
from datetime import date, datetime, timedelta, timezone

SOURCE_ID = "treasury_par_yield"
FEED_URL = ("https://home.treasury.gov/resource-center/"
            "data-chart-center/interest-rates/pages/xml"
            "?data=daily_treasury_yield_curve"
            "&field_tdr_date_value_month={yyyymm}")
MAX_CURVE_AGE_DAYS = 7
FALLBACK_RATE = 0.04


def _localname(tag):
    return tag.rsplit("}", 1)[-1]


def parse_treasury_xml(payload):
    """Rows [{date, bc_1month, bc_3month}] from the XML feed bytes.

    Namespace-agnostic: fields are matched by local name
    (NEW_DATE, BC_1MONTH, BC_3MONTH). Missing tenors stay None.
    """
    root = ET.fromstring(payload)
    rows = []
    for entry in root.iter():
        if _localname(entry.tag) != "entry":
            continue
        fields = {}
        for node in entry.iter():
            name = _localname(node.tag)
            if name in ("NEW_DATE", "BC_1MONTH", "BC_3MONTH") \
                    and node.text and node.text.strip():
                fields[name] = node.text.strip()
        if "NEW_DATE" not in fields:
            continue
        try:
            row_date = date.fromisoformat(fields["NEW_DATE"][:10])
        except ValueError:
            continue
        row = {"date": row_date}
        for key, field in (("bc_1month", "BC_1MONTH"),
                           ("bc_3month", "BC_3MONTH")):
            try:
                row[key] = float(fields[field]) \
                    if field in fields else None
            except ValueError:
                row[key] = None
        rows.append(row)
    rows.sort(key=lambda r: r["date"])
    return rows


def _fallback(reason, retrieved_at, payload_sha256=None,
              source_url=None):
    return {"status": "fallback", "rate": FALLBACK_RATE,
            "tenor": "constant", "vintage_date": None,
            "source": SOURCE_ID, "source_url": source_url,
            "retrieved_at_utc": retrieved_at,
            "payload_sha256": payload_sha256, "reason": reason}


def select_rate(rows, signal_date, retrieved_at=None,
                payload_sha256=None, source_url=None):
    """Rate dict for a signal session from parsed curve rows.

    Latest curve strictly before signal_date, age <= 7 days;
    1-month tenor preferred, then 3-month; sane range 0-20%.
    """
    retrieved_at = retrieved_at or datetime.now(timezone.utc).isoformat()
    prior = [r for r in rows if r["date"] < signal_date]
    if not prior:
        return _fallback("no Treasury curve before signal session",
                         retrieved_at, payload_sha256, source_url)
    latest = prior[-1]
    age = (signal_date - latest["date"]).days
    if age > MAX_CURVE_AGE_DAYS:
        return _fallback(
            f"latest Treasury curve {latest['date'].isoformat()} is "
            f"{age} days before signal session "
            f"(> {MAX_CURVE_AGE_DAYS})",
            retrieved_at, payload_sha256, source_url)
    for tenor, key in (("1Mo", "bc_1month"), ("3Mo", "bc_3month")):
        pct = latest.get(key)
        if pct is not None and 0.0 < pct < 20.0:
            return {"status": "ok", "rate": round(pct / 100.0, 6),
                    "tenor": tenor,
                    "vintage_date": latest["date"].isoformat(),
                    "source": SOURCE_ID, "source_url": source_url,
                    "retrieved_at_utc": retrieved_at,
                    "payload_sha256": payload_sha256}
    return _fallback(
        f"Treasury curve {latest['date'].isoformat()} has no usable "
        f"1Mo/3Mo par yield",
        retrieved_at, payload_sha256, source_url)


def _month_url(year, month):
    return FEED_URL.format(yyyymm=f"{year:04d}{month:02d}")


def fetch_rate(signal_date, opener=None, timeout=20, now=None):
    """Fetch + select the rate for a signal session; never raises.

    Fetches the signal month's feed; if it holds no curve before
    the session (early-month signals), also fetches the prior
    month. payload_sha256 hashes the raw XML bytes fetched.
    """
    retrieved_at = (now or datetime.now(timezone.utc)).isoformat()
    open_url = opener or (lambda url: urllib.request.urlopen(
        urllib.request.Request(
            url, headers={"User-Agent": "Mozilla/5.0"}),
        timeout=timeout))
    payloads, urls = [], []
    try:
        url = _month_url(signal_date.year, signal_date.month)
        with open_url(url) as resp:
            payloads.append(resp.read())
        urls.append(url)
        rows = parse_treasury_xml(payloads[-1])
        if not any(r["date"] < signal_date for r in rows):
            prev = signal_date.replace(day=1) - timedelta(days=1)
            url = _month_url(prev.year, prev.month)
            with open_url(url) as resp:
                payloads.append(resp.read())
            urls.append(url)
            rows = parse_treasury_xml(payloads[-1]) + rows
    except Exception as exc:  # labelled fallback, never fabricated
        digest = hashlib.sha256(b"".join(payloads)).hexdigest() \
            if payloads else None
        return _fallback(f"{type(exc).__name__}: {exc}",
                         retrieved_at, digest,
                         urls[-1] if urls else None)
    digest = hashlib.sha256(b"".join(payloads)).hexdigest()
    return select_rate(rows, signal_date, retrieved_at, digest,
                       urls[-1])

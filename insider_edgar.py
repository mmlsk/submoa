"""SEC EDGAR Form 4 access, four detectors, and ownership XML parser.

Four SEC-native detectors find Form 4 / 4/A filings without third parties:
  1. daily_index  - /Archives/edgar/daily-index/{Y}/QTR{Q}/form.{YMD}.idx
                    Complete for a business day. Per SEC docs, nightly
                    build starts ~22:00 ET and finishes within a few hours
                    (ownership forms 3/4/5 have a 22:00 ET filing cutoff).
  2. latest_feed  - browse-edgar?action=getcurrent&type=4&output=atom
                    Near-real-time (minutes). Observed depth: ~10 pages
                    (1,000 entries, ~2 entries per filing) cover ~1.5
                    trading days; useful for same-night detection before
                    the daily index posts.
  3. full_text    - efts.sec.gov/LATEST/search-index?forms=4&dateRange=...
                    Near-real-time search by filing date; matches daily
                    index counts on 2023 test dates; caps pagination at
                    10,000 hits per query.
  4. recent_for   - data.sec.gov/submissions/CIK##########.json
                    Per-issuer real-time history (<1s lag per SEC docs),
                    used to check misses named by cross-checks.

Also provides company_tickers() and low-memory quarterly_audit() for the
quarterly SEC Insider Transactions Data Sets. Standard library only.
"""
import collections
import csv
from datetime import date, datetime, timezone
import io
import json
import os
import re
import time
import urllib.error
import urllib.request
import xml.etree.ElementTree as ET
import zipfile
from zoneinfo import ZoneInfo

ET_TZ = ZoneInfo("America/New_York")
ATOM_NS = {"a": "http://www.w3.org/2005/Atom"}
SEC_BASE = "https://www.sec.gov"
DATA_BASE = "https://data.sec.gov"
EFTS_BASE = "https://efts.sec.gov/LATEST/search-index"
TICKERS_URL = f"{SEC_BASE}/files/company_tickers.json"
QUARTERLY_URL = (
    f"{SEC_BASE}/files/structureddata/data/"
    "insider-transactions-data-sets/{y}q{q}_form345.zip"
)

ACCEPT_RE = re.compile(r"<ACCEPTANCE-DATETIME>(\d{14})")
ACC_HDR_RE = re.compile(r"ACCESSION NUMBER:\s*([0-9-]+)")
FILED_HDR_RE = re.compile(r"FILED AS OF DATE:\s*(\d{8})")
XML_RE = re.compile(
    r"(<ownershipDocument\b[^>]*>.*?</ownershipDocument>)",
    re.DOTALL | re.IGNORECASE,
)
ATOM_LINK_RE = re.compile(
    r"/Archives/edgar/data/(\d+)/\d+/([0-9-]+)-index\.htm"
)
FORMS = ("4", "4/A")
MIN_AUDIT_USD = 100000.0
EMPTY_SYMBOLS = frozenset({
    "", "NONE", "N/A", "N-A", "NA", "NOT APPLICABLE", "NOTAPPLICABLE",
    "UNKNOWN", "NULL", "-",
})
SYM_STRIP_RE = re.compile(r'[\[\](){}"\'\s]+')


class Paused(Exception):
    """Raised when SEC returns HTTP 429 twice in one pass."""


class Sec:
    """Polite SEC HTTP client with declared User-Agent and rate limit."""

    def __init__(self, contact, get=None, sleep=time.sleep,
                 per_second=5, timeout=25, strikes=0,
                 clock=time.monotonic):
        contact = (contact or "").strip()
        if not contact:
            raise ValueError("SEC_CONTACT email is required")
        self.user_agent = f"SubMOA research {contact}"
        self._get = get
        self._sleep = sleep
        self._clock = clock
        self._interval = 1.0 / max(1, min(per_second, 5))
        self._timeout = timeout
        self._next_ts = 0.0
        self.strikes = int(strikes)

    def _pace(self):
        now = self._clock()
        if now < self._next_ts:
            self._sleep(self._next_ts - now)
            now = self._clock()
        self._next_ts = now + self._interval

    def _headers(self):
        return {
            "User-Agent": self.user_agent,
            "Accept-Encoding": "identity",
        }

    def raw(self, url):
        """Fetch URL bytes with rate limiting, 5xx retries, and 429 stop."""
        headers = self._headers()
        backoff = 0.5
        for attempt in range(4):
            self._pace()
            try:
                if self._get is not None:
                    data = self._get(url, headers)
                    if isinstance(data, str):
                        return data.encode("utf-8")
                    return data
                req = urllib.request.Request(url, headers=headers)
                with urllib.request.urlopen(
                    req, timeout=self._timeout
                ) as resp:
                    return resp.read()
            except urllib.error.HTTPError as err:
                if err.code == 404:
                    raise
                if err.code == 429:
                    self.strikes += 1
                    if self.strikes >= 2:
                        err.close()
                        raise Paused("SEC returned 429 twice") from None
                    err.close()
                    self._sleep(backoff)
                    backoff *= 2.0
                    continue
                if err.code in (500, 502, 503, 504) and attempt < 3:
                    err.close()
                    self._sleep(backoff)
                    backoff *= 2.0
                    continue
                raise
            except (urllib.error.URLError, TimeoutError, OSError):
                if attempt < 3:
                    self._sleep(backoff)
                    backoff *= 2.0
                    continue
                raise
        raise RuntimeError(f"Failed to fetch {url}")

    def text(self, url):
        """Fetch URL as UTF-8 text."""
        return self.raw(url).decode("utf-8", errors="replace")

    def stream_to(self, url, dest_path):
        """Stream URL directly to dest_path; return False on 404."""
        if self._get is not None:
            try:
                data = self.raw(url)
            except urllib.error.HTTPError as err:
                if err.code == 404:
                    err.close()
                    return False
                raise
            with open(dest_path, "wb") as out:
                out.write(data)
            return True

        headers = self._headers()
        backoff = 0.5
        for attempt in range(4):
            self._pace()
            req = urllib.request.Request(url, headers=headers)
            try:
                with urllib.request.urlopen(
                    req, timeout=self._timeout
                ) as resp:
                    with open(dest_path, "wb") as out:
                        while True:
                            chunk = resp.read(65536)
                            if not chunk:
                                break
                            out.write(chunk)
                return True
            except urllib.error.HTTPError as err:
                if err.code == 404:
                    err.close()
                    return False
                if err.code == 429:
                    self.strikes += 1
                    if self.strikes >= 2:
                        err.close()
                        raise Paused("SEC returned 429 twice") from None
                    err.close()
                    self._sleep(backoff)
                    backoff *= 2.0
                    continue
                if err.code in (500, 502, 503, 504) and attempt < 3:
                    err.close()
                    self._sleep(backoff)
                    backoff *= 2.0
                    continue
                raise
            except (urllib.error.URLError, TimeoutError, OSError):
                if attempt < 3:
                    self._sleep(backoff)
                    backoff *= 2.0
                    continue
                raise
        return False


def _clean_symbol(raw):
    """Normalise an EDGAR issuerTradingSymbol to a plain ticker or None."""
    s = (raw or "").strip().upper()
    if not s:
        return None
    if ":" in s:
        s = s.rsplit(":", 1)[-1].strip()
    if s in EMPTY_SYMBOLS:
        return None
    s = SYM_STRIP_RE.sub("", s)
    if s in EMPTY_SYMBOLS:
        return None
    s = s.replace(".", "-").replace("/", "-")
    if s in EMPTY_SYMBOLS:
        return None
    return s


def _pad_cik(cik):
    s = re.sub(r"\D", "", str(cik or ""))
    return s.zfill(10) if s else ""


def _int_cik(cik):
    s = re.sub(r"\D", "", str(cik or "")).lstrip("0")
    return s or "0"


def _txt_url(cik, accession):
    return f"{SEC_BASE}/Archives/edgar/data/{_int_cik(cik)}/{accession}.txt"


def _parse_date(val):
    s = (val or "").strip()
    if not s:
        return None
    for fmt in ("%Y-%m-%d", "%Y%m%d", "%d-%b-%Y"):
        try:
            return datetime.strptime(s[:11], fmt).date()
        except ValueError:
            continue
    return None


def _utc_to_et_iso(val):
    s = (val or "").strip()
    if not s:
        return None
    try:
        dt = datetime.fromisoformat(s.replace("Z", "+00:00"))
    except ValueError:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(ET_TZ).isoformat()


def _et_digits_to_iso(digits):
    try:
        dt = datetime.strptime(digits, "%Y%m%d%H%M%S")
    except ValueError:
        return None
    return dt.replace(tzinfo=ET_TZ).isoformat()


def daily_index(sec, day):
    """Fetch EDGAR daily form index for day; return None if not posted."""
    qtr = (day.month - 1) // 3 + 1
    ymd = day.strftime("%Y%m%d")
    url = (
        f"{SEC_BASE}/Archives/edgar/daily-index/"
        f"{day.year}/QTR{qtr}/form.{ymd}.idx"
    )
    try:
        body = sec.text(url)
    except urllib.error.HTTPError as err:
        if err.code == 404:
            err.close()
            return None
        raise

    rows = []
    seen = set()
    in_body = False
    for line in body.splitlines():
        if not in_body:
            if line.startswith("---"):
                in_body = True
            continue
        parts = line.split()
        if len(parts) < 4:
            continue
        form = parts[0]
        if form not in FORMS:
            continue
        fn = parts[-1]
        if not fn.startswith("edgar/data/"):
            continue
        acc = fn.rsplit("/", 1)[-1].replace(".txt", "")
        if acc in seen:
            continue
        seen.add(acc)
        cik = _pad_cik(parts[-3])
        rows.append({
            "accession": acc,
            "cik": cik,
            "form": form,
            "url": f"{SEC_BASE}/Archives/{fn}",
            "seen_by": "daily_index",
            "accepted": None,
            "filed": day,
        })
    if not in_body:
        raise ValueError(f"Malformed daily index for {day}: no separator")
    return rows


def latest_feed(sec, pages=10):
    """Fetch recent Form 4 / 4/A filings from EDGAR Atom 'getcurrent'."""
    rows = []
    seen = set()
    for page in range(pages):
        start = page * 100
        url = (
            f"{SEC_BASE}/cgi-bin/browse-edgar?action=getcurrent&type=4"
            f"&company=&dateb=&owner=only&start={start}&count=100"
            "&output=atom"
        )
        body = sec.text(url)
        try:
            root = ET.fromstring(body)
        except ET.ParseError:
            break
        entries = root.findall("a:entry", ATOM_NS)
        if not entries:
            break
        for ent in entries:
            cat = ent.find("a:category", ATOM_NS)
            form = (cat.attrib.get("term", "") if cat is not None else "")
            if form not in FORMS:
                title = ent.findtext("a:title", "", ATOM_NS)
                form = title.split(" - ", 1)[0].strip()
            if form not in FORMS:
                continue
            link_el = ent.find("a:link", ATOM_NS)
            href = (
                link_el.attrib.get("href", "") if link_el is not None else ""
            )
            m = ATOM_LINK_RE.search(href)
            if not m:
                continue
            cik_num, acc = m.group(1), m.group(2)
            if acc in seen:
                continue
            seen.add(acc)
            upd = ent.findtext("a:updated", "", ATOM_NS).strip() or None
            filed = _parse_date(upd[:10]) if upd else None
            rows.append({
                "accession": acc,
                "cik": _pad_cik(cik_num),
                "form": form,
                "url": _txt_url(cik_num, acc),
                "seen_by": "latest_feed",
                "accepted": upd,
                "filed": filed,
            })
        if len(entries) < 100:
            break
    return rows


def _efts_page(sec, d_str, offset, size):
    """Fetch one EFTS page, shifting backward (-1/-2) on deterministic 5xx."""
    tries = [offset]
    if offset > 0:
        tries.append(offset - 1)
    if offset > 1:
        tries.append(offset - 2)
    last_err = None
    for off in tries:
        url = (
            f"{EFTS_BASE}?forms=4&dateRange=custom"
            f"&startdt={d_str}&enddt={d_str}&from={off}&size={size}"
        )
        try:
            return off, json.loads(sec.text(url))
        except urllib.error.HTTPError as err:
            if 500 <= err.code < 600:
                err.close()
                last_err = err
                continue
            raise
    raise last_err


def full_text(sec, day):
    """Find Form 4 / 4/A filings on day via efts.sec.gov search-index."""
    d_str = day.isoformat()
    rows = []
    seen = set()
    offset = 0
    size = 100
    total_n = 0
    while offset < 10000:
        used_off, data = _efts_page(sec, d_str, offset, size)
        if not isinstance(data, dict):
            raise ValueError("Malformed EFTS response: not a JSON object")
        hits_obj = data.get("hits")
        if not isinstance(hits_obj, dict):
            raise ValueError("Malformed EFTS response: missing hits")
        hits = hits_obj.get("hits")
        if not isinstance(hits, list):
            raise ValueError("Malformed EFTS response: hits.hits not a list")
        total = hits_obj.get("total", {})
        total_n = (
            total.get("value", 0) if isinstance(total, dict) else int(total)
        )
        if not hits:
            if offset < total_n:
                raise ValueError(
                    f"Incomplete EFTS scan: got {offset} of {total_n}"
                )
            break
        for hit in hits:
            src = hit.get("_source") or {}
            acc = src.get("adsh") or ""
            form = src.get("form") or ""
            if not acc or form not in FORMS or acc in seen:
                continue
            seen.add(acc)
            ciks = src.get("ciks") or []
            cik = _pad_cik(ciks[-1]) if ciks else ""
            filed = _parse_date(src.get("file_date")) or day
            rows.append({
                "accession": acc,
                "cik": cik,
                "form": form,
                "url": _txt_url(cik, acc),
                "seen_by": "full_text",
                "accepted": None,
                "filed": filed,
            })
        offset = used_off + len(hits)
        if offset >= total_n:
            break
    if total_n > offset:
        raise ValueError(f"Incomplete EFTS scan: got {offset} of {total_n}")
    return rows


def _extract_sub_rows(block, cik_pad, since, seen):
    rows = []
    forms = block.get("form") or []
    accs = block.get("accessionNumber") or []
    dates = block.get("filingDate") or []
    acc_dts = block.get("acceptanceDateTime") or []
    for i, form in enumerate(forms):
        if form not in FORMS:
            continue
        fdate = _parse_date(dates[i]) if i < len(dates) else None
        if fdate is None or fdate < since:
            continue
        acc = accs[i] if i < len(accs) else ""
        if not acc or acc in seen:
            continue
        seen.add(acc)
        acc_iso = _utc_to_et_iso(acc_dts[i]) if i < len(acc_dts) else None
        rows.append({
            "accession": acc,
            "cik": cik_pad,
            "form": form,
            "url": _txt_url(cik_pad, acc),
            "seen_by": "submissions",
            "accepted": acc_iso,
            "filed": fdate,
        })
    return rows


def recent_for(sec, cik, since):
    """Fetch Form 4 / 4/A filings for one CIK on or after since date."""
    cik_pad = _pad_cik(cik)
    url = f"{DATA_BASE}/submissions/CIK{cik_pad}.json"
    try:
        data = json.loads(sec.text(url))
    except urllib.error.HTTPError as err:
        if err.code == 404:
            err.close()
            return []
        raise
    filings = data.get("filings") or {}
    recent = filings.get("recent") or {}
    seen = set()
    rows = _extract_sub_rows(recent, cik_pad, since, seen)

    r_dates = recent.get("filingDate") or []
    oldest = _parse_date(r_dates[-1]) if r_dates else None
    if oldest is None or oldest > since:
        for meta in filings.get("files") or []:
            f_to = _parse_date(meta.get("filingTo"))
            name = meta.get("name") or ""
            if not name or (f_to is not None and f_to < since):
                continue
            arch = json.loads(sec.text(f"{DATA_BASE}/submissions/{name}"))
            rows.extend(_extract_sub_rows(arch, cik_pad, since, seen))
    return rows


def filing(sec, row):
    """Download the raw .txt submission for a detector row."""
    return sec.text(row["url"])


def _x_text(node, path):
    if node is None:
        return ""
    el = node.find(path)
    if el is None or el.text is None:
        return ""
    return el.text.strip()


def _x_bool(val):
    return (val or "").strip().lower() in ("1", "true", "yes")


def _x_float(val):
    try:
        return float((val or "").strip())
    except ValueError:
        return None


def parse(text):
    """Parse an EDGAR Form 4 .txt (or raw XML) into a structured dict.

    Returns None when <ownershipDocument> is absent or XML is malformed.
    Valid Form 4s with no non-derivative trades return trades=[].
    """
    if not text:
        return None
    m_xml = XML_RE.search(text)
    if not m_xml:
        return None
    try:
        root = ET.fromstring(m_xml.group(1))
    except ET.ParseError:
        return None

    m_acc = ACCEPT_RE.search(text)
    accepted = _et_digits_to_iso(m_acc.group(1)) if m_acc else None
    m_id = ACC_HDR_RE.search(text)
    accession = m_id.group(1).strip() if m_id else ""
    m_fd = FILED_HDR_RE.search(text)
    filed = _parse_date(m_fd.group(1)) if m_fd else None
    if filed is None and accepted:
        filed = _parse_date(accepted[:10])

    plan_el = root.find("aff10b5One")
    if plan_el is not None and plan_el.text:
        plan = _x_bool(plan_el.text)
    else:
        plan = None

    owners = []
    for own in root.findall("reportingOwner"):
        rel = own.find("reportingOwnerRelationship")
        owners.append({
            "cik": _pad_cik(_x_text(own, "reportingOwnerId/rptOwnerCik")),
            "name": _x_text(own, "reportingOwnerId/rptOwnerName"),
            "officer": _x_bool(_x_text(rel, "isOfficer")),
            "director": _x_bool(_x_text(rel, "isDirector")),
            "ten_percent": _x_bool(_x_text(rel, "isTenPercentOwner")),
            "title": _x_text(rel, "officerTitle"),
        })

    trades = []
    for tx in root.findall("nonDerivativeTable/nonDerivativeTransaction"):
        ad = _x_text(
            tx, "transactionAmounts/transactionAcquiredDisposedCode/value"
        ).upper()
        di = _x_text(
            tx, "ownershipNature/directOrIndirectOwnership/value"
        ).upper()
        trades.append({
            "code": _x_text(tx, "transactionCoding/transactionCode").upper(),
            "acquired": True if ad == "A" else (False if ad == "D" else None),
            "shares": _x_float(
                _x_text(tx, "transactionAmounts/transactionShares/value")
            ),
            "price": _x_float(
                _x_text(
                    tx, "transactionAmounts/transactionPricePerShare/value"
                )
            ),
            "day": _parse_date(_x_text(tx, "transactionDate/value")),
            "direct": True if di == "D" else (False if di == "I" else None),
            "security": _x_text(tx, "securityTitle/value"),
        })

    raw_sym = _x_text(root, "issuer/issuerTradingSymbol")
    return {
        "accession": accession,
        "form": _x_text(root, "documentType"),
        "filed": filed,
        "accepted": accepted,
        "period": _parse_date(_x_text(root, "periodOfReport")),
        "issuer_cik": _pad_cik(_x_text(root, "issuer/issuerCik")),
        "symbol": _clean_symbol(raw_sym),
        "symbol_raw": raw_sym,
        "issuer": _x_text(root, "issuer/issuerName"),
        "owners": owners,
        "trades": trades,
        "plan": plan,
    }


def company_tickers(sec):
    """Fetch SEC company_tickers.json -> dict[UPPER_TICKER, 10-digit CIK]."""
    data = json.loads(sec.text(TICKERS_URL))
    out = {}
    for entry in data.values():
        tk = (entry.get("ticker") or "").strip().upper()
        cik = _pad_cik(entry.get("cik_str"))
        if tk and cik:
            out[tk] = cik
    return out


def quarterly_audit(sec, year, quarter, folder, min_usd=0.0):
    """Stream SEC quarterly Insider Transactions zip and return candidates.

    Returns None when the quarter zip is not posted yet (404). Otherwise
    returns list of dicts: {filed, symbol, owner, owner_cik, usd,
    accession, accessions, cik, issuer_cik, url} for Officer/Director
    Form 4 code-P acquired purchases with total usd > 0 (and >= min_usd).
    Streams the zip to folder and removes it before returning.
    """
    url = QUARTERLY_URL.format(y=year, q=quarter)
    os.makedirs(folder, exist_ok=True)
    tmp = os.path.join(folder, f"sec_audit_{year}q{quarter}.zip")
    try:
        if not sec.stream_to(url, tmp):
            return None
        return _parse_quarterly_zip(tmp, min_usd=min_usd)
    finally:
        if os.path.exists(tmp):
            os.remove(tmp)


def _parse_quarterly_zip(zip_path, min_usd=0.0):
    subs = {}
    owners = {}
    agg = collections.defaultdict(float)
    accs_by_key = collections.defaultdict(list)
    icik_by_key = {}
    with zipfile.ZipFile(zip_path) as zf:
        with zf.open("SUBMISSION.tsv") as fh:
            rdr = csv.DictReader(
                io.TextIOWrapper(fh, "utf-8", errors="replace"),
                delimiter="\t",
            )
            for r in rdr:
                if r.get("DOCUMENT_TYPE") != "4":
                    continue
                fd = _parse_date(r.get("FILING_DATE"))
                if fd is None:
                    continue
                tk = _clean_symbol(r.get("ISSUERTRADINGSYMBOL"))
                icik = _pad_cik(r.get("ISSUERCIK"))
                subs[r["ACCESSION_NUMBER"]] = (fd, tk, icik)

        with zf.open("REPORTINGOWNER.tsv") as fh:
            rdr = csv.DictReader(
                io.TextIOWrapper(fh, "utf-8", errors="replace"),
                delimiter="\t",
            )
            for r in rdr:
                acc = r.get("ACCESSION_NUMBER")
                if acc not in subs or acc in owners:
                    continue
                rel = r.get("RPTOWNER_RELATIONSHIP") or ""
                if "Officer" in rel or "Director" in rel:
                    owners[acc] = _pad_cik(r.get("RPTOWNERCIK"))

        with zf.open("NONDERIV_TRANS.tsv") as fh:
            rdr = csv.DictReader(
                io.TextIOWrapper(fh, "utf-8", errors="replace"),
                delimiter="\t",
            )
            for r in rdr:
                if (
                    r.get("TRANS_CODE") != "P"
                    or r.get("TRANS_ACQUIRED_DISP_CD") != "A"
                ):
                    continue
                acc = r.get("ACCESSION_NUMBER")
                if acc not in owners:
                    continue
                sh = _x_float(r.get("TRANS_SHARES"))
                px = _x_float(r.get("TRANS_PRICEPERSHARE"))
                if not sh or not px or sh <= 0 or px <= 0:
                    continue
                fd, tk, icik = subs[acc]
                key = (fd, tk, owners[acc])
                agg[key] += sh * px
                icik_by_key[key] = icik
                if acc not in accs_by_key[key]:
                    accs_by_key[key].append(acc)

    out = []
    items = sorted(
        agg.items(), key=lambda kv: (kv[0][0], kv[0][1] or "", kv[0][2])
    )
    for (fd, tk, ocik), usd in items:
        if usd <= 0 or usd < min_usd:
            continue
        accs = sorted(accs_by_key[(fd, tk, ocik)])
        icik = icik_by_key[(fd, tk, ocik)]
        out.append({
            "filed": fd,
            "symbol": tk,
            "owner": ocik,
            "owner_cik": ocik,
            "usd": round(usd, 2),
            "accession": accs[0],
            "accessions": accs,
            "cik": icik,
            "issuer_cik": icik,
            "url": _txt_url(icik, accs[0]),
        })
    return out

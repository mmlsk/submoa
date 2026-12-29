"""Provenance / terms manifest for Sniper data snapshots (2026-12-26).

Desk2Quant-reel borrow step 2: the reel's closing rule — read the
terms, write the source link and date down — plus Binance's
per-file SHA-256 checksum pattern, made mechanical. Every snapshot
job records one manifest row per fetch batch: which source, which
endpoint, what terms/redistribution limits apply, the vintage /
publication-lag rule that keeps the join lookahead-free, when it was
retrieved, the definition version, and a SHA-256 of the payload (or
of the stored summary when the raw payload is not retained, labelled
as such in payload_kind).

Annotation only: a manifest failure never breaks a scan or a
recording job (record_manifest_safe), and no manifest row changes
signals, thresholds, shadows or outcomes. Endpoint templates never
contain credentials (no API keys, no crumbs).
"""
import hashlib
import json
from datetime import datetime, timezone

# Source registry. terms = practical handling rule for this project
# (personal research), not legal advice. vintage_rule = the
# no-lookahead join rule each consumer must follow.
SOURCE_REGISTRY = {
    "yahoo_5m": {
        "endpoint": "https://query1.finance.yahoo.com/v8/finance/chart/"
                    "{symbol}?interval=5m&range=1mo&includePrePost={bool}",
        "terms": "Unofficial Yahoo endpoint, personal research use; "
                 "do not redistribute raw payloads.",
        "vintage_rule": "Completed bars only; bar must close before "
                        "it can signal. Delayed/best-effort.",
        "use_scope": "Scanner input (signals/outcomes) + data-quality "
                     "annotation.",
        "definition_version": "data_quality_v1_2026-12-25",
    },
    "yahoo_options_delayed": {
        "endpoint": "https://query1.finance.yahoo.com/v7/finance/"
                    "options/{symbol} (crumb-authenticated, crumb "
                    "never recorded)",
        "terms": "Unofficial Yahoo endpoint, personal research use; "
                 "do not redistribute raw chains.",
        "vintage_rule": "Snapshot at signal time only if discovered "
                        "within 20 min of bar close; open interest is "
                        "prior close. Delayed quotes.",
        "use_scope": "Premium-R snapshot (Tier-1 Greeks/required-"
                     "move/parity from 2026-12-30) + shadow F GEX "
                     "snapshot + daily ATM IV and record-only "
                     "skew/term + nearest-expiry skew recording. "
                     "Annotation/recording only, never a signal "
                     "input.",
        "definition_version": "premium_r_tier1_v2_2026-12-30",
    },
    "treasury_par_yield": {
        "endpoint": "https://home.treasury.gov/resource-center/"
                    "data-chart-center/interest-rates/pages/xml"
                    "?data=daily_treasury_yield_curve"
                    "&field_tdr_date_value_month={yyyymm}",
        "terms": "US Department of the Treasury publication; "
                 "attribution, redistribution permitted.",
        "vintage_rule": "Prior-close only: latest curve dated "
                        "strictly before the signal session, at most "
                        "7 calendar days old; same-day curve is "
                        "published after the close and never used.",
        "use_scope": "Risk-free rate in premium-R exit valuation "
                     "only. Not a signal, score or gate input.",
        "definition_version": "treasury_1mo_prior_close_v1_2026-12-28",
    },
    "mboum_iv_rank": {
        "endpoint": "Mboum API via custom connector helper "
                    "(iv-rank endpoint; API key never recorded)",
        "terms": "Mboum free tier, personal research use within the "
                 "weighted-request budget; do not redistribute.",
        "vintage_rule": "Snapshot dated strictly before the signal "
                        "session, at most 7 calendar days old.",
        "use_scope": "Shadow D IV-rank annotation only.",
        "definition_version": "mboum_weighted_1y_v1_2026-12-22",
    },
    "sina_usstock_5m": {
        "endpoint": "https://stock.finance.sina.com.cn/usstock/api/"
                    "jsonp.php/var%20_x=/US_MinKService.getMinK"
                    "?symbol={symbol}&type=5",
        "terms": "Unofficial Sina endpoint, personal research use; "
                 "do not redistribute raw payloads.",
        "vintage_rule": "Completed sessions only; comparison runs "
                        "after the close.",
        "use_scope": "Sina-vs-Yahoo comparison only. Never feeds "
                     "signals, outcomes, shadows or the ledger.",
        "definition_version": "sina_compare_v1_2026-12-26",
    },
}

MANIFEST_SCHEMA = """
CREATE TABLE IF NOT EXISTS provenance_manifest (
  id INTEGER PRIMARY KEY,
  recorded_at TEXT NOT NULL,       -- UTC ISO, manifest write time
  source_id TEXT NOT NULL,
  status TEXT NOT NULL,            -- ok | degraded | error | fallback
  vintage TEXT,                    -- session/curve date the data describes
  retrieved_at TEXT,               -- UTC ISO, fetch time
  endpoint TEXT NOT NULL,
  terms TEXT NOT NULL,
  vintage_rule TEXT NOT NULL,
  use_scope TEXT NOT NULL,
  definition_version TEXT NOT NULL,
  payload_kind TEXT NOT NULL,      -- raw_xml | stored_summary | ...
  payload_sha256 TEXT,             -- hash of payload as labelled
  detail_json TEXT
);
"""


def payload_sha256(payload):
    """SHA-256 of bytes as-is, str as UTF-8, else canonical JSON."""
    if payload is None:
        return None
    if isinstance(payload, bytes):
        raw = payload
    elif isinstance(payload, str):
        raw = payload.encode("utf-8")
    else:
        raw = json.dumps(payload, sort_keys=True,
                         default=str).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


def ensure_manifest_table(conn):
    conn.executescript(MANIFEST_SCHEMA)


def record_manifest(conn, source_id, status="ok", vintage=None,
                    retrieved_at=None, payload=None,
                    payload_kind="stored_summary",
                    payload_sha256_override=None, detail=None):
    """Insert one manifest row; returns the record dict.

    payload_sha256_override is for fetchers that already hashed the
    raw payload (e.g. Treasury XML) so the raw bytes need not be
    carried around; payload_kind must then say what was hashed.
    """
    if source_id not in SOURCE_REGISTRY:
        raise ValueError(f"unknown provenance source: {source_id}")
    reg = SOURCE_REGISTRY[source_id]
    recorded_at = datetime.now(timezone.utc).isoformat()
    digest = payload_sha256_override or payload_sha256(payload)
    record = {
        "recorded_at": recorded_at, "source_id": source_id,
        "status": status, "vintage": vintage,
        "retrieved_at": retrieved_at or recorded_at,
        "endpoint": reg["endpoint"], "terms": reg["terms"],
        "vintage_rule": reg["vintage_rule"],
        "use_scope": reg["use_scope"],
        "definition_version": reg["definition_version"],
        "payload_kind": payload_kind, "payload_sha256": digest,
        "detail": detail,
    }
    ensure_manifest_table(conn)
    conn.execute(
        "INSERT INTO provenance_manifest (recorded_at,source_id,"
        "status,vintage,retrieved_at,endpoint,terms,vintage_rule,"
        "use_scope,definition_version,payload_kind,payload_sha256,"
        "detail_json) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
        (record["recorded_at"], source_id, status, vintage,
         record["retrieved_at"], reg["endpoint"], reg["terms"],
         reg["vintage_rule"], reg["use_scope"],
         reg["definition_version"], payload_kind, digest,
         json.dumps(detail, default=str) if detail is not None
         else None))
    conn.commit()
    return record


def record_manifest_safe(conn, source_id, **kwargs):
    """Manifest write that never breaks the calling job.

    Returns (record_or_None, error_or_None). Callers surface the
    error in their result payload instead of hiding it.
    """
    try:
        return record_manifest(conn, source_id, **kwargs), None
    except Exception as exc:  # annotation only, never fatal
        return None, f"{type(exc).__name__}: {exc}"

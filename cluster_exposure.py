#!/usr/bin/env python3
"""
cluster_exposure.py — shadow H: cluster-exposure annotation.

Source idea (Threads post by @quantscience_, 2026-12-25, audited
2026-12-25): seek uncorrelated return streams; cluster assets by
Pearson correlation of returns (Riskfolio plot_clusters, Ward
linkage) and pick from different buckets. The audit found the post's
example portfolio is window-dependent, but the transferable part for
Sniper is real: the 12-ticker watchlist is mainly one market factor
intraday (last 21 sessions to 2026-12-24: average 5m pair correlation
0.54, PC1 ~59%, effective bets ~2.7/12), and 37 of 182 forward
signals to 2026-12-24 were at least the third concurrent
same-cluster/same-direction exposure (retrospective frequency only;
no R was computed for flagged signals).

Pre-stated hypothesis (before its first signal, 2026-12-28):
  Sniper signals that are at least the third concurrent exposure in
  the same frozen cluster and direction (two or more earlier
  same-day signals in that cluster/direction still open at the
  signal bar) have worse expectancy and/or a larger contribution to
  the worst days than other Sniper signals out-of-sample. Judge
  after ~30 sessions and ~50 flagged signals, grouped by day, not
  by treating correlated signals as independent. R is
  underlying-price R before options costs.

Operationalisation (ours; frozen before the first H signal):
  - Clusters are the Ward k=4 groups from 5m log returns over the
    60 sessions to 2026-12-24 (identical to the groups from data
    before the forward test started). They are versioned and do
    not change during the H trial; a future re-clustering would be
    a new version, never a retroactive rewrite of the definition.
  - "Prior" means signal_ts strictly before the current signal bar,
    same session date, same direction, same cluster. Signals on
    the same timestamp are concurrent but not prior (counted in the
    detail only), matching the audit's frequency diagnostic.
  - A prior signal is open at the current bar when its outcome bar
    is after the current signal bar, or it is still unresolved in
    the ledger. An outcome on the current bar itself does not
    count as open (the audit definition).
  - qualifies True  = at least two known-open priors.
    qualifies False = fewer than two priors could be open.
    qualifies None  = unknown: unresolved priors or incomplete
    symbol data could still push the count to two. Unknown is
    reported, never silently counted as not flagged.

Annotation only. Never blocks recording, never changes the main
ledger, threshold, sizing, or shadows A-G. Educational tool, not
advice.
"""
from datetime import date, datetime, timedelta

START_DATE = date(2026, 12, 28)
CLUSTER_VERSION = "h_clusters_v1_2026-12-25"
CLUSTERS = (
    ("index_semis", ("SPY", "QQQ", "IWM", "NVDA", "AMD", "MU")),
    ("aapl", ("AAPL",)),
    ("mega_tech", ("MSFT", "AMZN", "GOOGL", "META")),
    ("tsla", ("TSLA",)),
)
CLUSTER_OF = {symbol: cluster_id
              for cluster_id, members in CLUSTERS for symbol in members}
MEMBERS_OF = dict(CLUSTERS)
FLAG_MIN_PRIOR_OPEN = 2


def _parse_ts(value):
    if value is None or isinstance(value, datetime):
        return value
    return datetime.fromisoformat(value)


def _row_get(row, key):
    try:
        return row[key]
    except (KeyError, IndexError, TypeError):
        return getattr(row, key, None)


def cluster_exposure_annotation(symbol, direction, signal_ts, prior_rows,
                                data_complete=True):
    """Annotate one signal from earlier ledger rows.

    prior_rows: iterable of mappings/rows with symbol, direction,
    signal_ts, status and outcome_ts. Rows that are not earlier
    same-day same-cluster same-direction signals are ignored, so
    callers may pass the whole session. data_complete=False means
    some cluster symbol's bars/signals may be missing for this
    session, so a sub-threshold count cannot be trusted as False.
    """
    signal_ts = _parse_ts(signal_ts)
    cluster_id = CLUSTER_OF.get(symbol)
    base = {"cluster_id": cluster_id,
            "cluster_members": list(MEMBERS_OF.get(cluster_id, ())),
            "cluster_version": CLUSTER_VERSION,
            "data_complete": bool(data_complete)}
    if cluster_id is None:
        return {"qualifies": None,
                "reason": "symbol not in frozen shadow H clusters",
                **base}
    if signal_ts.date() < START_DATE:
        return {"qualifies": None,
                "reason": "before shadow H start 2026-12-28", **base}

    known_open = 0
    unresolved = 0
    prior_60m = 0
    same_timestamp = 0
    window_start = signal_ts - timedelta(minutes=60)
    for row in prior_rows:
        if _row_get(row, "direction") != direction:
            continue
        if CLUSTER_OF.get(_row_get(row, "symbol")) != cluster_id:
            continue
        ts = _parse_ts(_row_get(row, "signal_ts"))
        if ts is None or ts.date() != signal_ts.date():
            continue
        if ts == signal_ts:
            if _row_get(row, "symbol") != symbol:
                same_timestamp += 1
            continue  # the signal itself is not a concurrent prior
        if ts > signal_ts:
            continue
        if ts > window_start:
            prior_60m += 1
        outcome_ts = _parse_ts(_row_get(row, "outcome_ts"))
        if outcome_ts is not None:
            if outcome_ts > signal_ts:
                known_open += 1
        elif _row_get(row, "status") == "open":
            # Still unresolved in the ledger. With complete symbol
            # data and resolution run through the current bar, that
            # means genuinely still open, hence open at signal_ts.
            # With incomplete data it may be a stale resolution, so
            # it only counts as potentially open.
            if data_complete:
                known_open += 1
            else:
                unresolved += 1

    detail = {
        **base,
        "prior_open_count": known_open,
        "unresolved_prior_count": unresolved,
        "prior_60m_count": prior_60m,
        "same_timestamp_count": same_timestamp,
        "known_concurrent_incl_current": known_open + 1,
    }
    if known_open >= FLAG_MIN_PRIOR_OPEN:
        return {"qualifies": True,
                "reason": "at least third concurrent same-cluster "
                          "same-direction exposure",
                **detail}
    if known_open + unresolved >= FLAG_MIN_PRIOR_OPEN:
        return {"qualifies": None,
                "reason": "unresolved prior signals could reach the "
                          "flag threshold",
                **detail}
    if not data_complete:
        return {"qualifies": None,
                "reason": "cluster symbol data incomplete for this "
                          "session; missing prior signals possible",
                **detail}
    return {"qualifies": False,
            "reason": "fewer than two prior open same-cluster "
                      "same-direction signals",
            **detail}

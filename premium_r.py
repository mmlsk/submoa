"""Premium-adjusted R: what the executable long option would have done.

Step 2 of the Vibe-Trading borrow (2026-12-25). The forward ledger's
R is underlying-price R before premium, spread and theta. This module
records, at signal time, a snapshot of the suggested buy-only contract
(suggested expiry, strike nearest entry, Yahoo chain bid/ask/IV) and,
at outcome time, estimates the option's exit value so a parallel
premium R can sit beside underlying R. It never replaces underlying
R, never blocks or alters a signal, and earlier signals are never
reclassified: recording starts with the 2026-12-28 session.

Frozen model definition (change = new series, not a silent edit).
Amended once, on 2026-12-26 before the first recording, at
Mateusz's pick of Desk2Quant-audit step 1: the exit valuation rate
is the prior-close 1-month Treasury par yield instead of r=0
(r=0 biased CALL premium R down and PUT premium R up by roughly
3-5% of weekly ATM premium). No premium-R signal had recorded yet,
so the series starts clean; any later change is a new series.
  - Entry: buy at the snapshot ask (executable side, not mid).
  - Exit underlying price: entry + direction * risk * underlying R
    (TP1 price on a win, stop/gap price on a loss, session close on
    EOD — exactly what the ledger's R already encodes).
  - Exit option value: Black-Scholes (European, q=0) at the exit
    underlying price, entry IV held constant, time to the 16:00 ET
    expiry, r = prior-close 1-month Treasury par yield (3-month,
    then labelled constant 0.04, as fallbacks; rate, tenor and
    vintage stored on the snapshot — see treasury_rate.py), minus
    half the entry spread as the exit crossing cost, floored at 0.
  - premium_r = (exit value - ask) / ask. Risk unit is the premium
    paid, so the floor is -1.0 (option expires worthless).
  - Excluded, and labelled as excluded wherever reported: XTB
    markup/fees, FX, IV change between entry and exit, American
    early exercise, and any difference between Yahoo's delayed chain
    and XTB's executable quote. It is an estimate of cost drag, not
    a fill record.
Unknown stays unknown: no chain, no ask, crossed/locked-out quote or
missing IV records status='unknown' with the reason, never a
fabricated premium R.
"""
import math
from datetime import date, datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo

ET = ZoneInfo("America/New_York")
START_DATE = date(2026, 12, 28)  # first session recorded; no backfill


def _norm_cdf(x):
    return 0.5 * (1.0 + math.erf(x / math.sqrt(2.0)))


def bs_price(direction, spot, strike, years_to_expiry, iv, rate=0.0):
    """Black-Scholes European price, q=0. Intrinsic at expiry."""
    intrinsic = max(spot - strike, 0.0) if direction == "CALL" \
        else max(strike - spot, 0.0)
    if years_to_expiry <= 0 or iv is None or iv <= 0 or spot <= 0 \
            or strike <= 0:
        return intrinsic
    vol_sqrt_t = iv * math.sqrt(years_to_expiry)
    d1 = (math.log(spot / strike)
          + (rate + 0.5 * iv * iv) * years_to_expiry) / vol_sqrt_t
    d2 = d1 - vol_sqrt_t
    discounted_strike = strike * math.exp(-rate * years_to_expiry)
    if direction == "CALL":
        return spot * _norm_cdf(d1) - discounted_strike * _norm_cdf(d2)
    return discounted_strike * _norm_cdf(-d2) - spot * _norm_cdf(-d1)


def theta_per_day(direction, spot, strike, years_to_expiry, iv,
                  rate=0.0):
    """BS theta in premium points per calendar day (q=0)."""
    if years_to_expiry <= 0 or not iv or iv <= 0 or spot <= 0 \
            or strike <= 0:
        return None
    vol_sqrt_t = iv * math.sqrt(years_to_expiry)
    d1 = (math.log(spot / strike)
          + (rate + 0.5 * iv * iv) * years_to_expiry) / vol_sqrt_t
    d2 = d1 - vol_sqrt_t
    pdf = math.exp(-0.5 * d1 * d1) / math.sqrt(2.0 * math.pi)
    decay = -spot * pdf * iv / (2.0 * math.sqrt(years_to_expiry))
    carry = rate * strike * math.exp(-rate * years_to_expiry)
    theta = decay - carry * _norm_cdf(d2) if direction == "CALL" \
        else decay + carry * _norm_cdf(-d2)
    return round(theta / 365.0, 4)


# Rate fields stored on every snapshot. Callers pass the
# treasury_rate.fetch_rate dict; a missing one records the labelled
# constant fallback, never a silent r=0.
FALLBACK_RATE_INFO = {"status": "fallback", "rate": 0.04,
                      "tenor": "constant", "vintage_date": None,
                      "source": "treasury_par_yield",
                      "reason": "no rate supplied by caller"}


def _rate_fields(rate_info):
    info = rate_info or FALLBACK_RATE_INFO
    return {"risk_free_rate": info["rate"],
            "rate_status": info["status"],
            "rate_tenor": info.get("tenor"),
            "rate_vintage_date": info.get("vintage_date"),
            "rate_source": info.get("source"),
            "rate_reason": info.get("reason")}


def _years_to_expiry(expiry_date_str, at_et):
    expiry_dt = datetime.combine(
        date.fromisoformat(expiry_date_str), time(16, 0), tzinfo=ET)
    return max((expiry_dt - at_et).total_seconds(), 0.0) \
        / (365.0 * 86400.0)


def pick_contract(chain, direction, entry):
    """Contract nearest entry on the signal side, or None."""
    side = "calls" if direction == "CALL" else "puts"
    contracts = [c for c in chain.get(side) or [] if c.get("strike")]
    if not contracts:
        return None
    return min(contracts, key=lambda c: abs(float(c["strike"]) - entry))


def snapshot_from_chain(chain_result, symbol, direction, entry,
                        expiry_date_str, signal_ts_et, fetched_at=None,
                        rate_info=None):
    """Premium snapshot dict from a Yahoo options result payload.

    chain_result: the 'result' dict from iv_history.YahooOptions.chain
    (quote + options[0] for the requested expiry). Always returns a
    dict; status 'ok' only with a usable ask and IV.
    """
    fetched_at = fetched_at or datetime.now(timezone.utc)
    base = {"status": "unknown", "source": "yahoo_options_delayed",
            "symbol": symbol, "direction": direction,
            "expiry_date": expiry_date_str,
            "fetched_at_utc": fetched_at.isoformat(),
            "model": "buy at ask; BS exit at entry IV, r=prior-close "
                     "1Mo Treasury par yield, minus half entry "
                     "spread; excl. XTB markup/fees/FX/IV change",
            **_rate_fields(rate_info)}
    options = chain_result.get("options") or []
    if not options:
        return {**base, "reason": "empty options chain"}
    chain = options[0]
    # Yahoo stamps the chain's expiry as epoch seconds (UTC date).
    chain_expiry = chain.get("expirationDate")
    if chain_expiry:
        chain_date = datetime.fromtimestamp(
            chain_expiry, timezone.utc).date().isoformat()
        if chain_date != expiry_date_str:
            return {**base, "reason":
                    f"chain expiry {chain_date} != suggested "
                    f"{expiry_date_str}"}
    contract = pick_contract(chain, direction, entry)
    if contract is None:
        return {**base, "reason": "no contracts on signal side"}
    bid, ask = contract.get("bid"), contract.get("ask")
    iv = contract.get("impliedVolatility")
    spot = (chain_result.get("quote") or {}).get("regularMarketPrice")
    snap = {**base,
            "strike": float(contract["strike"]),
            "bid": float(bid) if bid is not None else None,
            "ask": float(ask) if ask is not None else None,
            "last_price": contract.get("lastPrice"),
            "iv": float(iv) if iv else None,
            "open_interest": contract.get("openInterest"),
            "volume": contract.get("volume"),
            "spot": float(spot) if spot else None,
            "contract_symbol": contract.get("contractSymbol")}
    if not ask or float(ask) <= 0:
        return {**snap, "reason": "no usable ask"}
    if bid is None or float(bid) < 0 or float(bid) > float(ask):
        return {**snap, "reason": "crossed or missing bid"}
    if not iv or not (0.01 < float(iv) < 3.0):
        return {**snap, "reason": "no usable IV"}
    mid = (float(bid) + float(ask)) / 2.0
    years = _years_to_expiry(expiry_date_str, signal_ts_et)
    snap.update({
        "status": "ok", "mid": round(mid, 4),
        "spread": round(float(ask) - float(bid), 4),
        "spread_pct_of_mid": round((float(ask) - float(bid)) / mid, 4)
        if mid > 0 else None,
        "theta_per_day": theta_per_day(
            direction, entry, snap["strike"], years, float(iv),
            rate=snap["risk_free_rate"]),
    })
    return snap


def fetch_snapshot(client, symbol, direction, entry, expiry_date_str,
                   signal_ts_et, cache=None, rate_info=None):
    """Snapshot via an iv_history.YahooOptions client; never raises.

    cache: optional dict shared across one scan pass, keyed by
    (symbol, expiry), so a wave of signals costs one chain fetch.
    """
    key = (symbol, expiry_date_str)
    if cache is not None and key in cache:
        cached = cache[key]
        if isinstance(cached, dict) and cached.get("status") == "unknown" \
                and "reason" in cached and "strike" not in cached:
            return dict(cached)
        return snapshot_from_chain(cached, symbol, direction, entry,
                                   expiry_date_str, signal_ts_et,
                                   rate_info=rate_info)
    try:
        # Resolve Yahoo's own expiry timestamp for the suggested
        # date (its epoch convention is not assumed to be UTC
        # midnight); an unlisted suggested expiry stays unknown.
        first = client.chain(symbol)
        expiry_ts = None
        for ts in first.get("expirationDates") or []:
            if datetime.fromtimestamp(ts, timezone.utc).date() \
                    .isoformat() == expiry_date_str:
                expiry_ts = ts
                break
        if expiry_ts is None:
            return {"status": "unknown",
                    "source": "yahoo_options_delayed",
                    "symbol": symbol, "direction": direction,
                    "expiry_date": expiry_date_str,
                    "fetched_at_utc":
                        datetime.now(timezone.utc).isoformat(),
                    "reason": "suggested expiry not listed on Yahoo",
                    **_rate_fields(rate_info)}
        chain = (first.get("options") or [{}])[0]
        result = first if chain.get("expirationDate") == expiry_ts \
            else client.chain(symbol, expiry_ts)
        if cache is not None:
            cache[key] = result
        return snapshot_from_chain(result, symbol, direction, entry,
                                   expiry_date_str, signal_ts_et,
                                   rate_info=rate_info)
    except Exception as exc:  # unknown, never fabricated
        unknown = {"status": "unknown",
                   "source": "yahoo_options_delayed",
                   "symbol": symbol, "direction": direction,
                   "expiry_date": expiry_date_str,
                   "fetched_at_utc":
                       datetime.now(timezone.utc).isoformat(),
                   "reason": f"{type(exc).__name__}: {exc}"}
        if cache is not None:
            cache[key] = unknown
        return unknown


def premium_r(snapshot, direction, entry, stop, underlying_r,
              outcome_ts_et):
    """Estimated premium R at outcome, or None when unknown."""
    if not snapshot or snapshot.get("status") != "ok":
        return None
    ask, bid = snapshot["ask"], snapshot["bid"]
    risk = abs(entry - stop)
    if ask <= 0 or risk <= 0:
        return None
    sign = 1 if direction == "CALL" else -1
    exit_spot = entry + sign * risk * underlying_r
    years = _years_to_expiry(snapshot["expiry_date"], outcome_ts_et)
    value = bs_price(direction, exit_spot, snapshot["strike"], years,
                     snapshot["iv"],
                     rate=snapshot.get("risk_free_rate") or 0.0)
    exit_value = max(value - (ask - bid) / 2.0, 0.0)
    return round((exit_value - ask) / ask, 4)

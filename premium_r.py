"""Premium-adjusted R: what the executable long option would have done.

Step 2 of the Vibe-Trading borrow (2026-12-25). The forward ledger's
R is underlying-price R before premium, spread and theta. This module
records, at signal time, a snapshot of the suggested long contract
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
  - Excluded from the headline, and labelled as excluded wherever
    reported: broker commissions/markup, FX, IV change between
    entry and exit, American early exercise, and any difference
    between Yahoo's delayed chain and the broker's executable
    quote. It is an estimate of cost drag, not a fill record.
Unknown stays unknown: no chain, no ask, crossed/locked-out quote or
missing IV records status='unknown' with the reason, never a
fabricated premium R.

Tier-1 measurement upgrade (picked 2026-12-29, recording from the
2026-12-30 session; definition premium_r_tier1_v3_2026-12-30).
Amended later on 2026-12-29, before the first Tier-1 recording,
when Mateusz made Freedom24 (Smart tariff, USD account) the main
SubMOA broker: the broker-cost parallel below therefore prices
Freedom24's US-options commission, with the previously planned
XTB markup parallel kept only as a labelled comparison. No Tier-1
row had recorded yet, so the series still starts clean.
Measurement only: signal generation, threshold, shadows and the
headline premium-R estimate are unchanged, and earlier snapshots
keep their v1 fields (new fields are absent, never backfilled).
From the start date each ok snapshot also records entry Greeks
(delta/gamma/theta/vega), premium as % of entry, moneyness, TP1/SL
distance in premium units, expiry breakeven and required move (in
price, ATR and premium units), expected move to expiry, and a
put-call parity staleness check (ok/degraded/unknown — degraded
never suppresses the snapshot; American exercise and dividends can
legitimately move parity, so it is a quality flag, not a verdict).
At outcome, four labelled parallel estimates join the headline:
Freedom24 Smart commission-adjusted (USD 0.65 per contract on buy
and sell, standard 100-share multiplier, no per-order fee, USD
account so no FX leg), XTB markup-adjusted as a comparison (0.25%
on buy and sell), and IV-shock scenarios (exit IV -/+ 5 vol
points). The headline stays the continuity series; scenarios are
stored in their own columns.

Solved implied volatility (approved 2027-01-01; definition
solved_iv_v1_2027-01-04, recording from SOLVED_IV_START_DATE, the
first session strictly after the merge; that date is the owner's
decision). Yahoo's impliedVolatility field is unusable for the ETFs'
short-dated contracts (about 5% where the market implied 27-37%,
strategy review 2026-12-31). From the start date each snapshot that
has a picked contract also records the volatility solved back from
the option's own price: bisection on bs_price between 0.1% and
500%, stopping when the interval is under 1e-6. The price is the
mid of bid and ask, only when both are above zero and not crossed;
there is no last-price fallback (its time is not synchronous with
the spot). Spot is the chain's quote, else the signal entry,
labelled. The time is the fetch time, when the quote was taken.
A price at or below the 0.1% price (including below intrinsic)
records below_floor, at or above the 500% price above_ceiling, with
no value. Under 15 regular-session minutes left records unknown.
The value is recorded under two clocks, each labelled:
  - trading: regular-session minutes left to the expiry-day close
    divided by 252 x 390 (holidays and early closes from
    live_forward). It gives overnight and weekend variance zero
    weight, so a next-day or over-weekend value is overstated by
    it, as the calendar clock understates it. No overnight weight
    is invented.
  - calendar: seconds to 16:00 ET on expiry day / 365 days, the
    clock the headline already uses (headline_iv_clock).
Neither is on the scale of VIX or of Yahoo's field; never pool or
compare them. At outcome a new parallel, premium_r_solved_iv, uses
the same model as the headline (buy at ask, minus half the spread)
with the exit valued at the trading-clock solved IV on the trading
clock. It is an annotation in its own column, never pooled with the
headline premium R. Every existing key, the headline, the Tier-1
scenarios and DEFINITION_VERSION are unchanged; earlier snapshots
get no new keys (no backfill). The option's last trade time and the
spot quote time are stored separately when the chain gives them:
Yahoo gives no bid/ask timestamp, and its option quotes lag.
"""
import math
from datetime import date, datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo

ET = ZoneInfo("America/New_York")
START_DATE = date(2026, 12, 28)  # first session recorded; no backfill
TIER1_START_DATE = date(2026, 12, 30)
DEFINITION_VERSION = "premium_r_tier1_v3_2026-12-30"
# Solved IV (see header). The start date is the owner's decision:
# the first session strictly after the merge date.
SOLVED_IV_START_DATE = date(2027, 1, 4)
SOLVED_IV_DEFINITION = "solved_iv_v1_2027-01-04"
SOLVED_IV_LOW, SOLVED_IV_HIGH = 0.001, 5.0
SOLVED_IV_TOLERANCE = 1e-6
SOLVED_IV_MAX_ITERATIONS = 100
SOLVED_IV_MIN_MINUTES = 15
TRADING_MINUTES_PER_YEAR = 252 * 390
TRADING_CLOCK = "trading_minutes_252x390"
CALENDAR_CLOCK = "calendar_365d_to_1600_et"
# Main execution venue from 2026-12-29 (Mateusz): Freedom24,
# Smart tariff, USD account. US stock options: USD 0.65 per
# contract, no per-order commission (fee schedule effective
# 2026-08-19, checked 2026-12-29). Standard contracts cover 100
# shares, so the per-share commission in premium units is 0.0065.
MAIN_BROKER = "Freedom24 Smart (USD)"
FREEDOM24_OPTION_COMMISSION_PER_CONTRACT = 0.65
OPTION_CONTRACT_MULTIPLIER = 100
FREEDOM24_COMMISSION_PER_SHARE = (
    FREEDOM24_OPTION_COMMISSION_PER_CONTRACT
    / OPTION_CONTRACT_MULTIPLIER)
XTB_MARKUP = 0.0025  # comparison only; standard/maximum from 2026-12-30
IV_SHOCK = 0.05       # +/- 5 vol points scenario
PARITY_TOLERANCE_PCT = 0.001  # of spot, beyond bid/ask bounds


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


def greeks(direction, spot, strike, years_to_expiry, iv, rate=0.0):
    """Entry Greeks (BS, q=0). Vega per 1 vol point, theta per day.

    Returns None values (never fabricated) when inputs are unusable;
    at/past expiry delta collapses to intrinsic slope and the rest
    are None.
    """
    out = {"delta": None, "gamma": None, "theta_per_day": None,
           "vega_per_vol_point": None}
    if not iv or iv <= 0 or spot <= 0 or strike <= 0:
        return out
    if years_to_expiry <= 0:
        if direction == "CALL":
            out["delta"] = 1.0 if spot > strike else 0.0
        else:
            out["delta"] = -1.0 if spot < strike else 0.0
        return out
    vol_sqrt_t = iv * math.sqrt(years_to_expiry)
    d1 = (math.log(spot / strike)
          + (rate + 0.5 * iv * iv) * years_to_expiry) / vol_sqrt_t
    pdf = math.exp(-0.5 * d1 * d1) / math.sqrt(2.0 * math.pi)
    delta = _norm_cdf(d1) if direction == "CALL" \
        else _norm_cdf(d1) - 1.0
    out.update({
        "delta": round(delta, 4),
        "gamma": round(pdf / (spot * vol_sqrt_t), 6),
        "theta_per_day": theta_per_day(direction, spot, strike,
                                       years_to_expiry, iv,
                                       rate=rate),
        "vega_per_vol_point": round(
            spot * pdf * math.sqrt(years_to_expiry) / 100.0, 4),
    })
    return out


def parity_check(chain, strike, spot, years_to_expiry, rate):
    """Put-call parity staleness check at the snapshot strike.

    European no-dividend parity: C - P = S - K e^{-rT}. Using bid/ask
    bounds, the theoretical value should lie inside
    [call_bid - put_ask, call_ask - put_bid] (plus a small tolerance
    for nonsynchronous delayed quotes). Outside = 'degraded' (stale
    or inconsistent chain; American exercise/dividends can also move
    it, so degraded is a quality flag, never a suppression).
    Missing opposite contract or quotes = 'unknown' with reason.
    """
    def _contract(side):
        for c in chain.get(side) or []:
            if c.get("strike") and float(c["strike"]) == float(strike):
                return c
        return None
    call, put = _contract("calls"), _contract("puts")
    if call is None or put is None:
        return {"parity_status": "unknown",
                "parity_reason": "no opposite contract at strike"}
    quotes = [call.get("bid"), call.get("ask"),
              put.get("bid"), put.get("ask")]
    if any(q is None or float(q) < 0 for q in quotes) or not spot:
        return {"parity_status": "unknown",
                "parity_reason": "missing parity quotes or spot"}
    cb, ca, pb, pa = (float(q) for q in quotes)
    if cb > ca or pb > pa:
        return {"parity_status": "degraded",
                "parity_reason": "crossed quote on parity pair"}
    theoretical = spot - strike * math.exp(-rate * years_to_expiry)
    low, high = cb - pa, ca - pb
    tolerance = max(0.02, PARITY_TOLERANCE_PCT * spot)
    violation = max(low - theoretical, theoretical - high, 0.0)
    call_mid, put_mid = (cb + ca) / 2.0, (pb + pa) / 2.0
    implied_forward = strike + math.exp(rate * years_to_expiry) \
        * (call_mid - put_mid)
    return {
        "parity_status": "ok" if violation <= tolerance
        else "degraded",
        "parity_theoretical": round(theoretical, 4),
        "parity_bounds": [round(low, 4), round(high, 4)],
        "parity_violation": round(violation, 4),
        "parity_tolerance": round(tolerance, 4),
        "implied_forward": round(implied_forward, 4),
        "forward_deviation_pct": round(
            implied_forward / (spot * math.exp(
                rate * years_to_expiry)) - 1.0, 6),
    }


def _tier1_fields(chain, direction, entry, strike, ask, iv, years,
                  rate, spot, trade_plan):
    """Tier-1 measurement fields for an ok snapshot (see header)."""
    plan = trade_plan or {}
    stop, tp1, atr = plan.get("stop"), plan.get("tp1"), plan.get("atr")
    sign = 1 if direction == "CALL" else -1
    breakeven = strike + ask if direction == "CALL" else strike - ask
    required_move = sign * (breakeven - entry)
    fields = {
        "definition_version": DEFINITION_VERSION,
        **greeks(direction, entry, strike, years, iv, rate=rate),
        "premium_pct_of_entry": round(ask / entry, 6)
        if entry else None,
        "moneyness": round(strike / entry, 6) if entry else None,
        "breakeven_price": round(breakeven, 4),
        "required_move": round(required_move, 4),
        "required_move_in_premium": round(required_move / ask, 4)
        if ask else None,
        "required_move_atr": round(required_move / atr, 4)
        if atr else None,
        "expected_move_to_expiry": round(
            entry * iv * math.sqrt(years), 4) if years > 0 else 0.0,
        "tp1_distance": round(sign * (tp1 - entry), 4)
        if tp1 is not None else None,
        "sl_distance": round(sign * (entry - stop), 4)
        if stop is not None else None,
    }
    fields["tp1_distance_in_premium"] = round(
        fields["tp1_distance"] / ask, 4) \
        if fields["tp1_distance"] is not None and ask else None
    fields["sl_distance_in_premium"] = round(
        fields["sl_distance"] / ask, 4) \
        if fields["sl_distance"] is not None and ask else None
    fields["tp1_covers_breakeven"] = (
        fields["tp1_distance"] >= required_move
        if fields["tp1_distance"] is not None else None)
    fields.update(parity_check(chain, strike, spot or entry, years,
                               rate))
    return fields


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


def _session_calendar():
    """(is_session_day, close_minutes, label) from live_forward.

    Imported lazily: live_forward imports this module. If that import
    fails the clock falls back to weekdays with a 16:00 close and says
    so in its label, never silently.
    """
    try:
        import live_forward as lf
        return (lambda d: d.weekday() < 5 and d not in lf.MARKET_HOLIDAYS,
                lf.session_close_minutes, TRADING_CLOCK)
    except Exception:
        return (lambda d: d.weekday() < 5, lambda d: 16 * 60,
                TRADING_CLOCK + "_weekday_fallback")


def trading_minutes_left(expiry_date_str, at_et, calendar=None):
    """Regular-session minutes from at_et to the expiry-day close.

    Sessions open 09:30 ET and close at 16:00 (13:00 on early-close
    days). Nights, weekends and holidays count zero. Returns
    (minutes, clock label).
    """
    is_session, close_minutes, label = calendar or _session_calendar()
    at_et = at_et.astimezone(ET)
    expiry = date.fromisoformat(expiry_date_str)
    now_min = at_et.hour * 60 + at_et.minute + at_et.second / 60.0 \
        + at_et.microsecond / 60e6
    minutes, day = 0.0, at_et.date()
    while day <= expiry:
        if is_session(day):
            open_min, close_min = 9 * 60 + 30, close_minutes(day)
            start = max(open_min, now_min) if day == at_et.date() \
                else open_min
            minutes += max(close_min - start, 0.0)
        day += timedelta(days=1)
    return minutes, label


def solve_iv(direction, price, spot, strike, years_to_expiry, rate=0.0):
    """Implied volatility from an option price by bisection on bs_price.

    Returns (iv, status): status 'ok' with the volatility rounded to
    six places, or None with 'below_floor' (price at or below the
    SOLVED_IV_LOW price, which includes below intrinsic),
    'above_ceiling' (at or above the SOLVED_IV_HIGH price) or
    'unknown' (unusable inputs).
    """
    if price is None or spot is None or strike is None \
            or years_to_expiry is None or years_to_expiry <= 0 \
            or price <= 0 or spot <= 0 or strike <= 0:
        return None, "unknown"
    low, high = SOLVED_IV_LOW, SOLVED_IV_HIGH
    if price <= bs_price(direction, spot, strike, years_to_expiry, low,
                         rate=rate):
        return None, "below_floor"
    if price >= bs_price(direction, spot, strike, years_to_expiry,
                         high, rate=rate):
        return None, "above_ceiling"
    for _ in range(SOLVED_IV_MAX_ITERATIONS):
        if high - low <= SOLVED_IV_TOLERANCE:
            break
        middle = (low + high) / 2.0
        if bs_price(direction, spot, strike, years_to_expiry, middle,
                    rate=rate) < price:
            low = middle
        else:
            high = middle
    return round((low + high) / 2.0, 6), "ok"


def _epoch_utc(value):
    try:
        return datetime.fromtimestamp(float(value),
                                      timezone.utc).isoformat()
    except (TypeError, ValueError, OverflowError, OSError):
        return None


def _solved_iv_fields(chain_result, snap, direction, entry, fetched_at,
                      calendar=None):
    """Solved-IV annotation keys for a snapshot with a picked contract."""
    chain = (chain_result.get("options") or [{}])[0]
    contract = pick_contract(chain, direction, entry) or {}
    quote = chain_result.get("quote") or {}
    at_et = fetched_at.astimezone(ET)
    rate = snap.get("risk_free_rate") or 0.0
    fields = {
        "solved_iv_definition": SOLVED_IV_DEFINITION,
        "headline_iv_clock": CALENDAR_CLOCK,
        "solved_iv_at_et": at_et.isoformat(),
        "option_last_trade_utc": _epoch_utc(contract.get("lastTradeDate")),
        "spot_quote_time_utc": _epoch_utc(quote.get("regularMarketTime")),
        "solved_iv_rate": rate,
        "solved_iv_price": None, "solved_iv_price_source": None,
        "solved_iv_spot": None, "solved_iv_spot_source": None,
        "solved_iv_trading": None, "solved_iv_trading_bid": None,
        "solved_iv_trading_ask": None,
        "solved_iv_trading_status": "unknown",
        "solved_iv_trading_clock": None,
        "solved_iv_trading_minutes_left": None,
        "solved_iv_trading_years": None,
        "solved_iv_calendar": None,
        "solved_iv_calendar_status": "unknown",
        "solved_iv_calendar_clock": CALENDAR_CLOCK,
        "solved_iv_calendar_years": None,
        "solved_iv_reason": None,
    }
    bid, ask = snap.get("bid"), snap.get("ask")
    if bid is None or ask is None or bid <= 0 or ask <= 0:
        fields["solved_iv_reason"] = "no bid and ask above zero"
        return fields
    if bid > ask:
        fields["solved_iv_reason"] = "crossed quote"
        return fields
    spot, spot_source = snap.get("spot"), "chain_quote"
    if not spot:
        spot, spot_source = entry, "signal_entry"
    mid = (bid + ask) / 2.0
    minutes, clock = trading_minutes_left(snap["expiry_date"], at_et,
                                          calendar=calendar)
    trading_years = minutes / TRADING_MINUTES_PER_YEAR
    calendar_years = _years_to_expiry(snap["expiry_date"], at_et)
    fields.update({
        "solved_iv_price": round(mid, 4), "solved_iv_price_source": "mid",
        "solved_iv_spot": spot, "solved_iv_spot_source": spot_source,
        "solved_iv_trading_clock": clock,
        "solved_iv_trading_minutes_left": round(minutes, 2),
        "solved_iv_trading_years": round(trading_years, 8),
        "solved_iv_calendar_years": round(calendar_years, 8),
    })
    if minutes < SOLVED_IV_MIN_MINUTES:
        fields["solved_iv_reason"] = (
            f"under {SOLVED_IV_MIN_MINUTES} regular-session minutes "
            f"to expiry")
        return fields
    strike = snap["strike"]
    iv, status = solve_iv(direction, mid, spot, strike, trading_years,
                          rate)
    fields["solved_iv_trading"], fields["solved_iv_trading_status"] = \
        iv, status
    fields["solved_iv_trading_bid"] = solve_iv(
        direction, bid, spot, strike, trading_years, rate)[0]
    fields["solved_iv_trading_ask"] = solve_iv(
        direction, ask, spot, strike, trading_years, rate)[0]
    iv, status = solve_iv(direction, mid, spot, strike, calendar_years,
                          rate)
    fields["solved_iv_calendar"], fields["solved_iv_calendar_status"] = \
        iv, status
    return fields


def snapshot_from_chain(chain_result, symbol, direction, entry,
                        expiry_date_str, signal_ts_et, fetched_at=None,
                        rate_info=None, trade_plan=None):
    """Premium snapshot dict, plus solved IV from its start session.

    The existing snapshot is built first and left exactly as it was;
    the solved-IV keys are only appended, and a failure there records
    solved_iv_error instead, never losing the snapshot.
    """
    fetched_at = fetched_at or datetime.now(timezone.utc)
    snap = _snapshot_core(chain_result, symbol, direction, entry,
                          expiry_date_str, signal_ts_et,
                          fetched_at=fetched_at, rate_info=rate_info,
                          trade_plan=trade_plan)
    if signal_ts_et.date() >= SOLVED_IV_START_DATE and "strike" in snap:
        try:
            snap.update(_solved_iv_fields(chain_result, snap, direction,
                                          entry, fetched_at))
        except Exception as exc:  # annotation failure never loses
            snap["solved_iv_definition"] = SOLVED_IV_DEFINITION
            snap["solved_iv_trading_status"] = "unknown"
            snap["solved_iv_calendar_status"] = "unknown"
            snap["solved_iv_error"] = f"{type(exc).__name__}: {exc}"
    return snap


def _snapshot_core(chain_result, symbol, direction, entry,
                   expiry_date_str, signal_ts_et, fetched_at=None,
                   rate_info=None, trade_plan=None):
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
                     "spread; headline excl. broker commissions/"
                     "markup/FX/IV change; Freedom24-commission, "
                     "XTB-markup comparison and IV-shock parallels "
                     "from 2026-12-30",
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
    # Tier-1 fields only from their start session; earlier snapshots
    # keep the v1 field set exactly (no backfill, no mixing).
    if signal_ts_et.date() >= TIER1_START_DATE:
        try:
            snap.update(_tier1_fields(
                chain, direction, entry, snap["strike"], float(ask),
                float(iv), years, snap["risk_free_rate"],
                snap.get("spot"), trade_plan))
        except Exception as exc:  # annotation failure never loses
            snap["definition_version"] = DEFINITION_VERSION  # the snap
            snap["tier1_error"] = f"{type(exc).__name__}: {exc}"
    return snap


def fetch_snapshot(client, symbol, direction, entry, expiry_date_str,
                   signal_ts_et, cache=None, rate_info=None,
                   trade_plan=None):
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
                                   rate_info=rate_info,
                                   trade_plan=trade_plan)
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
                                   rate_info=rate_info,
                                   trade_plan=trade_plan)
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


def _exit_value(snapshot, direction, entry, stop, underlying_r,
                outcome_ts_et, iv=None):
    ask, bid = snapshot["ask"], snapshot["bid"]
    risk = abs(entry - stop)
    sign = 1 if direction == "CALL" else -1
    exit_spot = entry + sign * risk * underlying_r
    years = _years_to_expiry(snapshot["expiry_date"], outcome_ts_et)
    value = bs_price(direction, exit_spot, snapshot["strike"], years,
                     snapshot["iv"] if iv is None else iv,
                     rate=snapshot.get("risk_free_rate") or 0.0)
    return max(value - (ask - bid) / 2.0, 0.0)


def premium_r(snapshot, direction, entry, stop, underlying_r,
              outcome_ts_et):
    """Estimated premium R at outcome, or None when unknown.

    Headline continuity series: unchanged by Tier 1 (excl. broker
    commissions/markup, FX and IV change, as labelled since
    2026-12-28).
    """
    if not snapshot or snapshot.get("status") != "ok":
        return None
    ask = snapshot["ask"]
    if ask <= 0 or abs(entry - stop) <= 0:
        return None
    exit_value = _exit_value(snapshot, direction, entry, stop,
                             underlying_r, outcome_ts_et)
    return round((exit_value - ask) / ask, 4)


def premium_r_scenarios(snapshot, direction, entry, stop,
                        underlying_r, outcome_ts_et):
    """Tier-1 parallel estimates at outcome (labelled scenarios).

    Only for snapshots carrying the Tier-1 definition version;
    earlier rows return all-None (never retro-computed into the
    ledger). Freedom24-adjusted: USD 0.65 per contract on buy and
    sell (0.0065 per share at the standard 100-share multiplier;
    no per-order fee; USD account, so no FX leg), risk unit =
    premium plus entry commission; a worthless exit is floored at
    zero received rather than charged a sale commission on nothing.
    Markup-adjusted: 0.25% XTB markup on buy and sell, kept as a
    comparison only. IV shocks: exit valued at entry IV -/+ 5 vol
    points, no broker cost, headline spread deduction kept.
    """
    none = {"premium_r_freedom24_adj": None,
            "premium_r_markup_adj": None,
            "premium_r_iv_minus5": None,
            "premium_r_iv_plus5": None}
    if not snapshot or snapshot.get("status") != "ok" \
            or snapshot.get("definition_version") \
            != DEFINITION_VERSION:
        return none
    ask = snapshot["ask"]
    if ask <= 0 or abs(entry - stop) <= 0:
        return none
    exit_value = _exit_value(snapshot, direction, entry, stop,
                             underlying_r, outcome_ts_et)
    commission = FREEDOM24_COMMISSION_PER_SHARE
    paid_f24 = ask + commission
    received_f24 = max(exit_value - commission, 0.0)
    paid = ask * (1.0 + XTB_MARKUP)
    received = exit_value * (1.0 - XTB_MARKUP)
    out = {
        "premium_r_freedom24_adj": round(
            max((received_f24 - paid_f24) / paid_f24, -1.0), 4),
        "premium_r_markup_adj": round(
            max((received - paid) / paid, -1.0), 4),
    }
    for key, shock in (("premium_r_iv_minus5", -IV_SHOCK),
                       ("premium_r_iv_plus5", IV_SHOCK)):
        shocked_iv = max(snapshot["iv"] + shock, 0.01)
        value = _exit_value(snapshot, direction, entry, stop,
                            underlying_r, outcome_ts_et,
                            iv=shocked_iv)
        out[key] = round(max((value - ask) / ask, -1.0), 4)
    return out


def premium_r_solved_iv(snapshot, direction, entry, stop, underlying_r,
                        outcome_ts_et, calendar=None):
    """Parallel premium R with the exit valued at the solved IV.

    Same model as the headline (buy at ask, exit underlying from the
    ledger's R, minus half the entry spread, floored at 0), but the
    exit uses the trading-clock solved IV on the trading clock. An
    annotation in its own column, never pooled with premium_r. None
    unless the snapshot carries this definition and an ok solve.
    """
    if not snapshot or snapshot.get("solved_iv_definition") \
            != SOLVED_IV_DEFINITION \
            or snapshot.get("solved_iv_trading_status") != "ok":
        return None
    ask, bid = snapshot.get("ask"), snapshot.get("bid")
    if not ask or ask <= 0 or bid is None or abs(entry - stop) <= 0:
        return None
    sign = 1 if direction == "CALL" else -1
    exit_spot = entry + sign * abs(entry - stop) * underlying_r
    minutes, _ = trading_minutes_left(snapshot["expiry_date"],
                                      outcome_ts_et, calendar=calendar)
    value = bs_price(direction, exit_spot, snapshot["strike"],
                     minutes / TRADING_MINUTES_PER_YEAR,
                     snapshot["solved_iv_trading"],
                     rate=snapshot.get("solved_iv_rate") or 0.0)
    exit_value = max(value - (ask - bid) / 2.0, 0.0)
    return round((exit_value - ask) / ask, 4)

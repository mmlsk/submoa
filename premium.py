"""Premium-selling / EV layer learned from options-income guide (2026-12-16).

Shadow/research only. Written when XTB (buy-only options) was the
execution venue, so cash-secured puts, covered calls, credit spreads
and iron condors were not executable and the mathematics was inverted
for a long-premium buyer. From 2026-12-29 the main SubMOA broker is
Freedom24 (Smart, USD), where listed US options and multi-leg orders
exist in principle; account options permission/margin for short legs
is unverified, and this module still only gates long-premium trades
by expected value, IV rank and sizing. Short-premium structures stay
unimplemented until Mateusz picks a versioned shadow for them.
"""
import math

def expected_move(spot, iv, dte):
    """1-sigma expected move: spot * IV * sqrt(dte/365)."""
    if spot <= 0 or iv <= 0 or dte <= 0: return 0.0
    return spot * iv * math.sqrt(dte / 365.0)

def iv_rank(current_iv, iv_history):
    """IV rank 0-100 vs trailing history; None if insufficient data."""
    h = [x for x in iv_history if x and x > 0]
    if len(h) < 20 or max(h) == min(h): return None
    return round(100 * (current_iv - min(h)) / (max(h) - min(h)), 1)

def expected_value(win_prob, win_r, loss_r=1.0):
    """EV in R. Win rate alone is meaningless without payoff."""
    return win_prob * win_r - (1 - win_prob) * loss_r

def kelly_fraction(win_prob, win_r, loss_r=1.0, cap=0.02, fraction=0.25):
    """Quarter-Kelly, hard-capped. Negative edge -> 0."""
    if win_r <= 0: return 0.0
    b = win_r / loss_r
    k = win_prob - (1 - win_prob) / b
    return round(max(0.0, min(cap, fraction * k)), 4)

def premium_gate(iv_rank_value, dte, earnings_within=False):
    """Long premium only when IV is not rich and no earnings crush ahead.
    Returns (allowed, reason). Selling premium would invert the IV rule,
    Short-premium structures are not implemented in SubMOA; see the
    module header for the Freedom24 permission caveat."""
    if earnings_within:
        return False, "earnings inside holding window: IV-crush risk"
    if iv_rank_value is not None and iv_rank_value > 70:
        return False, f"IV rank {iv_rank_value} rich: long premium overpays theta"
    if dte < 0:
        return False, "expired"
    # 0DTE (SPY/QQQ/IWM same-day) is allowed: it is the scanner's core
    # index contract, not an expired one. Theta is extreme, but that is
    # a sizing/exit warning, not a gate block.
    if iv_rank_value is None:
        return True, "ok (IV rank unknown: no Yahoo history or Mboum snapshot yet)"
    return True, "ok"

def earnings_within_window(signal_date, expiry_date, earnings_date):
    """True when a print falls after the signal and on/before expiry.

    A signal pointed at a Friday weekly that crosses a Thursday
    after-close print (e.g. MU 2026-12-17 -> exp 2026-12-18) carries
    IV-crush risk even though the underlying signal is intraday.
    Same-day 0DTE expiring before an after-close print is not blocked
    by a print dated that day only if expiry is that day and the print
    is after the close; callers pass the print date, so treat
    earnings_date == expiry_date as within (conservative)."""
    if earnings_date is None:
        return False
    return signal_date <= earnings_date <= expiry_date

def exit_plan(entry_premium, take_profit_pct=0.5, stop_loss_pct=1.0):
    """Plan exits before entry: close at +50% of premium or -100% (max loss)."""
    return {"take_profit_premium": round(entry_premium * (1 + take_profit_pct), 4),
            "max_loss_premium": round(entry_premium * stop_loss_pct, 4)}

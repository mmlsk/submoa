# OUTLIER Threads post — potential use in Sniper (2026-12-26)

Source: @7he_reason Threads post, 2026-12-25. Instruction: use the 10-minute
(15-minute free version) and hourly charts. Five TradingView scripts by
thereason2408: Smart Clouds, Levels, Pulse, Earnings Casino, Sky.
No instrument, sample, backtest or track record in the post. Script pages
disclose concepts; Smart Clouds and Earnings Casino disclose no formulas or
thresholds, Pulse discloses concepts without thresholds, Levels is the most
transparent. Nothing here is evidence of edge; the question is only which
variables are new to Sniper, computable on free Yahoo 5m data, and falsifiable
as a shadow annotation.

## What Sniper already has

13-component score (structure, BOS/MSS, EMA 9/20, VWAP, ORB-15, momentum
flip, liquidity sweep, FVG, supply/demand, volume profile, PDH/PDL, open
price, HTF 15m/1H bias), 15-minute throttle, structural TP ladder, shadows
A–H (score, time window, ticker subset, premium/earnings gate, break-retest
vs PMH/PDH, pre-open GEX wall, retrace+FVG, cluster exposure), data-quality
record and premium-adjusted R from 2026-12-28. Audit of 2026-12-15: VWAP,
HTF, Open Price and Volume Profile points present in 205/205 signals —
component inflation is the known failure mode, so any new trend-aligned
variable must prove it is not another constant.

## Script by script

### Smart Clouds — mostly duplicate trend, one management idea
Ripster-style EMA clouds (published pairs 8/9, 5/12, 34/50, 72/89, 180/200 on
hl2; 34/50 is the trend/risk cloud) expanded into WAIT / BUILD / BREAKOUT /
HOLD / TRIM / CUT states with MTF confirmation and invalidation levels.
Frequency diagnostic on the 182 forward signals (our definitions, completed
bars, no R computed): price was on the signal side of the 15m 34/50 cloud in
180/182 signals and of the 1H cloud in 163/182 (6 inside, 13 against); the
existing HTF component already scores full 0.5 in 173/182. Cloud alignment
as entry points would be another constant. The genuinely different piece is
the state machine for managing an open position (TRIM/CUT), but Sniper's
ledger outcome is fixed TP1/SL/EOD with no partials, so that is an exit-model
change needing its own shadow simulation, not an entry annotation — and the
state definitions are undisclosed. Verdict: no entry use; exit-state idea
parked until/unless partial exits are modelled.

### Levels — already in Sniper; headroom is mostly empty
Session VWAP, OR15, PDH/PDL, PMH/PML, daily open are already score
components, shadow E levels or TP-ladder levels. OR30 and nearest-level
headroom are the only additions. Diagnostic: excluding high/low-of-day-so-far,
only 33/182 signals had any Levels-script level still ahead of entry
(trend signals have usually already cleared OR/PD/PM/VWAP/open); including
HOD/LOD, the nearest level ahead was the session extreme in 166/181 cases,
which the TP ladder already handles as breakout continuation. Day-type
classification duplicates the chop gate + shadow B time window. Verdict:
display context at most; no shadow.

### Pulse — the one new variable family
Time-of-day RVOL (volume vs same slot in recent sessions), buyer/seller
split estimated from close location in the bar range, climax (very heavy
volume) and absorption (heavy volume, narrow range) marks. Sniper's volume
profile measures where volume traded, not whether participation at the
signal bar is abnormal for that time of day — this is genuinely missing.
Pace projection uses the forming bar and is rejected for a confirmed-only
engine (repaint/intrabar recording risk).
Diagnostic (our definitions, trailing 15m ending at the signal bar vs the
same slot over the prior 10 sessions, Yahoo 5m, all 182 signals matched,
no R computed): RVOL median 0.98, ≥1.5 in 35/182, ≥2.0 in 16/182;
10-bar directional close-location share median 0.60, ≥0.55 in 125/182;
both together 25/182 (13.7%, ~2.8/day at the recent signal rate);
absorption proxy (RVOL ≥1.5 and signal range <0.7 ATR) only 9/182 — too
rare to be a primary flag. Caveat found in the data: Yahoo prints
zero-volume bars after early closes (944 zero-volume regular bars in the
1-month window, concentrated after 13:00 ET), so baselines must exclude
zero-volume/early-close slots or afternoon RVOL inflates after holidays.
No signal bar itself had zero volume.

### Earnings Casino — already covered, wrong horizon
Expected move, strategy choice (calls/puts/straddles/stand aside), conviction
HUD. Sniper shadow D already blocks earnings inside the holding window and
gates IV rank; expected-move maths exists in premium.py. A straddle is
executable at buy-only XTB as two buys, but it is a different trade from a
directional intraday signal, earnings events in the 12-name universe are
rare, and no formula/threshold is disclosed. Verdict: no use in Sniper;
earnings prep sheets remain the right home for this.

### Sky — theme only
34/50 cloud state as a galaxy backdrop; explicitly no buy/sell signals.
At most a Signal Desk colour motif. No measurement value beyond Smart
Clouds. Verdict: skip.

## Proposed shadow J (Pulse participation) — offered, not implemented

Shadow I stays reserved for the correlation-regime candidate from the
Vibe-Trading audit, so this is J.

- Annotation at signal recording time only; main ledger, 9/13 threshold,
  sizing and shadows A–H unchanged; earlier signals not reclassified.
- Inputs from bars the scanner already fetches (free Yahoo 5m, ~1 month):
  trailing-15m volume ending at the signal bar; baseline = mean of the same
  trailing-15m slot over the prior 10 sessions, excluding zero-volume and
  early-close slots; 10-bar volume-weighted close-location share in the
  signal direction; signal range/ATR. Raw values stored.
- One pre-stated hypothesis: participation-confirmed signals (RVOL ≥ 1.5
  and directional share ≥ 0.55) have higher expectancy than other evaluated
  signals. Mechanism: a long-premium intraday signal needs sponsorship to
  move before theta; quiet drift is what the premium buyer cannot afford.
  The rival reading (high RVOL = climax/exhaustion) is exactly what the
  shadow will settle; absorption/climax proxies are stored descriptively
  with no second hypothesis.
- Unknown (distinct from not qualifying): fewer than 5 usable prior
  sessions for the slot, zero-volume signal window, or missing bars.
- Judged after ≥30 sessions and ≥50 qualifying signals, grouped by
  day/cluster, reporting evaluated / qualifying / unknown beside the
  untouched main ledger. No score points and no gate unless the shadow
  earns it out-of-sample.
- Timeframe note: the post's 10m/1H instruction is not adopted. Switching
  Sniper's bar size would break ledger comparability; the variable is
  adapted to the 5m signal bar with a trailing-15m participation window.

Research/education only; no performance claim for any OUTLIER script.

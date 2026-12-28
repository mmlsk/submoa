# Sniper Pine parity audit — 2026-12-26 (OpenBar step 2)

Scope: `~/workspace/sniper-rebuild/sniper_rebuild.pine` (683 lines, Pine v6)
vs `~/workspace/sniper-rebuild/scanner.py` (905 lines, the Python scanner
that runs the forward test), plus a static check of the Pine script against
OpenBar's supported-name registry (`docs/pine-compatibility.md` at commit
`29fa77b5bf888fe5cd10a7a1ee993df03159198e`, read as text from GitHub; the
/tmp clone was gone in this session).

**No Pine was executed.** No OpenBar code was run, built or installed, and
no TradingView compile was performed. Everything below is static reading.
"Supported" means only that OpenBar's registry lists the name; argument
names, types and semantics are not documented in that registry and remain
unverified.

Shimmed copy: `~/workspace/sniper-rebuild/sniper_rebuild_openbar.pine`
(697 lines). The TradingView original is unchanged and remains canonical.

## 1. Static compatibility vs OpenBar registry

Extracted every namespaced identifier and bare built-in call in
`sniper_rebuild.pine` (comments/strings stripped): 76 distinct namespaced
identifiers plus bare `indicator/plot/bgcolor/alert/alertcondition/nz/na/
time/hour/minute/int/fill`.

### Unsupported (absent from registry) — 2

| Identifier | Line | Shim |
|---|---|---|
| `box.set_right` | pine:358 | `box.set_rightbottom(id, bar_index, box.get_bottom(id))` — both supported (`box.*` row lists `get_bottom(`, `set_rightbottom(`) |
| `fill` | pine:588 | commented out; visual only, VWAP band lines still plot |

No identifier used is in a "Skipped" column (the registry's namespace table
has no skipped entries at all at this commit), and none is in a
"Not supported" list. Everything else is registered, including the ones
worth double-checking: `color.teal` (589-590), `text.align_left` (566),
`format.mintick` (241, 246, 565, 576, 683), `alert.freq_once_per_bar_close`
(577), `barmerge.lookahead_on` (130-131), `plot.style_stepline` (589-597),
`input.session` (58), `array.new_box/new_line` (312, 540), `ta.dmi` (94),
`request.security` (130-131, 146-149), `syminfo.ticker/tickerid/mintick`,
`timeframe.period`, `barstate.isconfirmed/islast`.

Syntax the script relies on is listed Supported: `var`, if/else, for/while,
functions and tuples, `array<float>` generics. No `import`/`export`.

### Not verifiable from the registry (names only, no signatures)

- Keyword arguments: `indicator(..., max_labels_count/max_lines_count/
  max_boxes_count=500)` (45), `input.*(..., minval/maxval/step/group)`
  (49-76), `label.new(..., style/color/textcolor/size/textalign)` (243-566),
  `box.new(..., border_color/bgcolor)` (319), `line.new(..., color/style)`
  (568-572), `plot(..., color/linewidth/style)` (583-597),
  `bgcolor(..., title)` (598), `table.new(..., bgcolor/border_width)` (604),
  `table.cell(..., text_color/text_size/bgcolor)` (620-683),
  `alertcondition(..., title/message)` (579-580),
  `request.security(..., lookahead=)` (130-131). OpenBar may accept, ignore
  or reject any of these; the registry cannot say.
- Type declarations `string/table/box/line/label/color` as types
  (e.g. `var string lastSweepTxt` pine:224, `var table dash` pine:604):
  only `array<string>`-style generics are explicitly listed.
- Hex colour literals `color.new(#26a69a, 0)` (75-76).

### request.security semantics — the important OpenBar difference

OpenBar's doc: with `lookahead_off` a chart bar sees only HTF bars closed
by its own close; with `lookahead_on` it takes the HTF bar holding its
open. Without a data source (`pinecheck`) a `request.security` call stops
the script with an error. Consequences for this script's 6 calls:

- **PDH/PDL** `request.security(tickerid, "D", high[1], lookahead_on)`
  (130-131): under OpenBar alignment the daily bar holding the chart bar's
  open is today, so `high[1]` is the prior day — same intended result as
  TradingView's standard pattern. Plausibly equivalent, unverified.
- **HTF/MTF** `request.security(tickerid, "15"/"60", close[1])` and
  `ta.ema(close,20)[1]` (146-149, default lookahead_off): on TradingView
  `close[1]` in HTF context is the last *completed* HTF bar, available
  from the start of the forming HTF bar. Under OpenBar's closed-only
  alignment the newest visible HTF bar is already the last completed one,
  so `[1]` steps one HTF bar further back — an extra 15m/60m of lag vs
  both TradingView and the Python scanner. Bias flips would register
  later in OpenBar than anywhere else.
- In `pinecheck` (no data source) all 6 calls are hard errors, so a
  headless compile/run check needs supplied security bars or the desktop
  app's feeds.

### Likely TradingView compile/runtime risks (static judgement)

1. **ta.* inside a conditional inside a twice-called function.**
   `f_components` (364-440) is called for both signs (442-443) and contains
   history references `vwapVal[5]` (382), `macdHist[1]` (392, 394) and
   `ta.crossover(rsiVal, 50)` / `ta.crossunder(rsiVal, 50)` inside a
   ternary (394). Pine series functions in conditional scopes are a known
   source of warnings and inconsistent series; per-call-site history
   tracking for a function invoked twice per bar is exactly the kind of
   thing only a real compile + run settles.
2. **14-element tuple return** from `f_components` (440) destructured into
   14 variables twice (442-443); `f_targets` 3-tuple (505, 553). Tuples are
   supported in both Pine v6 and OpenBar's syntax table, but type
   inference across 14 floats is unverified.
3. **`f_addZone` return type** (317-328): last expression is an `if`
   without `else` whose branch ends in `array.shift(zoneKind)` (int).
   Called only as a statement (332-341); Pine may infer a return type or
   warn. Likely benign, unverified.
4. **Typed `var int lastSignalTime = na`** (518), later `time -
   lastSignalTime` (521). Legal Pine v6 pattern, but interacts with the
   `na(lastSignalTime)` check in the same expression.
5. **`alert()` in nested local scope** (577, inside `if signalRaw` →
   `if rr1 >= minRR`) combined with global `alertcondition` (579-580) whose
   conditions `buyCall/buyPut` are declared global (541-542) and reassigned
   in local scope (560-561). Each piece is individually legal Pine; the
   combination is unverified.
6. **Drawing limits**: `max_labels/lines/boxes_count=500` (45) is at
   TradingView's per-type ceiling; labels are created on sweeps, pivots,
   BOS and signals without deletion (243-308, 566) so old labels silently
   garbage-collect. Boxes capped at 40 in code (324), plan lines at 60
   (573-574). Dashboard table is 2×32 (604) with 64 `table.cell` calls
   gated on `barstate.islast` (605).
7. **Negative drawing anchors early in history**: `box.new(bar_index - 2,
   ...)` (319), `label.new(bar_index - pivotLen, ...)` (262, 272).
8. **Session parsing**: `sessOpenMins` is derived by substringing the
   session input (85); a user session string in another format (days
   suffix, overnight) breaks ORB/OP logic silently. `time(timeframe.period,
   sess, tz)` (79) with a user-editable timezone string (59).
9. **`while` loops over the VP array** (174-178) capped at 500 bins;
   runtime loop limits on large price gaps are unverified.
10. **Warm-up `na` propagation**: `effRatio` (95) is `na` for the first 20
    bars, `vwapDistAtr` (116) is `na` when VWAP is `na` (only ATR is
    checked); `choppy` (517) comparisons against `na` are false, so the
    chop filter silently passes during warm-up. `bias15/bias60` (150-151)
    treat close == EMA as bearish (-1), not neutral.

## 2. Shim list (diff summary)

`sniper_rebuild_openbar.pine` = original + 14 lines, 2 code changes:

1. Header block after `//@version=6` stating it is an OpenBar-check copy,
   original canonical, logic unchanged, no Pine executed.
2. pine:358 `box.set_right(...)` →
   `box.set_rightbottom(array.get(zoneBoxes, i), bar_index, box.get_bottom(array.get(zoneBoxes, i)))`
   with `OPENBAR SHIM 1` comment. Semantically equivalent in TradingView
   terms (right edge moves, bottom preserved).
3. pine:588 `fill(...)` commented out with `OPENBAR SHIM 2` comment.
   Visual only.

After shimming, every namespaced/bare identifier in the copy is in
OpenBar's registry (subject to the kwargs/types caveats above). The
original file was not modified.

## 3. Logic parity: Python (scanner.py) vs Pine

Weights and maxima are identical: 13 components summing to 13
(scanner.py:309-318 `COMPONENT_MAX`; pine:364-440). Direction = higher
side, tie to CALL/bull (scanner.py:~599 `bull_score >= bear_score`;
pine:444), margin ≥ 0.75 (scanner.py:674; pine:519), min score 9.0 default
(scanner.py:322; pine:49), entry = signal-bar close, stop formula and
[0.5, 1.6]×ATR clamp identical (scanner.py:292-303; pine:507-514),
min-RR 0.8 to TP1 (scanner.py:676; pine:50, 555), throttle 15 min from
last *fired* signal (scanner.py:439-440, ~686; pine:518-521, 557).

| Area | Verdict | Detail |
|---|---|---|
| Structure 1.5 | Same formula, different swing timing | Both 0.9/0.45 + 0.6 for HH/HL or LH/LL (scanner.py:510-513; pine:365-367). But Python ingests pivots confirmed at bar i before scoring (scanner.py:397-401); Pine tests sweeps against pre-ingestion swings, then ingests (pine:235-277). Tie handling differs: Python requires a *unique* extreme in the 7-bar window (scanner.py:166-168); `ta.pivothigh/low` (pine:252-253) tie semantics differ/unverified. |
| BOS/MSS 1.0 | **Differs — largest divergence** | Pine: crossover *event* `ta.crossover(close, swingHigh)` (pine:288-289), age decays 1.0 → 0.6 (≤5 bars) → 0 (pine:369-370). Python: level condition `close > swing_highs[-1]` (scanner.py:473-474) refreshing `last_bos` every bar it holds (491-494), so age is 0 and the component is **1.0 on every bar price stays beyond the last swing**, indefinitely. Python scores systematically higher in trends. |
| EMA cross 0.5 | Same formula, different event capture | 0.35 alignment + 0.15 cross ≤3 bars (scanner.py:516-517; pine:372-373). Python only records crosses on evaluated bars — crosses during ORB/throttle/chop bars are missed because of the early `continue` (scanner.py:437-466 vs 495-498); Pine records every bar (pine:230-233). EMA seeding differs (below). |
| VWAP 1.5 | Same | Session VWAP ±1σ from hlc3, 0.9 side + 0.3 slope vs 5 bars ago + 0.3 within 1.5 ATR (scanner.py:131-152, 520-527; pine:100-116, 375-383). Both compare slope across the session boundary on early bars. Zero-volume bar: Python substitutes volume 1 (scanner.py:142), Pine `nz(volume, 1.0)` keeps 0 (pine:107). Pine accumulates only in-session bars (pine:105); Python resets by calendar date over whatever bars it is fed (scanner.py:134-140). |
| ORB 1.0 + gate | Same on clean 5m data, differs on gaps | Pine: clock window 09:30-09:45 ET, signal gate `orbDone` from the 09:45 bar (pine:86, 125, 523). Python: first 3 bars of the session by index (scanner.py:368-369, 437). A missing/delayed 09:30 bar shifts Python's ORB window; Pine's stays on the clock. Component identical (close beyond range). |
| Momentum flip 1.5 | **Differs** | RSI zone/extreme and MACD sign/slope identical (scanner.py:531-539; pine:386-393). Flip bonus +0.3: Pine current bar only (pine:394); Python any of the last 3 bars (scanner.py:540-546), so Python keeps the bonus up to 2 bars longer. RSI-50 cross tie handling differs slightly. |
| Liquidity sweep 1.5 | **Differs** | Current-bar sweep 1.5 / recent 0.9 both (scanner.py:549-554; pine:398). "Recent": Pine = sweep event ≤3 bars ago tested against the swing *at that time* (pine:235-250); Python = any of previous 3 bars wicking beyond the *current* last swing (scanner.py:480-485). Swing reference timing also differs (pivot ingestion order, above). |
| FVG 1.0 | Same pattern/bands, different zone lifetime | Creation `low > high[2]` / `high < low[2]`, at-zone bands −0.2/+0.5 ATR identical (scanner.py:403-412, 557-562; pine:330-334, 400-411). Lifetime: Python mitigated zones removed, unmitigated expire after 100 bars, cap last 20 per type (scanner.py:412); Pine zones never expire by age, single combined FVG+S/D array capped at 40 FIFO (pine:312-328). Pine mitigation is also checked on the creation bar (pine:344-358); Python only from the next bar (scanner.py:407-411 `i > f[3]`). |
| Supply/demand 1.0 | Same pattern/bands, different lifetime | Displacement body > 1×ATR, base-candle zone identical (scanner.py:414-428; pine:337-341). Same lifetime/cap divergence as FVG (Python 100-bar expiry + 20 cap, scanner.py:428; Pine combined 40, no expiry). |
| Volume profile 0.75 | **Differs — different construction** | Pine: fixed bins of 0.25×ATR anchored at session open, accumulated causally, span capped 40 bins/bar, array capped 500 (pine:157-214). Python: recomputed each bar over session-so-far with 24 bins spanning the full session range, so bin width changes retroactively as the range expands (scanner.py:205-242, called 501). POC/VAH/VAL will routinely differ; component thresholds (0.45 POC side + 0.3 value-area side) are the same (scanner.py:566-574; pine:413-421). |
| PDH/PDL 0.75 | Same thresholds, different source | 0.75 beyond / 0.35 within 0.5 ATR (scanner.py:576-584; pine:423-430). Python: prior session present in the fed data, regular bars only (scanner.py:374-379), `None` on first day. Pine: prior daily bar via `request.security` (pine:130-131), which includes whatever the symbol's daily session includes and reaches before the chart's intraday history. |
| Open Price 0.5 | Same weights, different capture | 0.3 today + 0.2 prior (scanner.py:589-590; pine:432). Python OP = first fed bar's close whatever its timestamp (scanner.py:372-373). Pine OP = close of the bar opening exactly at session open (pine:138-139); if that bar is absent, OP stays `na` all session and prior-OP carries only if the previous session was on the chart (pine:135-137). |
| HTF/MTF 0.5 | **Differs** | 0.25 each for 15m/1H close vs EMA20 (scanner.py:592-593; pine:433). Python buckets by clock: 15m buckets align 09:30/09:45…, but the 1H bucket key `(hour*60+minute)//60` makes 09:30-09:59 a 30-minute first bucket, then on-the-hour (scanner.py:193); bias updates when a bucket completes, EMA seeded with first completed bucket close, equality = 0 (scanner.py:195-198). Pine uses TradingView 15/60 bars (session-anchored) with `close[1]`/`ema[1]`, equality = bearish (pine:146-151). In OpenBar the `[1]` adds a further HTF bar of lag (section 1). |
| Regime/chop gate | **Differs** | Pine blocks only if ADX(14) < 18 **and** ER(20) < 0.15 **and** VWAP distance < 0.30 ATR (pine:94, 517). Python has no ADX at all: blocks on ER < 0.15 and VWAP distance < 0.30 (scanner.py:455-458). Python therefore blocks signals Pine would allow whenever ADX ≥ 18 in a low-ER, near-VWAP tape. ER formula itself is the same (scanner.py:173-177; pine:95). |
| Throttle 15m | Same rule, different side effects | Both from last fired signal, bar-open timestamps (scanner.py:439-440; pine:521). Python skips scoring entirely on throttled bars, which also freezes its BOS/EMA-cross/sweep bookkeeping (scanner.py:441-466); Pine updates all state every bar and only gates the signal (pine:523). |
| Confirmed-only | Equivalent by construction | Pine gates on `barstate.isconfirmed` when the input is on (pine:52, 522-523); turning it off repaints intrabar. Python only ever sees closed bars. |
| Session handling | Differs | Pine: explicit 09:30-16:00 America/New_York session input, in-session gating for VWAP/VP/ORB/signals (pine:58-59, 79-86). Python scanner: session = calendar date of fed bars, no clock filter (scanner.py:127-128); correctness depends on the feeder supplying regular-session bars only. Pine works on any chart timeframe (ORB/OP semantics degrade off 5m); Python assumes the fed bar size (ORB = 3 bars). |
| Warm-up | Differs | Python: needs ≥60 bars, scores from bar 30 (scanner.py:344-345, 394). Pine: no warm-up gate; signals possible in the first chart session once ATR is non-`na` and ORB is done (pine:523). Indicator seeding differs throughout: Python EMA seeded at first close (scanner.py:82-88), RSI = 50 for 14 bars then Wilder from SMA seed (91-104), ATR Wilder from bar 0 including overnight gaps (107-117), MACD from seeded EMAs (120-124). Pine `ta.ema/rsi/atr/macd/dmi` (pine:89-94) use TradingView seeding and `na` warm-up. Values converge with history but will differ near thresholds, especially early in a dataset. |
| Stop | Same | Structural level = sweep extreme if swept this bar else last swing (scanner.py:607-613; pine:545-546); distance +0.1 ATR buffer, accepted 0.4-1.8 ATR, clamped [0.5, 1.6] ATR, default 1.0 ATR (scanner.py:292-303; pine:507-514). Swing reference can differ by the pivot-ingestion order. |
| TP ladder | Mostly same, level set differs | Candidate filter ≥0.35 ATR and ≥0.8R, dedupe 0.25 ATR, pick first level ≥0.3 ATR past previous TP and ≤ fallback+0.6 ATR, fallbacks 1.0/1.8/2.8 ATR, spacing repair — same algorithm (scanner.py:255-289; pine:451-505). Differences: (a) level set — Pine feeds all zone tops/bottoms, FVG **and** S/D, up to 40 zones (pine:548-552), Python feeds FVG edges only, no S/D edges (scanner.py:615-618); Pine swings = last+prev each side (pine:548), Python last 4 each side (scanner.py:617). (b) Dedupe cluster representative for PUTs: Pine keeps the higher of a cluster (iterates descending, pine:462-470), Python keeps the lower (ascending dedupe then reverse, scanner.py:246-252, 266-268). (c) Python drops too-close candidates only from the front (scanner.py:270-271) vs Pine filtering all upfront (pine:456) — equivalent given sorted order. |
| Outcome/active plan | Pine-only display vs Python simulation | Pine tracks one active plan, SL checked before TP1 on confirmed bars, no timeout, no gap-fill R, overwritten by next signal (pine:526-538). Python `simulate_outcome` (scanner.py:691-724): SL-first same-bar, gap-through-stop fills at bar open (worse than −1R), TP1 exit, 78-bar timeout. Pine's Event label is not an outcome record. |
| Liquidity pools | Display only, counts differ | Pine counts raw unswept swings beyond price among last 20 each side (pine:265-277, 292-301); Python counts all history deduped within 0.25 ATR (scanner.py:499-500). Neither feeds the score. |
| Alerts/dashboard/state | Pine-only / Python-only | Pine: labels, plan lines, JSON `alert()` payload, `alertcondition`, 32-row dashboard (pine:560-683). Python: `state_out` dashboard state, ledger CSV, Discord payload, outcome stats (scanner.py:619-668, 727-905). No scoring impact. |

## 4. Ranked divergences by likely signal impact

1. **BOS/MSS level-vs-event** (scanner.py:473-494 vs pine:288-289, 369-370).
   Python awards the full 1.0 on every bar beyond the last swing; Pine
   decays to 0 after 5 bars. Up to +1.0 score difference in sustained
   trends — enough to cross the 9.0 threshold and the 0.75 margin alone.
   This is the single biggest reason Pine signals would not reproduce the
   forward-test ledger.
2. **Chop gate ADX term** (pine:517 vs scanner.py:457). Python blocks a
   superset of bars; any low-ER/near-VWAP bar with ADX ≥ 18 is a Pine-only
   signal candidate.
3. **Volume-profile construction** (pine:157-214 vs scanner.py:205-242).
   Different POC/VAH/VAL most of the time; up to 0.75 component swing, and
   TP levels move too.
4. **Zone lifetime/caps** (scanner.py:412, 428 vs pine:312-328). Python
   forgets zones after 100 bars / 20 per type; Pine keeps up to 40
   combined indefinitely. FVG + S/D = up to 2.0 of score on old zones
   Pine still credits.
5. **Momentum-flip window** (scanner.py:540-546 vs pine:394): +0.3 for up
   to 2 extra bars in Python.
6. **Sweep recency reference + pivot ingestion order** (scanner.py:397-401,
   480-485 vs pine:235-277): recent-sweep 0.9 can trigger on different
   bars; current-bar sweep tested against different swings on pivot
   confirmation bars. Up to 1.5 on individual bars, rarer.
7. **HTF bucket alignment/seeding** (scanner.py:180-202 vs pine:146-151),
   plus OpenBar's extra `[1]` lag if run there: 0.25-0.5 swings around
   bias flips.
8. **Gated-bar bookkeeping** (scanner.py:437-466): EMA crosses (0.15) and
   BOS refreshes missed during ORB/throttle/chop in Python; Pine never
   misses them.
9. **TP level set** (pine:548-552 vs scanner.py:615-618): S/D edges and
   swing depth change TP1/RR, occasionally flipping the min-RR gate.
10. **Seeding/warm-up** (scanner.py:82-124 vs pine:89-94): small numeric
    differences in EMA/RSI/ATR/MACD, decisive only near thresholds or
    early in a dataset. ORB/OP clock-vs-index capture (scanner.py:368-373
    vs pine:86, 138-139) matters only on missing-bar days.

Net: the Pine script is a faithful *structural* port — same components,
weights, gates and plan construction — but it is **not** a behavioural
clone of the scanner that produced the forward ledger. Divergences 1-4
alone guarantee different signal sets on the same bars. The ledger's
results say nothing about the Pine version, and vice versa.

## 5. What remains unverified without a Pine runtime

- Whether the original compiles on TradingView at all (section 1 risks
  1-5), and whether the shimmed copy compiles in OpenBar (kwargs, types,
  tuple/function semantics are outside the registry).
- Actual `ta.*` seeding/tie semantics vs the Python series, pivot tie
  behaviour, and per-call-site history inside `f_components`.
- `request.security` alignment in both runtimes, especially HTF `[1]`
  lag in OpenBar and daily-bar session composition for PDH/PDL.
- Signal-level parity on identical bars: that requires running Pine
  (TradingView, or OpenBar desktop/pinecheck with security bars supplied)
  and diffing signal bars/scores against `scanner.py` on the same Yahoo
  5m data. Not done here; no Pine was executed.
- Runtime limits: drawing garbage collection at 500 labels, VP while-loop
  iteration caps, table rendering.

Suggested next step if parity ever matters: fix divergence 1 (and decide
2-4 explicitly) in whichever implementation is meant to be canonical,
*before* any runtime comparison — otherwise the diff will be dominated by
known, already-documented differences. Any such change to `scanner.py`
would be a new instrument for forward-test purposes and must not be
retro-applied to the existing ledger.

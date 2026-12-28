# Full Audit — Sweep → BOS → FVG → Fibonacci Golden Pocket

**Source:** @unc_trader Instagram reel, 23 December 2026
**Post:** https://www.instagram.com/reel/DhTV2JaBxEq/
**Audited:** 24 December 2026
**Scope:** research/education only, not a recommendation to trade.

## 1. What the source actually shows

A 34-second animated skit. Long setup only:

1. Price sweeps below "THE LOW" — liquidity sweep.
2. Price breaks a high — break of structure (BOS).
3. Price retraces into a fair value gap (FVG).
4. The retrace reaches the Fibonacci "golden pocket."
5. Buy. Chart shows a +2R move.

The reel ends as an advertisement: 40% off with a code, link in bio. The author's bio states affiliation with a prop firm. Caption: futures risk disclaimer, educational content.

**Not specified anywhere:** instrument, timeframe, session, swing definition, sweep depth/close-back rule, which high counts for BOS, FVG definition or mitigation rule, Fibonacci anchor points or golden-pocket bounds, entry trigger (limit vs confirmation close), stop placement, target rule beyond the illustrated +2R, position sizing, invalidation, news/earnings filter, sample size, win rate, drawdown, or any verified track record.

That absence is the audit's central finding: **as published, this is a pattern story, not a testable strategy.** Every number below comes from definitions I had to supply, labelled as mine.

## 2. Formalisation used for testing (my definitions, not the author's)

Universe: the 12 Sniper tickers (SPY, QQQ, IWM, AAPL, MSFT, NVDA, AMZN, GOOGL, META, TSLA, AMD, MU), Yahoo 5-minute regular-session bars, 25 Nov – 24 Dec 2026 (~20 sessions, ~1,565 bars per ticker). Long version as shown, plus a symmetric short mirror the reel does not show, reported separately.

- **Sweep (long):** bar low below the minimum low of the prior 12 bars, close back above that low.
- **BOS (long):** within 12 bars, close above the maximum high of the 12 bars before the sweep.
- **FVG:** standard 3-bar bullish gap created during the sweep→BOS leg; retrace bar trades into it.
- **Golden pocket:** retrace of 61.8–65.0% of the sweep-low→leg-high range. Wide variant: 50.0–78.6%.
- **Entry:** close of the first qualifying retrace bar after BOS.
- **Stop:** beyond sweep extreme − 0.1×ATR(14). **Target:** +2R. **Exit:** target, stop (same-bar tie = stop, gap-through-stop fills at open), or end of session.
- **Costs:** none. Underlying-price R only — no spread, slippage, commissions, options premium/theta, or XTB markup. Real tradable results would be worse.

This is an in-sample exploratory pass over one month. It can falsify enthusiasm; it cannot establish an edge.

## 3. Results — ablation is the story

### Long only (the version the reel shows)

| Variant | n | Win % | Expectancy | Total |
|---|---:|---:|---:|---:|
| Sweep → BOS, enter at BOS close | 56 | 53.6% | +0.198R | +11.07R |
| + retrace into FVG | 45 | 55.6% | +0.262R | +11.77R |
| + golden pocket only | 3 | 0.0% | −0.831R | −2.49R |
| **Full reel recipe (FVG + golden pocket)** | **3** | **0.0%** | **−0.831R** | **−2.49R** |
| Full, wide pocket 50–78.6% | 14 | 21.4% | −0.591R | −8.27R |

### Long + symmetric short mirror (my extension, not in the reel)

| Variant | n | Win % | Expectancy | Total |
|---|---:|---:|---:|---:|
| Sweep → BOS | 103 | 46.6% | +0.094R | +9.66R |
| + FVG retrace | 89 | 50.6% | +0.092R | +8.16R |
| + golden pocket only | 11 | 27.3% | −0.207R | −2.28R |
| Full recipe | 9 | 33.3% | −0.031R | −0.28R |
| Full, wide pocket | 36 | 27.8% | −0.361R | −12.98R |

### Reading

- The **sweep→BOS core** is the only part with even a hint of signal in this window, and the long side carried it — consistent with a mostly rising month for these tickers, so regime luck is a prime suspect.
- **FVG retrace** roughly preserved expectancy while cutting count: it behaves like a location filter, not an alpha source, in this sample.
- **The golden pocket destroyed the sample**: it is so restrictive that the full recipe fired 3 times long in 20 sessions across 12 tickers, all losers; widening it made things worse, not better. A filter that removes ~95% of trades needs extraordinary per-trade quality to pay; here it showed the opposite.
- Sample sizes for the full recipe are far too small for a verdict on the concept in general — but they are exactly the right size to reject the reel's implied claim that waiting for all four pieces is obviously superior. In this window, each added "confirmation" after FVG subtracted value.

## 4. Structural audit

### 4.1 Redundancy / double counting
Sweep, BOS, FVG and Fibonacci retrace are not four independent pieces of evidence. They are four descriptions of one V-shaped price path: dip below a low, rally through a high, pull back partway. The FVG exists *because* the BOS leg was impulsive; the golden pocket is a percentage of that same leg. Counting them as four confirmations overstates the information content — the same component-inflation problem found in the Sniper score audit (15 Dec), where about half the score was present in every signal.

### 4.2 Lookahead and definition traps
- Swing highs/lows are only known after confirmation bars; a chart drawn after the fact makes the sweep and BOS look obvious at times when they were not yet defined.
- Fibonacci anchors are chosen after the leg completes. In real time the leg high keeps moving, so the "pocket" moves with it; the reel's static pocket is a hindsight artefact unless the anchor-freeze rule is stated.
- FVGs are everywhere on 5-minute charts. Without a size/mitigation rule, "retrace into an FVG" can be found on almost any pullback, which makes the rule unfalsifiable in discretionary use: wins get credited to the FVG, losses to "wrong FVG."

### 4.3 Risk geometry
Stop beyond the sweep extreme with entry after a 62% retrace means risk distance is large relative to the remaining move to the prior high. A fixed +2R target then often sits well beyond the BOS high — i.e., the trade needs a substantial new leg, not merely continuation to the obvious level. The illustrated +2R is doing heavy persuasive work with no base rate behind it.

### 4.4 Instrument mismatch
The caption frames futures. Mateusz's executable route is buy-only options at XTB (and CFDs elsewhere). A slow, deep-retrace entry held for a 2R underlying move translates poorly to long options: theta and IV crush tax exactly the waiting this strategy requires, and 0DTE contracts would usually expire before the sequence completes. Any options version needs its own test with priced contracts, not underlying R.

### 4.5 Overlap with the existing Sniper scanner
Three of the four components already exist in the scanner with explicit definitions: liquidity_sweep (1.5 pts), bos_mss (1.0), fvg (1.0). The 15 Dec full-data audit found liquidity_sweep was one of the few components with any separation (+0.03R present vs −0.17R absent, n=20 present — weak), while the overall score did not calibrate. Fibonacci retrace depth is the only genuinely new variable — and in the test above it was the harmful one.

### 4.6 Marketing audit
- Affiliate bio + discount code + link in bio: the reel is a funnel, not evidence.
- "This unc is more profitable than you" is an unverified performance claim; no statements, no sample, no drawdown.
- The +2R chart is an illustration, not a trade record.
- Small account (~2k followers) with high view count: reach is algorithmic, not reputational.

## 5. Verdict

**Concept:** a coherent ICT/SMC pullback story — sweep, structure shift, discounted re-entry. As a *location discipline* (don't chase the BOS candle; buy the retrace) it rhymes with the break-and-retest logic already shadow-tested as shadow E.

**Evidence:** none supplied by the source. My formalised one-month test suggests the sweep→BOS→FVG-retrace core is worth measuring properly, and the golden-pocket requirement, as commonly defined, is a value-destroying rarity filter in this window.

**Do not** add Fibonacci points to the Sniper score or gate entries on the pocket based on this reel.

## 6. If it is to be tested properly

One pre-stated hypothesis, shadow annotation only, main ledger untouched:

> **Shadow G hypothesis:** Sniper signals whose entry bar sits in a 50–78.6% retrace of the most recent sweep→BOS leg *and* inside an unmitigated same-direction FVG outperform other Sniper signals out-of-sample.

- Annotate at recording time (FVG/leg data expires from Yahoo history).
- Judge after ~50 qualifying signals, grouped by day/cluster, R before options costs stated as such.
- Report evaluated / qualifying / unknown separately; unknown is never counted as not qualifying.
- No score change, no hard gate, until the shadow earns it.

Alternative cheaper test: annotate retrace depth as a continuous variable and check calibration by bucket, rather than blessing 61.8% in advance.

## 7. Limitations of this audit

One month, one regime, 12 correlated US tickers, my definitions substituted for the author's missing ones, no costs, entry at bar close, EOD-flat exits, small counts for the full recipe. A different formalisation could produce different numbers — which is precisely why the source, as published, cannot be credited with any result.

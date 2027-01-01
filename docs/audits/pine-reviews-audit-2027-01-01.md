# Three Pine reviews: what the tests could rule out

**Outcome:** neither the eleven original ideas nor the follow-up goes
to part B. Three of the original tests ruled out a useful effect.
The other eight were too weak to tell. No change
to the score, paper trades or the live pass or fail rule.

1 January 2027. [Ideas 28 to 38](../strategy-search.md) give each result.
The questions were committed locally before the results were seen. The
tests used SPY and QQQ on part A, 5 February 2024 to 30 May 2025, 331
sessions, before costs. One session counts as one observation for t.
Part B was never read. The scripts and their ports stay outside this
repository.

## What a no means

Take 0.10 R or 2 basis points as a useful effect in either direction.
R is the distance from entry to stop. One basis point is 0.01% of price.
Only three 95% intervals lay wholly inside those limits:

| Question | Result | 95% interval |
|---|---|---|
| 32. Entries on outlier bars minus the rest | +0.010 R | −0.07 to +0.09 R |
| 35. One-minute volume bursts | −0.022 R | −0.06 to +0.01 R |
| 36. Absorption against the other zone entries | −0.017 R | −0.06 to +0.02 R |

For the return to value, the hourly trap and the owner's strategy, even
a real gain of 0.10 R had only a 1% to 6% chance of a yes. As a rough
guide on part A, it takes about 2,000 entries for an 80% chance of
detecting 0.10 R at |t| of 3.2. Trades held to the close can need more.

## What the scripts added

**Student-t Adaptive Trend** (QuantAlgo, CC BY-NC-SA 4.0) mostly repeated
the 9/20 moving averages. Leaving an opening-range trade when the trend
turned cost 2.68 bp against holding. The same exit across all 13 modules
cost 0.69 bp. Neither difference cleared the bar.

**Thirteen scripts.** The five tries were Institutional Value Zones (V),
Floodgate (F), LTF Volume Microburst Bubbles (M), absorption shared by
three order-flow scripts (A), and Relevant Swing Sweeps (S). Eight scripts
got no separate test. Six used only the same price bars or just drew on
the chart. One needed a paid footprint feed.

Setting aside Unusual Options Volume for lack of history on TradingView
was a mistake. Alpaca has option trade bars with volume from February
2024. The follow-up, [idea 39](../strategy-search.md#39-unusual-option-volume),
gave −0.55 bp over the next 30 minutes (t −1.22), ruling out a gain of
2 bp in the stated direction before costs.

**The owner's Pine v6 strategy.** Two separate exit orders left 60% of
the position without a stop. The first two bars had no exit orders and
the strategy recalculated the stop distance on every bar. Repairing the
exits took the average from −0.111 R to −0.028 R.

The confidence threshold rejected none of 442 setups. A less obvious
rule, ATR at least 0.15% of price, excluded 78% of SPY bars. The
"1-minute execution" checked only the last minute. The 15-minute input
used a closed bar in the backtest but a bar still forming in live trading.

## Checks on the reviews

All result files and printed tables reproduced byte for byte on the
original versions. Reviews 2 and 3 also gave identical output on release
2.3.1. The first review's reporting script no longer ran on that release.

At 730 cut points across seven local ports, the check replaced every
later bar with noise and recomputed the signals. No signal up to the cut
changed. This checks the local ports, not the Pine scripts as TradingView
runs them.

The runs printed 58 outcome statistics on part A, of which 11 decided
the answers, and 32 on part C. On part A, two reached |t| of 2, against
2.6 expected by chance. The standard deviation of the 58 t values was 0.88.

## What the option bars can tell us

Implied volatility was calculated from retained part A option trade
bars. For SPY the median of daily medians was 22.5% for options expiring
that day and 16.6% for those expiring the next day. For QQQ it was 30.7%
and 23.7%. Counting calendar time to expiry distorts readings across a
weekend. These are estimates from trades, not quotes.

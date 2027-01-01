# Self-review of the strategy research, 2027-01-01

**Question:** after 27 ideas, where could the research itself be wrong:
in its logic, its data, its statistics, or in things stated without a
check?

**Answer in one line:** no result so far is strong enough to trade, and
the one that looked strong was weaker than reported in four separate
ways. Nothing found here turns a "no" into a "yes".

Scope: `docs/strategy-search.md` ideas 1 to 27, `docs/modules.md`, the
option pricing of the opening-range candidate, and the three Pine
reviews another agent wrote on the same data.

## What was checked today

| Check | How | Result |
|---|---|---|
| CPI and jobs dates for 2027 in `events.py` | Against the Bureau of Labor Statistics schedules ([CPI](https://www.bls.gov/schedule/news_release/cpi.htm), [jobs](https://www.bls.gov/schedule/news_release/empsit.htm)) | All 24 dates agree |
| Figures quoted from the stocks-in-play paper | Against its [abstract](https://papers.ssrn.com/sol3/papers.cfm?abstract_id=4729284) | Confirmed: over 7,000 stocks, 2016 to 2023, top 20 each day, Sharpe 2.81. The stop distance was quoted from memory and is not in the abstract; it is no longer quoted |
| Largest option trades of the opening-range candidate | By hand from the stored 1-minute option trades | Arithmetic is right; pricing is weak, see hole 3 |
| The trend-day table in `docs/modules.md` | Recount | The text said 8,214 decision points; the table is part A alone, 6,936. Corrected. No sealed day was used |
| Early closes on 2016 to 2023 | Volume after 13:00 under 5% of the day (run earlier) | The list matched |
| Split adjustment of the stock bars | NVDA, March 2016: 0.79 USD a share, as forty-fold splits since imply | Adjusted |

## Holes, most serious first

### 1. The candidate was not found blind

The opening-range break on 15-minute bars "passed" on part A (+8.28 bp,
t 2.86). But the question was written after a 5-minute version had
already looked good on the same sessions, and the "first entry of the
day" subset was chosen after all entries had been seen. A rule written
down beforehand protects only when the data is unseen. It was not.
2016 to 2023, which nobody had looked at, then gave −0.90 bp (t −0.61).

### 2. The pass depended on the scanner's own bars

A plain version of the same rule gives +3.55 bp (t 0.9) on part A. The
difference was put down to which bars the scanner scores. **That was an
inference and was never taken apart.** It could equally be the ATR
filter, the chop filter or the 80% switch-on rule. Until it is taken
apart, "+8.28" describes one implementation and not a market effect.

### 3. The option result rests on 29 trades priced from old prints

Priced with real option trades the candidate made USD 12,465 in 518
trades (t 1.89). Recount today:

| Exit priced from | Trades | USD |
|---|---|---|
| A trade in the exit minute | 489 | +83 |
| An older trade, up to 5 minutes back | 29 | +12,382 |

The ten best trades make USD 12,628, more than the total, and five of
them have no trade in the exit minute. These are the winners that went
deep in the money, where a contract trades seldom and the spread is
wide; the assumed half-spread of 1 or 2 cents is wrong exactly there.
15% of exit minutes have fewer than 10 contracts traded. The figure
stands as "about break-even with a few large days", not as "USD 24 a
trade".

### 4. Part A is used up

Part A has now answered 27 ideas here, about 130 table cells, and 11
tries in the Pine reviews. At this count some cell passes t 2.8 by luck
alone. From idea 25 on, ideas must pass on 2016 to 2023 first. Part C
was looked at several times as a "tie-break" and is not clean either.

### 5. t-values lean on a few days

Every t treats sessions as independent and results as bell-shaped.
April 2025 breaks both: three sessions made more than half of the option
profit. With such tails a t overstates how sure the result is. The
figures "without the two best sessions" are the honest ones and should
come first.

### 6. A wrong private estimate

Before the options were priced, the working note said time decay would
eat the whole ETF edge. Real prices kept most of it. The estimate was
never published. Lesson: price it, do not estimate it.

### 7. Data differences between research and live

| Point | Research | Live | Effect |
|---|---|---|---|
| Bars | Alpaca, all exchanges | Yahoo Finance | Volume differs; volume-based modules are not comparable one to one |
| Dividends | Not adjusted | Not adjusted | About four jumps a year in SPY, small intraday |
| Option prices | Past trades and an assumed spread | Quotes | Hole 3 |
| Option implied volatility | — | Yahoo's field | The Pine review found it showing about 5% where prices implied 27 to 37% |
| "Other ETFs agree" | One other ETF | Two | Not market breadth in either |
| Release calendar | Typed in by hand, 2024 to 2027 | The same | 2027 checked today; 2024 to 2026 FOMC dates not re-checked |

### 8. Power was stated loosely

"About 160 sessions are needed" was the number for a 50% chance to see
the effect. For the usual 80% it is about twice that. The live count
starting 2027-01-04 should be read with the larger number.

### 9. Hindsight in the stock test

Idea 26 uses nine stocks that are on the watch list because they did
well. Long trades carry its result. The published effect needs the whole
market every morning; nine winners cannot test it.

### 10. Vendor models are not data

Idea 27 found a break in the dealer-gamma series on 2022-03-07, where
the vendor's model changed. It was seen only because the series was
printed before use. On SPY the label also fails its own meaning: days
after "negative gamma" were narrower, not wider. Any modelled series
needs this check before it is joined to prices.

## What the Pine reviews add

Another agent reviewed 15 TradingView scripts on part A under rules
written beforehand: 11 tries, bars of |t| 2.6 and 3.2, no lead.

| Review | Finding | Taken over here |
|---|---|---|
| Student-t Adaptive Trend | Agrees with EMA 9/20 on 91% of bars; correlation 0.72 with the score. Leaving an opening-range trade when its state flips halves the result (5.07 to 2.40 bp) | A new indicator from the same prices is the same factor again. Cutting a trade short costs; matches idea 25 |
| 13 scripts (value zones, range traps, volume bursts, absorption, sweeps) | All between −0.02 and +0.04 R. Plans with far targets hit less often than a random walk would (29.8% against 33.0%) | The random-walk yardstick, risk / (risk + reward), is now in `docs/modules.md` for the small stop |
| "ATR Z Regime" strategy | −0.111 R in 216 trades. 14 defects, among them a confidence threshold that rejected 0 of 442 setups, 60% of the position without a stop, and 15-minute data that repaints | "Does this threshold reject anything?" is a check the scanner's own filters have not had. Listed below |
| All three | Implied volatility worked out from bid and ask instead of Yahoo's field | Worth adopting when the option annotation is next touched |

They also caught the count error in `docs/modules.md` (check 4 above).

## Not done, and should be

1. Take apart why the scanner's opening-range entries differ from the
   plain rule (hole 2).
2. For each scanner filter and threshold, count how many bars it
   rejects. One that rejects none, or all, is dead code.
3. Re-check the 2024 to 2026 FOMC dates against the Federal Reserve's
   calendar.
4. Price the ten best option trades from quotes once a quote history is
   bought; until then hole 3 stands.
5. Run idea 27 once more with the S&P 500 index options' gamma, the only
   open variant, under a rule written first.

# Strategy search: every idea tried

`docs/history-test.md` ended AGAINST and allows one changed strategy to be
tested on part B. This page lists every idea tried on part A (2024-02-05 to
2025-05-30, 331 sessions, SPY and QQQ), also the failed ones. The more ideas
are tried, the likelier one of them looks good by luck, so the count matters.

**Ideas tried: 4. Ideas good enough for part B: 0. Part B is still sealed.**

Each rule was written down before its result was seen, with the settings of
the paper it comes from. None was adjusted afterwards.

## 1 to 3: does the ETF move the right way?

Average move in the direction of the trade, in basis points, before costs.

| Idea | SPY | QQQ | Result |
|---|---|---|---|
| **Breakout.** Every half hour: buy above, sell below the normal range of the last 14 sessions and the day's average price; leave when back inside, or 10 minutes before the close | +2.6 (t 1.1) | +8.1 (t 1.7) | Weak, priced below |
| **Day to last half hour.** Follow the move from the previous close until 30 minutes before the close | -1.5 (t -1.4) | -2.8 (t -2.3) | Out |
| **First to last half hour.** Follow the move from the previous close to 10:00 | 0.0 (t 0.0) | -0.1 (t 0.0) | Out |

**Breakout with options.** Next-day contract at the money, prices, spread and
commission as in the history test: 567 trades, USD +2,640, or 4.66 per trade,
t = 0.48. One session, 2025-04-09, made USD 3,890. Without the two best
sessions the total is USD -2,701.

It does not go to part B:

- It fails the rule on the data it was tried on.
- If its average were real, part B would still have about a 6% chance of
  showing it. The seal would be spent for nothing.
- A public replication reports a Sharpe ratio of 0.03 for this version on SPY
  from May 2024, which covers most of part B:
  https://github.com/EmilOhligs/Case-Study-Intraday-Momentum-Strategy

A contract 1% in the money was priced too. 53 trades had no exit price, so
that result cannot be used.

## 4: selling options overnight

Fifteen minutes before the close, sell the next session's call and put at the
money, buy a call 1.5% above and a put 1.5% below, and close all four at 10:00.
It needs no forecast.

636 trades, 24 more without prices. **Before costs USD -4,146** (t = -1.2),
**after costs USD -15,125** (t = -4.3). Four contracts cost about USD 17 per
trade in spread and commission. Out.

## Sources

- Breakout: Zarattini, Aziz, Barbon,
  https://concretumgroup.com/wp-content/uploads/2026/02/Beat-the-Market.pdf
- Day to last half hour: Baltussen, Da, Lammers, Martens,
  https://www.sciencedirect.com/science/article/abs/pii/S0304405X21001598
- First to last half hour: Gao, Han, Li, Zhou,
  https://www.sciencedirect.com/science/article/abs/pii/S0304405X18301351
- Overnight option prices: Muravyev, Ni,
  https://ideas.repec.org/a/eee/jfinec/v136y2020i1p219-238.html

## Limits

Option prices are past trades with an assumed spread, not quotes. Prices are
not adjusted for dividends. The research scripts are not part of the live
space and are kept outside this repository.

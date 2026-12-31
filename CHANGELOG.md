# Changelog

The version is in `VERSION`. Raising it on `main` creates a GitHub
release with the notes below.

- **First number:** scoring, trade rules or a results series changed, so
  results before and after must not be mixed.
- **Second number:** something new, results still comparable.
- **Third number:** a fix.

Rule sets keep their own dated names (for example
`live_paper_v1_2026-12-31`). Those say which rules produced a row; this
number says which software was running.

## 1.4.0

- New design for the page. The first screen now holds the open trade or
  the day's result, how far each ETF is from a signal, and the whole
  session.
- SPY, QQQ and IWM are measured against one 9-point line. Each bar is made
  of the conditions that scored, and choosing one changes the chart.
- Price, score, VIX and the bars received share one time axis and one
  cursor. Paper trades are drawn where they happened, from stop to target.
- Signals and paper trades are one table. A signal of the session shown
  opens its bar in the chart.
- An open trade shows its best bid so far instead of a small line chart.
- Yellow now only ever means a signal; green and red mean money, or a data
  channel that works or does not.
- Scoring, recording, paper trades and the rule are unchanged.

## 1.3.0

- `submoa connect` adds the owner's Freedom24 key and shows the account's
  quotes beside the public feed. The secret key goes into the macOS
  Keychain, and the only request SubMOA can send with it reads quotes.
- SubMOA stays on the public feed unless the account's quotes are live,
  the owner agrees, and the count has not begun (2027-01-04).
- `submoa disconnect` removes the key.
- Scoring, recording, paper trades and the rule are unchanged.

## 1.2.0

- New page: price bars with VWAP and key levels, the score through the
  day, all 13 conditions, paper results, what happened to each signal,
  progress of the pass or fail test, price bars received, VIX and data
  channels.
- How near SPY, QQQ and IWM are to a signal, shown while no position is
  open.
- `submoa start`, `stop` and `restart` run it in the background, and
  `submoa status` says what it is doing.
- Phone alerts name the contract in words, such as "SPY 730 call". On a
  Mac, one alert a day if the battery runs low during the session.
- Channel checks give times in Warsaw time, like the page.
- README rewritten with diagrams; the scanner reference moved to
  `docs/scanner.md`.
- Scoring, recording, paper trades and the rule are unchanged.

## 1.1.0

- Pass/fail rule for the live space, fixed before counting starts on
  2027-01-04 (`docs/live-space-rule.md`).
- `submoa verdict` applies it at 40, 80, 160 and 240 counted sessions.
  It reads only. Recording and trade rules are unchanged.

## 1.0.0

First numbered version.

- Live space for SPY, QQQ and IWM: its own scanner run, ledger, live
  option quotes, one paper position and a local page.
- `submoa` command: `run`, `check`, `alerts`, `report`, `once`.
- Phone alerts through ntfy: paper trades, a check after each open, and
  data failures lasting three minutes.
- Tests run on every pull request.

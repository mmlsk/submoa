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

## 2.8.1

- Fix: the optional Finnhub check asked for trades made on the filing
  date and so missed most purchases, which are filed a day or two
  later. It now asks for the 45 days before and matches the filing
  date. A cross-check only; no signal changes.

## 2.8.0

- New: `submoa insider`, a paper ledger for one rule from the strategy
  search. When an officer or director reports an open-market purchase
  of at least USD 100,000 in a mid or small cap (SEC Form 4), the
  ledger enters on paper at the next open, holds 60 sessions and
  compares the result with IWM. Definition `insider_v1_2027-01-04`;
  filings from 2027-01-04 count. Rules: `docs/insider.md`.
- It records only. It has its own database, `insider.db`, runs in
  short batches outside market hours and never touches the scanner,
  its signals, the paper trades or their pass/fail rule.
- The SEC document is the only source of a signal's figures. Filings
  are found through the SEC's daily index, its latest-filings feed and
  its full-text search, and missed ones through per-issuer filing
  lists, the ExecBuys.com daily file and, with a key, Finnhub,
  Financial Modeling Prep or SEC-API.io. Each quarter the SEC's own
  data set audits completeness.
- Every qualifying purchase in the market is recorded. Only those
  recorded before their entry open, in the universe, eligible and
  priced count. Final rows cannot be rewritten.
- `docs/insider-rule.md`: the pass/fail rule, fixed before the first
  entry. Looks after 12, 24, 36, 48 and 60 counted months from April
  2027, judged against IWM.
- Set `SEC_CONTACT` in `settings.env` to switch it on; without it the
  module makes no request. `submoa check` gains three rows, the page
  one section, the backup one file.
- `docs/audits/insider-ledger-2027-01-01.md`: the decisions behind it
  and the independent checks.
## 2.7.0

- Explore the latest ETF session on the live page. Pin a candle, compare
  the 13 contributions, toggle price layers and lower studies, zoom,
  pan or expand the chart. Open a reading or a signal on the same axis.
- The chart draws recorded signals, paper positions and individual
  module entries separately. Entry, SL and targets use ETF prices. Late
  and missed entries stay labelled. What-if plans are a separate view.
- Five-minute bars come from the scanner. Fifteen-minute candles use
  complete groups. One-minute bars stay opt-in with `MINUTE_BARS=on`.
- An open, visible page polls the public Freedom24 ETF bid and ask
  during regular hours. The midpoint expires after 30 seconds. Only the
  adjacent candle can have provisional EMA, RSI and MACD readings.
  Neither the quote nor the preview becomes a bar or a trade.
- Pine v6: independent TradingView indicator with a switchable study
  pane, 13 single-condition modes and separate entry/SL/TP drawings for
  recent setups. Compiled and displayed on SPY 5m in TradingView. The
  Pine menu on the live page offers copy, download and a chart link.
- The scanner rules, paper fills, outcome definitions and pass/fail
  test are unchanged. No orders, new account settings or dependencies.

## 2.6.0

- Premium R snapshots also record the implied volatility solved from the
  option's own price (mid of bid and ask, Black-Scholes, bisection), because
  Yahoo's IV field reads about 5% on the ETFs where the market implied
  27–37%. Definition `solved_iv_v1_2027-01-04`, from the first session after
  the merge; earlier snapshots get nothing.
- The value is stored under two clocks, trading minutes and calendar time,
  each named on the row. The trading clock counts nights and weekends as
  zero, so it overstates a next-day or weekend value as much as the
  calendar clock understates it.
- `premium_r_solved_iv`, a new column, values the exit at the solved IV. It
  is an annotation beside `premium_r` and is never pooled with it.
- The option's last trade time and the spot quote time are stored
  separately when Yahoo gives them.
- Every existing premium field, the headline premium R, signals, paper
  trades, the pass or fail rule and scoring are unchanged.
- The live space takes no premium snapshots, so the new column stays empty
  there. The figures come from the main forward ledger.
- `index_test.py`: a separate test of the SPY, QQQ and IWM signals in the
  main forward ledger, judged at 80, 160 and 240 counted sessions from
  2027-01-04. It reads the ledger and changes nothing. Rules:
  `docs/audits/index-etf-test-2026-12-30.md`.
- `docs/strategy-search.md`: ideas 28 to 39 (eleven published Pine
  scripts and unusual option volume). None holds.
  `docs/audits/pine-reviews-audit-2027-01-01.md` says what each of those
  tests could and could not rule out.

## 2.5.0

- The module ledger stores a fourth result for every entry: a stop half
  an ATR away, no target, held to the end (`bp_run`), and the largest
  move against the entry (`worst_bp`). Definition
  `modules_v3_2027-01-01`. An existing ledger gains the two columns;
  entries already closed keep them empty. The live page shows the new
  column.
- 1-minute bars are now off unless `MINUTE_BARS=on` is set. They added
  nothing on past sessions and are seen live only one bar in five.
- `docs/strategy-search.md`: ideas 25 to 27 (small stop, the scanner's
  stocks on unusual volume, dealer gamma). None holds. Ideas are from
  now on developed on 2016 to 2023 and checked on part A.
- `docs/audits/self-review-2027-01-01.md`: what is weak in the research
  so far, with the checks that were run.
- `docs/modules.md` gave 8,214 decision points for the trend-day table;
  the table is part A alone, 6,936.

## 2.4.0

- The live page draws every reading the scanner stores. A new section,
  **Readings behind the score**, shows the price among its twelve levels
  and one small instrument for each reading of the scored bar.
- **Score by condition** says which side leads and draws the plan as a
  ruler from the stop to the three targets, with the ATR as its unit.
- **Signals in R** draws how far each signal went against and in favour
  and where it closed, and the option's return against the ETF's move.
- **Side tests** lists A to J with how many signals met each, how many
  did not and how many are not known, then the option-price estimate.
- A signal's row unfolds to its own ruler in R, its score by condition,
  the option quote and its side tests. Data channels show the price bars
  of each ETF. The notes stored with the figures are under the page.
- Motion shows change only: figures count, needles glide, a chart is
  drawn once. "Reduce motion" in the system switches it off.
- Layout, tablet and phone views and the setup table were tidied.
- A test keeps the signal line and the chop mark on the page equal to
  the scanner's own settings.
- Display only. Signals, paper trades, the pass or fail rule and scoring
  are unchanged.

## 2.3.1

- The opening-range break on 15-minute bars is no longer under watch. It
  was tested on 2016 to 2023 under a rule written down beforehand and
  was not confirmed. Its entries are still recorded.
- `docs/strategy-search.md`: ideas 23 and 24.

## 2.3.0

- The module ledger follows every setup on 1-minute and 15-minute bars
  as well as 5-minute bars. 15-minute bars are built from the bars the
  scan already has; 1-minute bars cost one more Yahoo request for each
  ETF and scan. `MINUTE_BARS=off` switches that off.
- Three new modules built on what the score cannot see: the first bar on
  high volume, all ETFs on the same side, and the first bar after a CPI,
  jobs or Fed release. The release calendar for 2024 to 2027 is in
  `events.py`.
- Each entry also stores whether the other ETFs agreed and which
  releases were due that day.
- The live page has a section **Each setup on its own**, with a tab for
  each bar length and the two cells under watch.
- `docs/strategy-search.md` lists every idea tried on past sessions,
  with the one candidate and its weak points.
- The first ledger's table is kept as `fires_v1`; its rows are carried
  over as 5-minute entries.
- Signals, paper trades, the pass or fail rule and scoring are unchanged.

## 2.2.0

- `submoa modules`: every component of the score is followed as its own
  small strategy, with its own entry, stop, target and three results.
  Entries go to `modules.db`, a database of their own.
- A trend-day reading is stored beside each entry. It is unproven: seven
  definitions were tried on past sessions and none passed.
- `python3 history_modules.py A` prints the same table for past sessions.
- Backups include `modules.db` when it exists.
- Signals, paper trades, the pass or fail rule and scoring are unchanged.
  Rules and results: `docs/modules.md`.

## 2.1.0

- `BACKUP_BUCKET` sends every backup from a Google Cloud server to Cloud
  Storage. The server can add copies there but not change or delete them.

## 2.0.0

The paper-trade rules changed, so results from here on are a new series.
Only the trial day of 2026-12-31 was recorded under the old ones.

- Paper trades use the contract that expires on the next session day
  instead of the same day. The same-day contract is bought and sold beside
  each trade for comparison and decides nothing.
- SPY and QQQ have one position each instead of one between them.
- The pass or fail rule keeps its looks and limits and judges the new
  trades (`live_rule_v2_2027-01-04`).
- Outage alarm: ntfy tells your phone when SubMOA, its computer or its
  connection has stopped, or was not running at the open.
- Backup: a checked copy of both databases after every session, plus
  `submoa backup` and `submoa restore`.
- `deploy/install.sh` installs and updates SubMOA on a Debian or Ubuntu
  server, where systemd keeps it running.
- The page shows both positions, when each contract expires, the outage
  alarm and the last backup.
- Scoring is unchanged.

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

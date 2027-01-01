# Live space

SPY, QQQ and IWM on their own: a scanner run, a ledger, live option
quotes and paper positions, in one folder, started with one command.

**Decision (owner, 2026-12-31):** the live space is separate from the
main runtime. It does not read or write the main ledger, and nothing in
the main scan pass imports it. The two ledgers are separate series and
are never pooled or used to fill gaps in each other.

    ./submoa start     # then open http://127.0.0.1:8787
    ./submoa stop      # or restart
    ./submoa status    # is it running, and what is it doing
    ./submoa check     # test every data channel; records nothing
    ./submoa alerts    # make or show the ntfy topic and send a test
    ./submoa backup    # copy the databases now and read the copy back
    ./submoa restore COPY    # put a copy into an empty data folder
    ./submoa report    # running figures
    ./submoa modules   # each setup on its own: entries and results so far
    ./submoa verdict   # the pass/fail rule, at its fixed looks only

To type `submoa` from anywhere, link it into a folder on your PATH:
`ln -s "$PWD/submoa" ~/.local/bin/submoa`. On a Mac, `submoa start`
also stops idle sleep; closing the lid still stops the program. It does
not start again by itself after a reboot. Python 3.11+, no packages, no
broker account and no key. On a server systemd does all of this:
[server.md](server.md).

Everything it writes is in `live_data/`, which is not committed:
`ledger.db`, `paper.db`, `modules.db`, `modules.json`,
`sniper_state.json`, `live_paper.json`, `chart.json`, `live.log` and
`settings.env`. The ledger starts at the
first run. Nothing is backfilled.

## Phone alerts

1. Run `submoa alerts`. It makes a random topic, stores it in
   `live_data/settings.env` and sends a test.
2. Install the ntfy app
   ([Android and iPhone](https://docs.ntfy.sh/subscribe/phone/)), add a
   subscription and type the topic exactly.
3. Run `submoa alerts` again. The test should reach the phone.

ntfy.sh has no accounts by default, so
[the topic works as a password](https://docs.ntfy.sh/publish/). Do not
publish it. To change it, delete the line in `settings.env` and repeat.

You get a message when a paper trade opens or closes, a channel check
at 09:40 New York time, and one alert when data has failed for three
minutes in a row, plus one when it is back. On a Mac you are also told
once a day if the battery falls below 30% while unplugged during the
session.

**Outage alarm.** A stopped program cannot say that it stopped, so ntfy
holds a
[scheduled message](https://docs.ntfy.sh/publish/#updating-scheduled-notifications)
and SubMOA keeps moving it into the future. It arrives only when SubMOA,
its computer or its connection has gone:

| When | You are told |
|---|---|
| In the session | After 7 to 12 minutes of silence |
| Not running at the open | 12 minutes after the open |
| A break too long for ntfy (over 3 days) | Up to a day before the open |

`submoa stop` takes the message back; shutting the computer down does
not. After an outage SubMOA says which minutes were not scanned.

## Backup

After each session both databases are copied with SQLite's own backup,
read back, counted and given a checksum. The
[module ledger](modules.md) is copied with them when it exists. Set `BACKUP_DIR` in
`live_data/settings.env` to a folder that leaves the computer, such as
iCloud Drive; without it copies stay in `live_data/backups`. On a Google
Cloud server `BACKUP_BUCKET` also sends each copy to
[Cloud Storage](server.md#backup). The folder keeps the newest 30 and the
first of every month. A failed copy is told to your
phone and tried again every 30 minutes. `submoa restore` never writes
over an existing ledger. Settings are not copied, because they hold the
topic.

## What it does

![Price bars go to the scanner, then the ledger, then three checks, then a paper trade](img/live-space-flow.svg)

20 seconds after each minute, from 09:35 to 20 minutes after the close:

1. If a new 5-minute bar is due, fetch it for the three ETFs and scan
   with `scanner.py` exactly as it is. A bar that has not arrived is
   retried the next minute. Pre-open GEX and Yahoo premium snapshots are
   not taken here, so shadow F and premium R stay unknown.
2. Record VIX.
3. Follow the open paper positions, then label new signals.

## The page

It draws the scanner's records and a separate short-lived quote preview.
It never scores or judges.

| Part | Question it answers |
|---|---|
| Top left | What is open and what is it worth now, or how did the day go? |
| Rulers | How far is each ETF from a signal? The blocks are the conditions that scored. Choosing one changes the chart |
| Chart | What happened in the session? Price with paper trades drawn from stop to target, score (call up, put down), VIX and bars received, on one time axis |
| Score by condition | Which of the 13 conditions make up the score, which side leads, and where would the stop and the three targets be? |
| Readings behind the score | What was measured on the scored bar? The price among its stored levels, and one small instrument for each reading: structure, EMA, VWAP distance, RSI, MACD, sweeps, gaps, zones, trend, efficiency, ATR, pauses |
| Signals and paper trades | What became of each signal, and why? A row unfolds to its move in R, its score by condition, the option quote and its side tests |
| Signals in R | How far did each signal go against and in favour, and where did it close? Below it, the option's return against the ETF's move for each paper trade |
| Side tests | How many signals met each side test A to J, and how did those do? Then the option-price estimate of R. What is not known is drawn as not known |
| Pass or fail test | How many sessions count, and when is the next look? |
| Data channels | Is every source working, and are the price bars of each ETF complete? |

Yellow marks the signal threshold and signals. Green and red distinguish
targets and stops, demand and supply, gains and losses, or the state of
a data channel. Arrow keys move through the rulers, and through single
bars once the chart has the focus.

The marks on
the scales (9 points, RSI 28, 50 and 72, efficiency 0.15, 0.3 and 1.5
ATR from VWAP) are the numbers `scanner.py` scores with, and a test
keeps the 9 points and the 0.15 in step with it. Marks move only to show a change:
a figure counts to its new value, a needle glides, a chart is drawn once
when first shown. With "reduce motion" set in the system nothing moves.

### Inspect a candle

1. Pick an ETF. The date and the last completed close appear above the
   chart in Warsaw time. Hover for OHLC and study values. Click or tap to
   pin the candle and read the measurements and paired contributions
   below it. The other panels keep their own latest-bar timestamps.
2. **Indicators** controls price layers, VIX, coverage and the study
   below price. Clicking a score condition or reading takes you to its
   five-minute plot. Missing bars leave gaps. A gated bar has no
   confluence score or hypothetical plan. A pivot is shown at confirmation;
   zone spans reflect when the scanner actually knew about them.
3. Choose **5m signals**, **Paper positions**, a named module, or
   **What-if plans**. The number is the session count, not the win count.
   Use the two arrows or a chart marker to select an entry. A signal in
   the table links to the matching session when it is still on the chart.
4. Zoom with the controls, Ctrl + wheel or +/-. Drag to pan. Home and
   End jump to the first and latest available candle. 0 fits the session.
   Escape closes the menu, exits the expanded chart or releases the pin.
   The page remembers chart settings in the browser, not in the ledger.

The default five-minute interval shows scanner scores. A 15-minute candle
requires three completed five-minute bars. When the one-minute ledger is
enabled, the page reuses its bars collected in five-minute batches. It
does not enable that ledger. Contributions on 1m/15m are from the module
pass, not additional confluence signals. The trend-day and three context
entries are five-minute only.

**Reading SL / TP.** All levels are ETF prices, not option premiums.
The signal enters at its bar close. Paper uses the recorded spot and
timestamps, and a module uses the next adjacent bar's open. A module
with no entry has no bracket. A late record is still visible. A solid
bracket ends at the recorded barrier bar's close or the recorded paper
exit, not the end of later measurement horizons. The dotted extensions
are guides to price labels. TP2 and TP3 are reference levels, not
additional exits. A what-if plan is the stored leading-side plan for a
scored bar, not an entry. The chart does not infer an outcome from a line.

**Price between scans.** During regular hours, a visible page checks
`/quotes.json` every ten seconds. One cache serves all tabs. It requests
only the three ETF quotes from Freedom24's public export. No account,
options, order route or user-supplied ticker is involved. It respects
the paper feed pause and pauses for 15 minutes after HTTP 403 or 429.
The bid/ask midpoint is not a last trade. Quotes over 30 seconds old,
future-dated or outside regular hours do not appear. A fresh midpoint
in the interval immediately following the latest candle can preview
EMA 9/20, RSI and MACD. Hollow dots distinguish provisional readings.
No OHLC, volume, score, signal, entry or exit is generated from the quote.
The page reports the last completed close even if the preview fails.

**Pine** offers the source and a TradingView chart link. The Pine study
runs independently in TradingView; see the [scanner reference](scanner.md).
The SubMOA page uses its own SVG renderer and its own server data.

## Rules: `live_paper_v2_2026-12-31`

Changing any of these needs a new version string.

**Timing.** Each signal gets one label when first seen, from facts known
at that moment. Only `on_time` signals enter the statistics. The others
stay in the ledger.

| Label | Meaning |
|---|---|
| `on_time` | Seen within 5 minutes of the bar's close, with the ETF price between stop and target |
| `target_hit`, `stop_hit` | The price or the ledger was already there |
| `late` | Seen more than 5 minutes after the bar's close |
| `no_price` | No ETF price under a minute old |

**Contract.** The one that expires on the next session day, one to four
calendar days ahead, at the whole-dollar strike nearest the signal's
entry. It is always sold the same day, so it is never held into its last
day, when Freedom24
[asks for instructions before 17:00 and may close positions itself](https://freedom24.com/download/documents/638/Appendix_9_Rules_for_Execution_of_Orders_in_Derivatives_17062025).

**Twin.** The same-day contract at the same strike is bought and sold in
the same passes and stored beside the trade. It decides nothing. It shows
what the choice of expiry costs or earns.

**Option quote.** It is `live` only if both the call and put
quotes are under 60 seconds old and the ETF price they imply is within
0.05% of the ETF price, plus half of each spread. The second condition
is there to catch a delayed feed that carries current time stamps. On the
day before an ETF pays its quarterly dividend the check can refuse a good
quote; the signal is then recorded and not traded.

**One position per ETF.** SPY and QQQ have a slot each, so at most two
are open. A signal that arrives while its ETF has a position is skipped,
not queued. IWM is recorded, not traded.

**Prices.** Buy at the ask, sell at the bid, USD 0.65 per contract and
side. Exit when the ETF reaches the first target or the stop, when the
ledger shows it was touched between two checks, or 10 minutes before the
close. After an outage the position is sold at the first bid of a later
session. If none is found before the contract expires, the trade is
`unpriced`: reported, never counted as zero. An exit accepts an old
quote and stores its age, because refusing one would mostly drop
worthless options, which are losses.

## Data

- **Option and ETF quotes:** Freedom24's
  [public quote export](https://freedom24.com/tradernet-api/quotes-get).
  On HTTP 403 or 429 the space stops asking for 15 minutes.
- **Bars and VIX:** Yahoo Finance. On HTTP 429 bar requests stop for 15
  minutes.
- **1-minute bars for the [module ledger](modules.md):** off unless
  `MINUTE_BARS=on` is in `live_data/settings.env`. When on: Yahoo
  Finance, one more request for each ETF and scan. They feed no signal
  and no paper trade. On a refusal only that ledger waits, for an hour.

**Checked in the session on 2026-12-31, 09:52 to 10:14 New York.** The
export was recorded every 15 seconds, 88 times, beside other sources:

| Compared with | Result |
|---|---|
| Cboe's own SPY and QQQ trades | Median gap USD 0.03 and 0.05 at the same second; 0.16 and 0.22 if shifted by 30 seconds, more beyond that |
| The SPY and QQQ price implied by the options, against Cboe | Median gap USD 0.02 and 0.05 at the same second |
| One-minute trades of nine same-day options (Yahoo, OPRA, read 15 minutes later) | 223 of 248 quotes within a cent of that minute's trades; 160 of 284 if shifted by one minute, 96 of 788 by fifteen |
| Open interest of 19 SPY contracts (Mboum) | 18 identical; the other equals the day before |

So the quotes are real and undelayed: option quotes were a median 3
seconds old, at most 15. Of the 25 misses, 15 are one deep contract that
trades rarely. This covers one morning. The feed leaves option volume, and
implied volatility on the last day, at zero. Freedom24 promises neither
speed nor availability for this export, so every quote is still tested as
above. VIX from Yahoo is about 15 minutes old.

**Own account, optional.** `submoa connect` adds the owner's Freedom24 key
and compares both routes. An account gets
[15-minute-old data unless it subscribes](https://freedom24.com/download/documents/1188/General_Terms_of_Business_01072026),
so signing in can make quotes worse. SubMOA changes route only if the
account's quotes are live, the owner agrees and the count has not begun.
The key stays in the macOS Keychain and is used for one read-only request.

## Limits

- Paper trades. A real order may fill worse, and Freedom24
  [does not accept stop orders on options](https://freedom24.com/tradernet-api/orders-send).
- A price that touches the target or stop and returns between two checks
  is seen only when its 5-minute bar completes.
- If the target was touched and left again between the bar's close and
  the first check (normally 20 seconds), the signal still counts as on
  time.
- The space runs only while its computer is awake and online.
- Its running figures are not a verdict. From 2027-01-04 its results are
  judged by `docs/live-space-rule.md`, and only at the looks fixed there.

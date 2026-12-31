# Live space

SPY, QQQ and IWM on their own: a scanner run, a ledger, live option
quotes and one paper position, in one folder, started with one command.

**Decision (owner, 2026-12-31):** the live space is separate from the
main runtime. It does not read or write the main ledger, and nothing in
the main scan pass imports it. The two ledgers are separate series and
are never pooled or used to fill gaps in each other.

    ./submoa start     # then open http://127.0.0.1:8787
    ./submoa stop      # or restart
    ./submoa status    # is it running, and what is it doing
    ./submoa check     # test every data channel; records nothing
    ./submoa alerts    # make or show the ntfy topic and send a test
    ./submoa report    # running figures
    ./submoa verdict   # the pass/fail rule, at its fixed looks only

To type `submoa` from anywhere, link it into a folder on your PATH:
`ln -s "$PWD/submoa" ~/.local/bin/submoa`. On a Mac, `submoa start`
also stops idle sleep; closing the lid still stops the program. It does
not start again by itself after a reboot. Python 3.11+, no packages, no
broker account and no key.

Everything it writes is in `live_data/`, which is not committed:
`ledger.db`, `paper.db`, `sniper_state.json`, `live_paper.json`,
`chart.json`, `live.log` and `settings.env`. The ledger starts at the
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
session. If the program or the computer stops, nothing is sent.

## What it does

![Price bars go to the scanner, then the ledger, then three checks, then a paper trade](img/live-space-flow.svg)

20 seconds after each minute, from 09:35 to 20 minutes after the close:

1. If a new 5-minute bar is due, fetch it for the three ETFs and scan
   with `scanner.py` exactly as it is. A bar that has not arrived is
   retried the next minute. Pre-open GEX and Yahoo premium snapshots are
   not taken here, so shadow F and premium R stay unknown.
2. Record VIX.
3. Follow the open paper position, then label new signals.

## The page

It draws stored figures and never scores or judges.

| Part | Question it answers |
|---|---|
| Top left | What is open and what is it worth now, or how did the day go? |
| Rulers | How far is each ETF from a signal? The blocks are the conditions that scored. Choosing one changes the chart |
| Chart | What happened in the session? Price with paper trades drawn from stop to target, score (call up, put down), VIX and bars received, on one time axis |
| Score by condition | Which of the 13 conditions make up the score? |
| Signals and paper trades | What became of each signal, and why? |
| Pass or fail test | How many sessions count, and when is the next look? |
| Data channels | Is every source working? |

Yellow means a signal and nothing else. Green and red mean money, or a
channel that works or does not. Arrow keys move through the rulers, and
through single bars once the chart has the focus.

## Rules: `live_paper_v1_2026-12-31`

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

**Option quote.** The same-day contract at the whole-dollar strike
nearest the signal's entry. It is `live` only if both the call and put
quotes are under 60 seconds old and the ETF price they imply is within
0.05% of the ETF price, plus half of each spread. The second condition
is there to catch a delayed feed that carries current time stamps.

**One position.** SPY and QQQ share one slot; on the same bar SPY goes
first. IWM is recorded, not traded. Signals that arrive while a position
is open are skipped, not queued.

**Prices.** Buy at the ask, sell at the bid, USD 0.65 per contract and
side. Exit when the ETF reaches the first target or the stop, when the
ledger shows it was touched between two checks, or 10 minutes before the
close. If no exit price can be found the same day, the trade is
`unpriced`: reported, never counted as zero. An exit accepts an old
quote and stores its age, because refusing one would mostly drop
worthless options, which are losses.

## Data

- **Option and ETF quotes:** Freedom24's
  [public quote export](https://freedom24.com/tradernet-api/quotes-get).
  On HTTP 403 or 429 the space stops asking for 15 minutes.
- **Bars and VIX:** Yahoo Finance. On HTTP 429 bar requests stop for 15
  minutes.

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

# Insider buying on paper

This is a separate record in the [live space](live-space.md). It asks
whether buying after an officer or director reports a large purchase
beats holding IWM. It sends no orders, changes no scanner score or
option trade, and never combines its results with another ledger.

## Turn it on

1. Put `SEC_CONTACT=your-email-address` in `live_data/settings.env`.
   Use your real contact address: the program identifies itself to the
   SEC. Keep this file private and out of the repository. An environment
   variable takes precedence over a line in the file.
2. Run `./submoa start` (or `./submoa restart` after a settings change).
   Leave the computer awake overnight. There is no second service.
3. Run `./submoa check` to see the last SEC listing status, the
   newest complete scan and the quarterly audit. These
   rows read the last observation; they do not probe EDGAR. Without
   `SEC_CONTACT`, the module says **not set up** and makes no requests.
4. Run `./submoa insider` for the ledger and the fixed-look decision
   report. The [local page](http://127.0.0.1:8787) shows open positions,
   closed trades, monthly figures, the last scan per detector and
   problems. Neither view runs a scan. The ordinary `submoa verdict`
   command still concerns the original live space.

For a different data folder, add `--home FOLDER` to each command and use
that folder's settings file. For phone messages, set up `submoa alerts`
as in the live-space guide. A new, timely signal that passes the screen
gets one message naming the stock, buyer, amount and planned entry.
It is a paper plan. A missing opening price can still prevent entry.

## What the program looks for

Only the SEC document supplies a trade. An officer or director must
report buying shares on Form 4, not an amendment. The purchase must be
non-derivative, code P, acquired, with positive shares and price. A
ten-percent owner alone does not qualify. A joint filing is assigned
once, to its first officer or director. Indirect holdings and trading
plans are noted, not excluded.

The company is matched by its SEC number. The ticker decides only
when the fund list gives no number for it or the number matches no
member. The ticker text is stored as the filing wrote it.

The date is the **filing date**, not the earlier day of the purchase.
Add one person's purchases of one issuer across filings that day. Two
purchases of USD 60,000 by the same person qualify; one by each of two
people does not. At USD 100,000 or more there is one signal per issuer
and date. If several people qualify, the largest buyer supplies the
signal amount. The other purchases stay in the record.

The record covers the whole market. To count, the company must be in
the published holdings of IJH, IJR or IWM, excluding IVV. The screen
uses the filing session or the preceding session if the market was
closed. Dated holdings may be one session old, never from the future.
The stock needs a raw close of at least USD 5 and median daily dollar
volume of at least USD 5 million over the last 20 sessions. A price
sanity check uses only data through that close. Missing evidence is
unknown, not a failed screen.

## When it runs

All times are New York time. The live loop works in short batches
outside market hours and saves its place between them. The scheduled
module does nothing before 2027-01-04. The first alert can come on
the evening of 2027-01-04, after the 22:20 New York scan starts.

- **16:40 on trading days:** collect completed daily prices, fill paper
  entries at the recorded open, mark holdings and settle exits.
- **22:20:** list the day's filings and read each new document. Filings
  for known universe companies go first. Only a full listing from the
  index or full-text search can start the daily signal calculation.
- **06:30:** revisit the previous weekday, missing dates and earlier
  gaps. Work interrupted by a restart or the market open resumes.
  A filing found the next morning before the open still counts; one
  found after the open is recorded but never counted. The same price
  and eligibility requirements apply to morning and evening signals.

The program saves individual purchases as documents arrive, including
small purchases that may add up later. It retries an unreadable filing
up to three attempts and reports exhausted retries. A morning filing
can add a new issuer signal but never replaces one already recorded.

## How filings are found

- **SEC EDGAR:** the daily form index, recent-filings feed and Form 4
  full-text search are combined by accession number. The recent feed
  can miss older filings. A reported omission sends the program to the
  issuer's SEC submissions history for the original document.
  The client makes at most five requests a second, backs off, and
  pauses SEC work after a second rate limit until the next scan.
- **No extra key:** the daily open-market purchase file from
  [ExecBuys.com](https://execbuys.com/datasets/) (CC BY 4.0) provides a
  second list. It has a limited date window and can lag EDGAR.
- **Optional keys:** `FINNHUB_KEY` checks individual symbols, at most
  ten per check, starting with the signals. `FMP_KEY` checks Financial
  Modeling Prep's latest filings only. `SECAPI_KEY` checks SEC-API.io
  by filing date. Each is enabled only by its key. Check your plan
  and quota before enabling it. A partial list is not proof of absence.
- **Quarterly audit:** starting on the 15th of the following quarter's
  first month, retry daily until the SEC Insider Transactions data set
  appears. Compare buyer totals and signals separately. A difference
  over 0.5% is flagged, as is any crossing of the USD 100,000 line,
  even inside that tolerance. Missing signals are checked against dated
  holdings and prices. Unknown cases remain separate. The first audit,
  for January to March 2027, is due April 15.

Cross-checks can find omissions but never supply signal amounts.
Differences are stored in `source_checks`. A failed optional source
does not veto another source's filing.

## Prices and the running figures

Yahoo daily bars need no key. Set both `ALPACA_KEY` and
`ALPACA_SECRET` for bulk Alpaca bars instead. Each price names its
provider. The paper position is USD 1,000 at the first session open
after filing. The scheduled exit is the close of the 60th session,
including the entry session. A missing entry is not moved to a later
open. The ledger waits five IWM sessions for a missing entry price
before marking the signal `no_entry`.

A jump or trading halt does not shorten the hold. If the scheduled
close is missing, the ledger allows five more IWM sessions for late
data. It then uses the last available mark on or before the scheduled
exit and records the problem. This is an accounting convention, not a
claim that anyone could have sold at that price.

Returns use prices adjusted for splits and dividends. The round trip
costs 10 basis points, or 20 when the raw entry is below USD 5. One
basis point is 0.01%. The record includes IWM and IJR for the same
holding window and, where bulk data allow, the equal-weight eligible
universe. That last figure needs a screen for at least 95% of members
and prices for at least 95% of eligible stocks. The ledger also follows
entries delayed by one and five sessions. Those comparisons do not
decide the test.

The forward record starts with filings on 2027-01-04. A position counts
only if recorded in time, in the universe, eligible and priced. Earlier
trials never count. Monthly figures compare the equal-weight portfolio
after costs with IWM. January through March 2027 are warm-up. From
April a full month needs at least 20 counted positions open on an
average day. The [fixed rule](insider-rule.md) judges only after 12,
24, 36, 48 and 60 counted months. Coverage below 90% invalidates a
look. Between looks these are **running figures, not a verdict**.

## What survives a restart

`insider.db` holds the queue, detector lists, purchases, dated fund
holdings, price history, signals, outcomes, annotations and checks.
The record includes the buyer's role and title, acceptance time, time
to the next open, buyer count over 30 days and the eligibility flags.
Final outcomes cannot be rewritten. The page reads `insider.json`, a
display copy, not the database. `submoa backup` includes the database
when present; old copies without it are still usable. Settings and
keys are not in the copy.

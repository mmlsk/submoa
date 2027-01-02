# B01: offline strategy research

**No demonstrated edge.** No strategy qualified for validation or paper
trading. See the [decision and stress test](../../docs/audits/b01-offline-research-2027-01-02.md).
This directory contains the registered definitions, in-memory research
code and synthetic checks. It does not contain a market-data client,
historical tapes, observations, a broker adapter or a live mode.

## Run the fixture

Use Python 3.11 or later with New York time zone data. Run from the
repository root. The Python code uses only the standard library.

```sh
python3 -m unittest test_live_research research.b01.test_fence research.b01.test_engine research.b01.test_edges research.b01.test_options research.b01.test_preview
python3 -m research.b01.preview --trace
python3 -m research.b01.preview --fault --trace
python3 -m research.b01.preview --port 18746
```

Open [the loopback preview](http://127.0.0.1:18746/) only after starting
the last command. Choose SPY, toggle **Research layer**, then use
**Inspect event**. All prices are invented. The two SPY records are the
observation and resolution of one S03 example, not two trades. QQQ and
IWM have no research feed. An absent input is unknown, not a negative
signal. The option premium is unknown, not zero.

The trace commands print JSON and exit without starting an HTTP server.
The second forces an input failure. To see that failure in the page,
add `--fault` to the server command instead. Stop the preview with
Ctrl+C. It uses its own temporary directory, not the scanner's data
directory. There is no service to restart, migration to undo or setting
to switch back.

## Boundaries

- **Record first:** `live_space.Space` starts with no recorder. Only the
  fixture connects one, after construction. On a completed scan the host
  writes its existing outputs before offering timestamps to a separate
  worker. No researcher can submit an order through this interface.
- **Separate storage:** `live_research.py` accepts fixture events only.
  It keeps the first event for each ID in an append-only SQLite table and
  publishes a read-only JSON snapshot by atomic replacement. The database
  is not a web route. The preview never requests a public quote.
- **Display only:** the preview adds a layer to the existing chart without
  changing its scale or signals. A missing label prevents the page from
  showing synthetic prices. The ordinary page, insider route, existing
  Pine download and all scoring and alert rules remain independent.
- **Reproducibility:** [protocol.json](protocol.json), [trials.csv](trials.csv)
  and [lock.json](lock.json) are the original registration, not results.
  The source hashes in the protocol describe the locked study, not this
  later packaging. The tests check that the shared `research_signals.py`
  decision function is still the registered file. The historical replay
  needs separately authorized inputs; this public fixture does not rerun it.

## Verify the Pine v6 reference

[SubMOA-Path-Setup-v6.pine](pine/SubMOA-Path-Setup-v6.pine) is an
**unproven single-symbol setup**. It is neither a portfolio strategy nor
a replacement for [the original indicator](../../sniper_rebuild.pine).
Do not open an unrestricted chart: an in-script time filter does not
restrict downloaded history.

| Capability | Python | Pine reference |
|---|---|---|
| Confirmed 15-minute bar, session clock, lagged path and day balance | Yes | Yes |
| Positive-return ranking and choice of two stocks | Cross-sectional | No |
| Portfolio cash, settlement and risk | Whole-share cash book | Fixed 25-share simulation |
| Commissions and fills | Size-dependent fees and friction model | Fixed 2.50 USD per side and six ticks of slippage |
| Option quotes, packages and assignment | Synthetic tests only | No |
| Broker or live alert delivery | None | None; setup messages are simulation-only |

The optional JavaScript check uses Node.js and PineTS 0.13.2, not the
TradingView compiler. Work in a disposable source export so no packages
are installed in the scanner. The npm setup alone can require registry
access. If the pinned runtime is already installed there, skip that step.

```sh
scratch="$(mktemp -d)"
git archive HEAD -- research/b01 research/__init__.py research_signals.py | tar -xf - -C "$scratch"
cd "$scratch/research/b01/pine"
npm install --prefix . --ignore-scripts --no-audit --no-fund --no-save --package-lock=false pinets@0.13.2
node check_path.mjs
```

The check generates candles in memory, compares the Pine plots, setup
messages, fill clocks, protection and exits against Python, and fails on
a mismatch. It also checks a changed future, a missing bar, an absent
session, a wrong interval and synthetic out-of-window inactivity. It
does not test native compilation, realtime execution or profitability.

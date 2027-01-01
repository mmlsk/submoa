<img src="web/mark.svg" width="44" align="left" alt="">

# SubMOA

SubMOA scores US stocks and ETFs every five minutes on 13 chart
conditions and tests, on paper and in the open, whether its signals make
money with short-dated options.

**There is no evidence yet that they do.** The rule that will decide was
fixed before the first counted session. This is research software, not
financial advice.

![The SubMOA page with an open paper trade, price bars, scores and results](docs/img/page.png)

<sub>Example screen: real price bars and scores from 31 December 2026. The
paper trades and their results are made up.</sub>

## Start

Needs Python 3.11 or newer. No packages, no broker account, no key.

```bash
git clone https://github.com/mmlsk/submoa.git && cd submoa
./submoa start      # prints the address of the page
./submoa check      # tests every data channel
./submoa alerts     # makes a private ntfy topic and sends a test
```

| Command | What it does |
|---|---|
| `submoa start` `stop` `restart` | Run it in the background |
| `submoa status` | Is it running, and what is it doing |
| `submoa check` | Test every data channel, recording nothing |
| `submoa alerts` | Show the phone-alert topic and send a test |
| `submoa backup` `restore` | Copy the databases, or bring a copy back |
| `submoa connect` `disconnect` | Optional: add or remove your own Freedom24 key (Mac only) |
| `submoa report` | Running figures |
| `submoa modules` | Each setup on its own, on 1-, 5- and 15-minute bars: [entries and results so far](docs/modules.md) |
| `submoa verdict` | The pass or fail rule, at its fixed looks only |

The page opens only on the computer that runs it. It works while that
computer is awake and online, and your phone is told when it is not. To
run it day and night, put it [on a server](docs/server.md).

## Inspect a chart

Select SPY, QQQ or IWM on the [live page](docs/live-space.md#inspect-a-candle).
Choose **Indicators** or a condition name, then pin a candle to see its
readings. The selector beside Indicators switches between recorded
signals, paper positions, individual setups and hypothetical plans.
**SL / TP** shows risk levels in ETF prices.

For TradingView, choose **Pine** on the live page or use
[`sniper_rebuild.pine`](sniper_rebuild.pine). The [Pine v6 study](docs/scanner.md#pine-indicator-sniper_rebuildpine)
uses TradingView data and does not read or write the Python ledger.

## How a signal becomes a paper trade

![Price bars go to the scanner, then the ledger, then three checks, then a paper trade](docs/img/live-space-flow.svg)

It follows SPY, QQQ and IWM and sends no orders. Full rules:
[docs/live-space.md](docs/live-space.md).

## How it will be judged

![Results are judged after 40, 80, 160 and 240 sessions; chart of how often the rule passes or stops](docs/img/pass-fail-rule.svg)

A strategy with no edge passes about 1% of the time. A real but small one
is often missed. Full rule:
[docs/live-space-rule.md](docs/live-space-rule.md).

## Two separate tests

| | Live space | 12-symbol forward test |
|---|---|---|
| Follows | SPY, QQQ, IWM | Those three and nine large stocks |
| Measures | Option bid and ask, after commission | Share-price move; options estimated |
| Runs with | `./submoa start` | `live_forward.py`, on the owner's hosted runtime |
| Ledger | Its own, from 31 December 2026 | Its own, from 14 December 2026 |
| Read more | [live-space.md](docs/live-space.md) | [scanner.md](docs/scanner.md) |

Both use the same frozen scoring in `scanner.py`. Their results are never
combined.

## Documentation

| | |
|---|---|
| [Scanner](docs/scanner.md) | The 13 conditions, trade plans, Pine script, known limits |
| [Live space](docs/live-space.md) | Timing, quotes, paper trades, phone alerts, backup |
| [On a server](docs/server.md) | Installing, moving the data, updating |
| [Language model](docs/llm-space.md) | Plan for a model that reads and never decides |
| [Pass or fail rule](docs/live-space-rule.md) | What counts, when it is judged, how well it works |
| [Architecture](docs/architecture.md) | How the parts fit together |
| [Audits](docs/audits/README.md) | Dated reasoning behind each decision |
| [Changelog](CHANGELOG.md) | Versions and what changed |
| [AGENTS.md](AGENTS.md) | Rules for anyone changing the code |

Tests: `python3 -m unittest discover -p 'test_*.py'`

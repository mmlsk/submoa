# A safe place for a language model

**Status: plan, 2026-12-31.** Nothing here is built.

**The idea:** the model reads and gives an opinion; code decides. The model
sits outside the scanner. Code hands it a fixed sheet of numbers, checks
what comes back, and stores it. If any step fails there is no opinion, and
everything else goes on as before.

![The model sits in its own box: a sheet of numbers goes in, a checked answer comes out, and nothing leads back to the scanner](img/llm-space.svg)

## Two jobs, two kinds of model

| | Judge | Reviewer |
|---|---|---|
| Question | How likely is the target before the stop? | What happened today, in 120 words? |
| When | Once per on-time signal | Once after the close |
| Returns | One number from 0 to 1 | A short note, checked figure by figure |
| Suggested model | [Perplexity Decider v1.3](https://docs.perplexity.ai/docs/decisions/decisions) | A writing model, such as [Claude Sonnet 5.6](https://platform.claude.com/docs/en/about-claude/pricing) |
| Price per million tokens | USD 0.02 in, answer free | USD 2 in, USD 10 out |
| Estimate per month | Under USD 0.01 | About USD 0.70 |

The estimate assumes 21 sessions, 8 signals a day with 1,500 tokens each,
and one review a day with 6,000 tokens in and 2,000 out.

The Decider suits the judge's job because it answers only with a
probability. It cannot write text, so it cannot invent a figure or a
reason. Whether it can judge a price chart is unknown: it was made for
questions about text and images. Stage 2 below is there to find out.

## The box

| Boundary | How |
|---|---|
| Own process, own user | A second systemd service. It cannot read the ledger, the settings or the phone topic |
| One way in | A sheet built by code: fixed fields, numbers and labels only. No news, no web pages, no free text |
| One way out | Its own `llm.db`. The scanner, the paper trades and the rule never import or open it, and a test enforces that |
| No tools | No web search, no code, no files, no memory between calls |
| One address | It reaches only a local gate that forwards to the model's API and to nothing else |
| Its own key | A separate API key with a spending limit, readable by this service alone. Never in the repository |
| Checked answers | Fixed format and length. Every figure in a note must be on the sheet, or the note is dropped |
| Limits | 40 calls and USD 0.10 a day, 20 seconds a call, no second try |
| Off switch | `submoa llm off`, read before every call |
| Full record | Sheet, prompt, exact model version, raw answer, cost and time, stored before the outcome is known |

## What can go wrong

| Risk | What stops it |
|---|---|
| It invents a figure | The judge returns only a number; the reviewer's figures are matched with the sheet |
| Hidden instructions in a text it reads | It reads no outside text. News would need its own review first |
| It is slow or down | It runs after the trade decision, so nothing waits for it |
| The bill grows | Daily limit in code, second limit at the provider |
| The model changes quietly | An exact version is named, never "latest". A new version starts a new series |
| It has seen the future | Only live signals are judged. Old ones prove nothing: the model may have read about those days |
| It sounds convincing | Notes are labelled as a model's opinion and stand apart from the results |

## Stages

Each stage starts only when the one before it has met its conditions.

**0. The box, with a fake model.** No API, no cost.
- Tests for: no answer, broken answer, a wrong figure, limit reached,
  switched off, key missing, restart in the middle.
- With the box on and off, the ledger and the paper trades are identical,
  byte for byte.

**1. The reviewer.** One note after each close, for 10 sessions.
- No note with a figure that is not on the sheet gets through.
- Every failure ends as "no note", and the day's other work is unaffected.
- The owner finds at least 7 of 10 notes useful. If not, it is removed.

**2. The judge, in the shade.** Its number is stored with each on-time SPY
and QQQ signal. It is not shown until the trade has closed.
- Judged once, after 200 signals, about 48 sessions.
- It is useful only if its Brier score (average squared error of the
  probabilities) beats always answering with the usual hit rate known
  beforehand, with a 95% interval above zero.
- Otherwise it is switched off.

**3. The judge as a filter, on paper.** A second paper series skips the
signals it rates low, beside the unfiltered one. It needs its own rule,
written before it starts, and counts from zero.

**4. Real orders.** Never sent by a model. A person or fixed code decides.

## Order of work

The box should live on the server, because own users and a closed network
come from systemd. So: server first, then stages 0 and 1. Neither touches
the running test. Stage 2 can run beside it, because its number changes
nothing.

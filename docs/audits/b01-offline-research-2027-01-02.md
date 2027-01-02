# B01 decision: no demonstrated edge

**No promotion.** Of ten registered configurations, three equity rules
were rejected, one remained inconclusive and six option structures lacked
the necessary data. There is no finalist, effective session or new live
definition. Validation A was not opened. B remains sealed and C excluded.

## What was tested

The [registration](../../research/b01/protocol.json) was locked on
2027-01-01 at 23:14:35 CET against
[SubMOA 2.7.0](https://github.com/mmlsk/submoa/commit/3a96360c40b4391c0d60ae704ec5a3d63271c3fb).
The [trial register](../../research/b01/trials.csv) distinguishes the
ten tests from controls and exclusions. The research definition is
`submoa_laboratory_v1_2027-01-01`. No earlier scanner result was relabelled.

After calibration in 2016 and 2017, the simulation used 1,509 sessions
in six annual development folds, 2018 through 2023. The primary account
started at USD 25,000. Each rule was compared with its own prespecified
alternative under the same capital and execution constraints. Cash,
settlement, commissions, spread, slippage and impact were included.
Trade bars were price proxies, not proof of executable quotes.

| Rule | Net USD | Annual excess (pp) | 95% interval (pp) | Decision |
|---|---:|---:|---:|---|
| S01: Same-clock recurrence | −9,390.86 | −2.75 | −4.47 to −1.23 | Rejected |
| S02: Afternoon liquidity | −839.77 | −0.66 | −1.80 to +0.30 | Rejected; sparse |
| S03: Month-end rebalancing | +676.49 | +0.83 | −0.52 to +2.22 | Rejected; conditional ETF access |
| S04: Gradual information | +6,245.39 | +3.06 | −0.74 to +6.99 | Inconclusive |

Excess is 252 times mean daily net return relative to the matched
alternative, in percentage points. Idle days count. Intervals use 10,000
joint moving-block resamples of 21 sessions. The dependence adjustment
uses 20 lags. Holm correction covers all ten tests, including six unrun
options at p = 1.

## Why S04 did not advance

S04 favored consistent gains among positive 60-session leaders, rather
than ranking only by cumulative return. Its net Sharpe was 0.64 against
a 1.0 requirement. The annual excess fell short of 5 pp, the adjusted
t-statistic was 1.56 against 3.0 and the Holm p-value was 0.640 against
0.05. There were 130 simulated round trips on only 66 entry dates.

The two halves were positive. With doubled friction and one more bar of
latency, excluding the two strongest stressed days still left +2.01 pp.
But the five best relative days supplied 53.3% of total arithmetic
excess. Excluding the best 16 of 1,509 days in the registered
concentration test changed +3.06 pp to **−0.91 pp**. That failure alone
blocks promotion.

No adequate development-period listing and synchronized bid/ask history
was available for O00, O03, O14, O30, O60 or O120. Their incremental
value is unknown. Synthetic contract tests cannot establish an option
return. An equity result cannot substitute for an option test.

## What changed in the repository

The [offline harness and instructions](../../research/b01/README.md)
target the later [2.8.1 host](https://github.com/mmlsk/submoa/commit/3860843c4fea4deb8df34d6cb17f829fc875c084).
The only injected example is an invented S03 event, labelled as such.
The separate Pine v6 reference tests a necessary single-name condition,
not the S04 portfolio. Neither is enabled in normal scanner operation.
There are no provider adapters, market records, ledger exports or user
settings in this addition. No release or deployment is requested.

The next useful experiment would be a separately authorized replication
on genuinely new sessions, testing unchanged S04 against unchanged
momentum with point-in-time membership and executable quotes. It would
need every original gate, including concentration. No replication is
authorized by this record and no holdout is a substitute.

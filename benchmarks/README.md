# Benchmark comparison

The saved fixture run covers the same 20 questions in each mode. Fixture answers, usage, and failure cases come from `fixture_responses.json`. The saved times measure the local fixture pipeline, including any retrieval. Fixture results demonstrate the runner and inspector. Provider quality and savings require a separate measured provider run. [Saved fixture run](fixture-run.json) · [Interactive inspector](fixture-demo.html)

## Evidence by mode

| Mode | Evidence available to the model on a retrieval question |
| --- | --- |
| Always A | The question only |
| NeuroRoute | The estimator and any initial A or C answer receive the question only. Tier B receives up to two corpus excerpts matched by query keywords. B's verifier and a C answer after B reuse those excerpts. |
| Always C | The question only |

The evidence policy compares the three configured systems. Differences on retrieval questions can reflect both evidence access and the models. The outcome is descriptive for this curated set.

## Metrics

- **Accuracy** is the number of answers matching an accepted form divided by the number of scored queries. Failures on scored queries count as misses.
- **Failures** counts queries that ended without an answer. Internal verifier failures that lead to an answer remain visible in the call trace and confidence outcome.
- **Estimated cost** sums all attempted model calls, including reported usage from failed attempts. Unknown cost is `None` in Python and `null` in the saved run. The known subtotal adds all calculable call costs, including calls in queries with an unknown total.
- **Wall-clock latency** runs from query execution start through answer or failure. It includes retrieval and routing overhead. The report shows the median and nearest-rank p95 over all queries.
- **Tier distribution** shows the initial selection and the tier that supplied each returned answer. Failed queries contribute to initial counts when a tier was selected. **Escalation rate** uses hops selected over all queries, including failed escalations.

## Saved fixture comparison

| Mode | Matched / scored | Failures | Estimated total | Known subtotal | Median / p95 | Initial A / B / C | Returned A / B / C | Escalation |
| --- | ---: | ---: | ---: | ---: | ---: | --- | --- | ---: |
| Always A | 7 / 20 | 1 | $0.001488 | $0.001488 | 0.015 / 0.042 ms | 20 / 0 / 0 | 19 / 0 / 0 | 0 / 20 |
| NeuroRoute | 18 / 20 | 1 | `None` | $0.014110 | 0.122 / 0.260 ms | 6 / 6 / 8 | 4 / 5 / 10 | 5 / 20 |
| Always C | 14 / 20 | 1 | `None` | $0.005576 | 0.015 / 0.033 ms | 0 / 0 / 20 | 0 / 0 / 19 | 0 / 20 |

The fixture for `H04` includes a billed always-A failure. `H05` has a C failure with unreported usage, so the NeuroRoute and always-C totals are unknown. `R04` includes a billed verifier failure and a successful escalation. `R01` shows both original handbook excerpts on the B → C route. [Reproduction commands](../README.md#benchmark-and-demo)

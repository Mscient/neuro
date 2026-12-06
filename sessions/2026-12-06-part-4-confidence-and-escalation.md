# Part 4 confidence and escalation — 2026-12-06

## Goal

Verify the initial answer with its own model, allow one escalation when needed, and account for every provider attempt.

## Changes

- Added `ConfidenceVerifier` in `confidence.py`. It validates a JSON score and records the verification call, including usage from provider failures when available.
- Tier B returns the excerpts it used to answer. The verifier reuses their text and order, and the router passes them to tier C on escalation.
- Connected verification to `ConfiguredRouter` through the `verifier` parameter. The trace records the initial confidence, verification outcome, and escalation decision. Answer errors carry the trace collected before failure.
- Added offline routing tests and updated the README and session index.

## Decisions and assumptions

- A score greater than or equal to the configured threshold keeps the initial answer. The default 0.7 is a provisional cutoff for evaluation.
- Low confidence, malformed verifier output, and verifier provider failures trigger one hop from A or B. The router returns the higher tier's answer after a hop. At initial tier C it returns the C answer and records the verification outcome.
- A failed higher-tier answer raises an error with the selected escalation destination and all available call records.
- Self-reported confidence can miss errors. The benchmark should compare scores against answer quality and measure the overhead of verification.

## Open work

- Build the benchmark and demo in Part 5.
- Measure the effect of confidence and escalation on answer quality, latency, and cost.

## Verification

Ran `python -m unittest discover -s tests -v` in the staged editable environment. All ten offline tests passed. The tests also check tier B excerpt reuse, known and unknown usage on verifier failure, and ordered traces on provider and configuration failures after escalation.

The extended B → C regression reproduced the missing evidence before the fix. Afterward, C's prompt contained the question and both original excerpts in order. Retrieval ran once, the trace contained four calls, and the response carried C's answer. All ten offline tests passed.

The five review cases used a mocked provider and a configured threshold of 0.75.

| Case | Initial score | Route | Outcome |
| --- | ---: | --- | --- |
| Exact threshold | 0.75 | A | Initial A answer accepted |
| A to B | 0.40 | A → B | Returned B answer after low confidence |
| B to C | 0.45 | B → C | B's verifier and C used the original excerpts. Returned C's answer. |
| Low confidence at C | 0.15 | C | Returned C answer and recorded low confidence |
| Malformed verifier response | Unavailable | A → B | Boolean score triggered a hop and returned B answer |

The A → B trace used the following fixture prices and latencies.

| Call | Input / output tokens | USD per million input / output tokens | Latency | Estimated cost |
| --- | ---: | ---: | ---: | ---: |
| Estimate | 100 / 20 | $1 / $2 | 31.25 ms | $0.00014 |
| Answer on A | 200 / 50 | $1 / $2 | 125 ms | $0.00030 |
| Verify on A | 300 / 10 | $1 / $2 | 62.5 ms | $0.00032 |
| Answer on B | 250 / 60 | $2 / $4 | 187.5 ms | $0.00074 |
| **Total** | | | **406.25 ms** | **$0.00150** |

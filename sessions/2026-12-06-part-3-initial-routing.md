# Part 3 initial routing — 2026-12-06

## Goal

Estimate query complexity, choose the initial tier, and account for both provider calls.

## Changes

- Added the structured estimator in `estimator.py`, including a call trace for malformed output and estimator provider errors.
- Added `RoutingPolicy` and `ConfiguredRouter` in `router.py`. The router attaches available call accounting to terminal answer provider failures and attaches the decision and estimator trace to tier configuration errors.
- Added separate estimator model and rate settings. Routing traces expose the parsed estimate, summed model-call latency, and total estimated cost.
- Updated the README and session index.

## Decisions and assumptions

- Retrieval takes priority because tier B can receive context. Multi-step reasoning comes next, then the difficulty bands. The default cutoffs are 5 for B and 8 for C.
- A malformed response or estimator provider error uses the configurable fallback tier, B by default. The trace keeps valid usage supplied by a failed provider call.
- The latency total measures provider-call time. Any missing price or token count makes the estimated cost of that call unknown, which makes the query total `None`.

## Open work

- Add confidence checks and single-hop escalation in Part 4.
- Evaluate estimator accuracy and tune tier thresholds using benchmark cases.

## Verification

- Ran `python -m unittest discover -s tests -v` in the staged editable environment. All four tests passed, including the existing accounting regression.
- Exercised four routes with an in-memory provider and a fixed clock. Also checked wrong signal types, a missing field, a non-object, and difficulty above 10.
- Reproduced the missing trace with malformed estimator output and an unconfigured fallback tier B. After the fix, `ConfigurationError.trace` held the fallback decision, one estimate call, and a $0.00014 total. All five offline tests passed.

| Query | Estimator signals | Tier | Reason | Total estimated cost |
| --- | --- | --- | --- | --- |
| What is 2 + 2? | 2, retrieval false, multi-step false | A | Difficulty below 5 | $0.00044 |
| Compare two policy revisions in the project handbook. | 9, retrieval true, multi-step true | B | Retrieval required | $0.00074 |
| Apply a discount, then calculate tax. | 3, retrieval false, multi-step true | C | Multi-step reasoning required | `None`, tier C rates unset |
| What is the capital of France? | Incomplete JSON | B | Fallback after malformed estimator output | $0.00074 |

The malformed-output route selected B and recorded these calls in order.

| Stage | Input tokens | Output tokens | USD per million input/output tokens | Latency | Estimated cost |
| --- | ---: | ---: | --- | ---: | ---: |
| Estimate | 100 | 20 | $1 / $2 | 31.25 ms | $0.00014 |
| Answer on B | 200 | 50 | $2 / $4 | 125 ms | $0.00060 |
| **Total** | | | | **156.25 ms** | **$0.00074** |

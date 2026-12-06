# Part 5 benchmark and demo — 2026-12-06

## Goal

Compare the three routing modes on a fixed query set and make each result and call trace inspectable.

## Changes

- Added 20 scored benchmark questions with stable IDs and a six-excerpt fictional handbook corpus.
- Added the three-mode runner, normalized grading, and wall-clock and call accounting. Saved 60 fixture results with per-mode summaries.
- Added a self-contained HTML inspector for selecting a query and comparing the answer, evidence, routing decision, failure, and calls for all three modes.
- Documented fixture replay and provider-run commands, evidence policies, and metric definitions.

## Decisions and assumptions

- The two fixed-tier baselines use the question only. The router uses lexical corpus retrieval when it reaches B. B's verifier and C after B receive the same excerpts.
- All 20 questions use local short-answer grading. Scored failures count as misses. Grading aliases stay outside model prompts.
- Fixture replies and usage are scripted. Wall-clock measurements describe the local fixture pipeline, including retrieval. The staged environment lacks a complete provider configuration for a measured run.

## Open work

- Run the benchmark with a configured provider and record its model IDs and rates before making savings or quality claims.
- Expand beyond the curated set and evaluate whether the confidence threshold transfers.

## Verification

- All 13 offline tests passed. The new tests check that retrieval occurs inside the timer, grading aliases stay out of model prompts, the baselines receive the same question, and failures retain available accounting.
- Replayed all 60 fixture results and matched the answers, traces, costs, and summaries apart from timing measurements.
- Rendered the HTML in headless Chrome and selected `R01` and `H05`. All three mode views updated and showed the expected evidence and failure details.

[Fixture run](../benchmarks/fixture-run.json) · [Interactive inspector](../benchmarks/fixture-demo.html) · [Comparison and metric definitions](../benchmarks/README.md)

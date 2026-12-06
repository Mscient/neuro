# NeuroRoute implementation plan

Implement the parts in order. Each part is intended to be one reviewable work session. Do not move to the next part until the current part's scope is complete and reviewed.

## Project structure

```text
.
├── README.md
├── IMPLEMENTATION_PLAN.md
├── src/
│   └── neuroroute/
│       ├── __init__.py
│       ├── schemas.py
│       ├── config.py
│       ├── router.py
│       ├── estimator.py
│       ├── tiers.py
│       ├── retrieval.py
│       ├── confidence.py
│       ├── cost_tracker.py
│       └── app.py
├── data/
│   ├── README.md
│   └── test_queries.json
├── benchmarks/
│   └── README.md
└── sessions/
    ├── README.md
    └── YYYY-MM-DD-topic.md
```

The Python files are responsibility placeholders. Provider, framework, model, and retrieval choices remain open until implementation decisions are made.

## Part 1 — Foundation and shared contracts

**Goal:** Make a small, coherent Python package skeleton with shared request, response, routing-decision, and trace shapes. Add configuration loading that reads secrets from environment variables and does not contain real credentials. Define interfaces for model tiers and the router without choosing a provider.

**Subparts:**

1. Choose and document a Python version and minimal project setup.
2. Define typed data shapes for a query, tier result, confidence result, routing trace, and final response.
3. Define configuration fields for tier names/model identifiers, confidence threshold, and optional provider credentials via environment variables.
4. Specify provider and router interfaces with clear error behavior.
5. Update the README with decisions and record the session.

**Ready for review when:** imports and contracts are consistent, no credentials are committed, provider choice remains configurable, and the documentation identifies any decisions that still need input.

**Prompt:**

> Implement Part 1 from `IMPLEMENTATION_PLAN.md`: establish the minimal Python project setup, shared typed contracts, and configuration/interface skeleton for NeuroRoute. Do not make live model calls or choose a provider. Read the existing README and session notes first. Keep the implementation small and explain any assumptions. Never put secrets in files. Update the README's Recent updates table and add a dated note under `sessions/` with changes, decisions, open work, and verification performed. Show me the resulting file list and summarize the key contracts and decisions for review.

## Part 2 — Tier execution, retrieval, and instrumentation

**Goal:** Implement the three-tier execution boundary and end-to-end call accounting. Tier A is the small model; tier B is the medium model with optional retrieval context; tier C is the heavy model. Record latency and token usage for every provider call, then calculate estimated cost from configurable rates.

**Subparts:**

1. Implement a provider adapter behind the Part 1 interface, configured from environment variables.
2. Add model identifiers and input/output rates as configuration, not hard-coded assumptions in routing logic.
3. Implement tier A/B/C calls and a retrieval boundary for tier B.
4. Record per-call latency, token counts, model/tier, and estimated cost; define behavior when usage or pricing data is unavailable.
5. Update the README and session log with provider decisions and limitations.

**Ready for review when:** all tiers use the same provider boundary, tier B can receive retrieved context, calls produce structured accounting data, and missing usage/pricing is represented honestly rather than silently treated as zero.

**Prompt:**

> Implement Part 2 from `IMPLEMENTATION_PLAN.md`: add configurable tier A/B/C execution, a retrieval interface used by tier B, and per-call latency/token/cost accounting. First inspect the current contracts and README. Keep provider calls behind an adapter and read credentials only from environment variables; do not commit secrets. Make cost rates configurable and explicitly handle unavailable token or pricing data. Do not change routing or escalation policy beyond what is needed to connect the tier interface. Update the README Recent updates table and add a dated session note. Do not start Part 3. Summarize files changed, provider assumptions, and any manual setup I need to do.

## Part 3 — Complexity estimation and initial tier selection

**Goal:** Estimate query difficulty and choose the initial tier using a predictable, documented policy. Include the estimator call itself in cost and latency totals.

**Subparts:**

1. Define the estimator output: difficulty score, retrieval need, and multi-step reasoning flag.
2. Parse structured estimator output robustly and define a safe fallback for malformed output.
3. Implement a configurable mapping from estimator signals to tiers A/B/C.
4. Connect initial selection to `router.py` and include estimator accounting in the query trace.
5. Update the README and session log with policy choices and known limitations.

**Ready for review when:** a query receives a documented initial tier, malformed estimates do not crash routing, estimator overhead appears in totals, and the selection policy can be adjusted without editing provider code.

**Prompt:**

> Implement Part 3 from `IMPLEMENTATION_PLAN.md`: add structured query-complexity estimation and initial tier selection, then connect them through the router. Read the current contracts and session notes first. Return difficulty, retrieval need, and multi-step reasoning signals; define a safe fallback for invalid estimator output. Make thresholds and tier mapping configurable, and include estimator cost and latency in the query trace. Do not implement confidence checks or escalation yet. Update the README Recent updates table and add a dated session note. Do not start Part 4. Show the selection policy with a few illustrative inputs and explain its limitations.

## Part 4 — Confidence checks and bounded escalation

**Goal:** Ask the answering tier to assess its answer, then escalate at most one tier if confidence is below a configurable threshold. The higher-tier answer is the returned answer after escalation.

**Subparts:**

1. Define a structured confidence result and prompt/interface for self-verification.
2. Apply confidence checks to tier results, passing query and relevant retrieval context.
3. Implement one-hop escalation only: A to B or B to C; no second escalation.
4. Record confidence, escalation reason, source tier, destination tier, and all call costs/latencies.
5. Update README and session notes with threshold rationale and risks of self-reported confidence.

**Ready for review when:** escalation is bounded to one hop, confidence and escalation are visible in the trace, and total cost/latency includes every estimator, answer, and verifier call.

**Prompt:**

> Implement Part 4 from `IMPLEMENTATION_PLAN.md`: add answer confidence checking and bounded single-hop escalation. Read the current router, contracts, and README first. Use a configurable confidence threshold; permit A-to-B or B-to-C escalation only, never a second hop. Preserve the higher-tier answer after escalation and record confidence, reason, from/to tiers, and all call costs/latencies. Handle malformed confidence output safely. Do not build the benchmark or UI yet. Update the README Recent updates table and add a dated session note. Do not start Part 5. Summarize the escalation flow and any limitations for review.

## Part 5 — Benchmark, comparison, and demo

**Goal:** Measure the router on a curated query set and compare it with always-A and always-C baselines. Present routing decisions and measured results in a minimal demo.

**Subparts:**

1. Populate `data/test_queries.json` with a small, labeled set covering easy, multi-step, retrieval-dependent, and hard/ambiguous queries.
2. Run the same inputs through NeuroRoute, always-A, and always-C modes.
3. Report quality on answerable labeled items, cost, latency, tier distribution, and escalation rate.
4. Build a minimal UI that shows per-query routing and aggregate comparison results.
5. Update README and session notes with the measured results, setup steps, and evaluation limitations; do not claim generality from a small curated set.

**Ready for review when:** the three modes use the same query set, metric definitions are visible, measured results include router overhead, and the UI labels the curated evaluation as a demonstration.

**Prompt:**

> Implement Part 5 from `IMPLEMENTATION_PLAN.md`: create the curated benchmark inputs, compare NeuroRoute with always-A and always-C on the exact same queries, and build a minimal demo view of decisions and aggregate results. Read the current README and session notes first. Include router/estimator/verifier overhead in cost and latency, state metric definitions, and label the small curated evaluation as a demonstration rather than a general claim. Keep the existing architecture unless a necessary issue is found; explain any needed changes. Update the README Recent updates table with setup instructions and actual measured results, and add a dated session note. Do not invent or fill in results that were not measured. Summarize how to run the demo and the evaluation limitations for review.

## Review handoff

After each part, pause for review before starting the next one. Review should cover the changed files, whether the part meets its ready-for-review criteria, configuration/secrets handling, and whether the README and session note accurately record the work. Keep a short list of fixes before proceeding.

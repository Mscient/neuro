# NeuroRoute

NeuroRoute is a prototype for adaptive inference routing: send each query to the least expensive model tier likely to answer it well, check confidence, and escalate when needed. The project is intended for the AI track of SpectoV National Hackathon 2026.

## Project status

**Status:** Part 5 benchmark and demo are ready for review with a saved fixture run.

The project workspace was empty when maintenance tracking was initialized. The research PDF is a planning source, not evidence that any feature or evaluation has been implemented.

## Goals

- Route queries across three compute tiers (small, medium with retrieval, and heavy).
- Estimate query complexity, check answer confidence, and escalate at most one tier.
- Record per-call and per-query latency, token usage, estimated cost, selected tier, and escalation.
- Compare NeuroRoute against always-small and always-heavy baselines on the same query set.
- Report measured quality alongside cost and latency; describe the curated evaluation set as a demonstration rather than a general result.

## Proposed design

The research plan proposes a lightweight complexity-estimation call, tier selection, model execution, self-verification, and return-or-escalate. It proposes one provider across the tiers, a small retrieval index for the medium tier, and an escalation cap of one hop. These are planned choices and may be revised as implementation begins.

## Planned implementation sequence

See [IMPLEMENTATION_PLAN.md](IMPLEMENTATION_PLAN.md) for the five implementation parts, their subparts, and copy-ready prompts.

The code scaffold follows the research plan: `src/neuroroute/` contains the routing modules, `data/` is for benchmark inputs, and `benchmarks/` is for evaluation work.

## Python setup

Use Python 3.11 or newer. From an active virtual environment, install the package from the project root with `python -m pip install -e .`. The package has no runtime dependencies.

`neuroroute.config.load_config()` reads process environment variables. Blank values use the defaults.

| Environment variable | Default |
| --- | --- |
| `NEUROROUTE_TIER_A_NAME`, `NEUROROUTE_TIER_B_NAME`, `NEUROROUTE_TIER_C_NAME` | `small`, `medium`, `heavy` |
| `NEUROROUTE_TIER_A_MODEL_ID`, `NEUROROUTE_TIER_B_MODEL_ID`, `NEUROROUTE_TIER_C_MODEL_ID` | Unset until model IDs are selected |
| `NEUROROUTE_CONFIDENCE_THRESHOLD` | `0.7`, a provisional value in the inclusive range `[0, 1]` |
| `NEUROROUTE_PROVIDER_API_KEY` | Unset. Supply credentials through the process environment when the endpoint requires authentication. |
| `NEUROROUTE_PROVIDER_URL` | Unset. Set the full Chat Completions endpoint URL to use the HTTP adapter. |
| `NEUROROUTE_ESTIMATOR_MODEL_ID` | Unset. Required when constructing the complexity estimator. |
| `NEUROROUTE_ESTIMATOR_INPUT_USD_PER_MILLION_TOKENS`, `NEUROROUTE_ESTIMATOR_OUTPUT_USD_PER_MILLION_TOKENS` | Unset. Set both rates to estimate the cost of the estimator call. |
| `NEUROROUTE_TIER_{A,B,C}_INPUT_USD_PER_MILLION_TOKENS`, `NEUROROUTE_TIER_{A,B,C}_OUTPUT_USD_PER_MILLION_TOKENS` | Unset. Replace `{A,B,C}` with the tier letter and set both USD rates for each tier to estimate cost. |

`ModelProvider`, `TierExecutor`, and `Router` are synchronous Python protocols. The router response pairs the answer with a trace of the tier decision, any escalation, confidence, and ordered model calls. Missing usage or cost is represented by `None`.

Blank query text raises `ValueError`. Invalid or missing required settings raise `ConfigurationError`. The provider interface specifies `ProviderError` for failed model calls, and the router interface specifies `RoutingError` when routing cannot produce an answer.

## Tier execution

Create a `ChatCompletionsProvider` and pass it to `ConfiguredTierExecutor` along with the configuration returned by `load_config()`. The adapter sends synchronous POST requests to a caller-configured Chat Completions-compatible endpoint. Set a model ID for each tier you plan to use. Supply pricing to calculate estimated costs. Authenticated requests require HTTPS.

Tier B uses explicit context passed to `execute()` or, when that context is empty, calls the injected `Retriever` if one is configured. Tier A sends the query text. Tier C also accepts excerpts supplied by the router on escalation. Each successful call returns a trace with provider-call latency, model and tier, token counts, and estimated USD cost. A failed provider call exposes its trace through `ProviderError.call`, including valid token counts reported with an unusable answer. Cost is `None` when either token count or rate is unavailable. A reported zero count or configured zero rate is valid.

The mocked output-limit check confirms that `ProviderError.call` records 100 input tokens, 20 output tokens, and **$0.00014** in estimated cost at respective rates of $1 and $2 per million tokens.

## Initial routing

Construct a `ComplexityEstimator(provider, config.estimator)` and a `ConfiguredTierExecutor(config, provider)`, then pass both to `ConfiguredRouter`. The router calls the estimator once and obtains an initial answer from the selected tier.

The default `RoutingPolicy` applies the first matching rule.

1. `needs_retrieval` selects B, even for a high difficulty score or a multi-step query. Tier B can fetch excerpts through the configured retriever.
2. `multi_step` selects C.
3. Difficulty 8–10 selects C, 5–7 selects B, and 1–4 selects A.

Pass a `RoutingPolicy` to `ConfiguredRouter` to override the medium and heavy thresholds, rule targets, or fallback tier. The thresholds satisfy `1 <= medium < heavy <= 10`. These defaults are heuristics for review.

The estimator expects a JSON object with an integer difficulty in 1–10 and boolean `needs_retrieval` and `multi_step` fields. Invalid JSON, missing or invalid fields, and estimator provider errors select the fallback tier, B by default.

The trace records the parsed signals when available, the selection reason, and calls in execution order. The estimator's latency and any reported usage count toward the trace even on fallback. `total_call_latency_ms` sums provider-call time. `total_estimated_cost_usd` is `None` when any recorded call has an unknown cost. A terminal answer provider failure exposes available accounting via `RoutingError.trace`. If the selected tier lacks a model ID, `ConfigurationError.trace` carries the decision and estimator call. The offline regression confirms a single recorded estimator call and a $0.00014 estimated total when malformed output selects an unconfigured fallback tier B. The session note includes four offline examples. [Part 3 initial routing](sessions/2026-12-06-part-3-initial-routing.md)

## Confidence and escalation

Pass `verifier=ConfidenceVerifier(config, provider)` to `ConfiguredRouter`, using the same provider as the tier executor. The verifier calls the initial answering model with the query and answer. For tier B, it also receives the exact excerpts used to generate that answer.

The verifier expects a JSON object with a numeric `score` from 0 to 1 and an optional text `reason`. A score at or above `NEUROROUTE_CONFIDENCE_THRESHOLD` keeps the initial answer. A lower score triggers one hop from A to B or from B to C. The router checks the initial answer once and returns the higher tier's answer after a hop. At C, it keeps the C answer and records below-threshold confidence.

On B → C escalation, C receives the original question and B's excerpts in order. The offline regression confirmed one retrieval, four traced provider calls, and C's returned answer.

Malformed verifier output and verifier provider errors leave the score unavailable. Both trigger a single hop from A or B and keep the answer at C, with a distinct outcome in the trace. An answer provider error raises `RoutingError`. A missing model setting raises `ConfigurationError`. In both cases, the error trace retains available calls and identifies the escalation destination if selected.

`RoutingTrace.confidence` describes the initial answer, and `confidence_outcome` records whether verification accepted the answer, found low confidence, received malformed output, or hit a provider failure. The trace records every provider attempt in order, with latency, reported token usage, and estimated cost. The total cost is `None` when any call cost is unknown.

The default cutoff of 0.7 is provisional. Self-reported confidence needs benchmark calibration against answer quality. [Part 4 confidence and escalation](sessions/2026-12-06-part-4-confidence-and-escalation.md)

## Benchmark and demo

The curated evaluation has 20 scored queries and a six-excerpt fictional handbook corpus. The runner compares always-A, NeuroRoute with verification, and always-C on the same questions. The fixed-tier baselines receive the question only. NeuroRoute can retrieve evidence on tier B, which also supplies its verifier and an escalated C answer. The grading rules are applied after the calls.

From the project root in an active virtual environment, regenerate the fixture run and its interactive report.

```shell
python -m neuroroute.benchmark --output benchmarks/fixture-run.json
python -m neuroroute.app benchmarks/fixture-run.json --output benchmarks/fixture-demo.html
```

Open `benchmarks/fixture-demo.html` and select a query to compare the three modes. The fixture run uses scripted answers, usage, and failure cases. Recorded timings are local wall-clock measurements of the fixture pipeline. [Fixture demo](benchmarks/fixture-demo.html) · [Saved run](benchmarks/fixture-run.json) · [Metrics and comparison](benchmarks/README.md)

To collect provider results, set the endpoint, estimator and tier model IDs, and any required credential through the process environment. Supply model rates to estimate cost. The provider run saves a separate report.

```shell
python -m neuroroute.benchmark --live --output benchmarks/provider-run.json
python -m neuroroute.app benchmarks/provider-run.json --output benchmarks/provider-demo.html
```

## Maintenance and continuation

- For every project update, add a dated entry to **Recent updates** below and create or update a note in [`sessions/`](sessions/README.md).
- Keep session notes short and factual: purpose, changes made, decisions, open work, and verification performed (if any).
- At the start of a new session, read this README and the latest session note before changing implementation.
- Mark a planned item complete only after the corresponding work has actually been done.

## Recent updates

| Date | Update | Session note |
| --- | --- | --- |
| 2026-12-06 | Initialized project tracking from the research plan; no implementation changes. | [Project setup](sessions/2026-12-06-project-setup.md) |
| 2026-12-06 | Added the NeuroRoute source scaffold and five-part implementation plan with copy-ready task prompts. | [Project structure and plan](sessions/2026-12-06-project-structure.md) |
| 2026-12-06 | Added Python packaging, shared contracts, and environment-backed configuration for Part 1. | [Part 1 foundation](sessions/2026-12-06-part-1-foundation.md) |
| 2026-12-06 | Added configurable tier execution, tier B retrieval, and per-call accounting for Part 2. | [Part 2 tier execution](sessions/2026-12-06-part-2-tier-execution.md) |
| 2026-12-06 | Preserved reported token usage and estimated cost when an answer is unusable. | [Part 2 tier execution](sessions/2026-12-06-part-2-tier-execution.md#verification) |
| 2026-12-06 | Added complexity estimation, configurable initial tier selection, and ordered call totals. | [Part 3 initial routing](sessions/2026-12-06-part-3-initial-routing.md) |
| 2026-12-06 | Preserved estimator accounting when the selected tier lacks a model ID. | [Part 3 initial routing](sessions/2026-12-06-part-3-initial-routing.md#verification) |
| 2026-12-06 | Added model confidence checks and single-hop escalation with accounting for failed calls. | [Part 4 confidence and escalation](sessions/2026-12-06-part-4-confidence-and-escalation.md) |
| 2026-12-06 | Preserved tier B's retrieved evidence on B → C escalation. | [Part 4 confidence and escalation](sessions/2026-12-06-part-4-confidence-and-escalation.md#verification) |
| 2026-12-06 | Added the curated benchmark, three-mode query inspector, and saved fixture run. | [Part 5 benchmark and demo](sessions/2026-12-06-part-5-benchmark-and-demo.md) |

## Research source

The initial scope and architecture are summarized from `NeuroRoute — Research Document.pdf` supplied with the project request. Keep the source PDF with the project materials if it should be available to future contributors.

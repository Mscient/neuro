# Part 2 tier execution — 2026-12-06

## Goal

Run the configured A, B, and C tiers through the reviewed provider interface and record each model call.

## Changes

- Added a configurable Chat Completions adapter in `provider.py` and extended `config.py` with endpoint and per-tier rate settings.
- Added `ConfiguredTierExecutor` in `tiers.py` and the `Retriever` protocol in `retrieval.py`.
- Added USD cost estimation in `cost_tracker.py` and recorded model, tier, latency, usage, and cost in the existing call trace.
- Documented setup and added this note to the README update table and session index.
- Preserved reported token usage and estimated cost on `ProviderError.call` when a provider response contains an unusable answer.

## Decisions and assumptions

- The adapter assumes a Chat Completions-compatible HTTP endpoint. The endpoint, model IDs, and rates come from the environment. Use HTTPS when providing an API key through the environment.
- Tier B uses pre-supplied context first, then retrieval if configured. The latency timer covers the provider call.
- Missing values for usage or rates yield an unknown cost. An actual zero is valid. Failed provider calls carry their elapsed time and any valid reported usage. Cost uses the same rates as successful calls.

## Open work

- Select an endpoint and models for a live smoke check, supply pricing, and plug in a retriever when a corpus is available.
- Review Part 2 before adding estimator calls and query-level aggregation in Part 3.

## Verification

- Reinstalled the package offline in an editable virtual environment on Python 3.13.2. The import probe resolved to `C:\Users\prash\AppData\Local\Temp\neuroroute-part1-s076hsfn\verify\src\neuroroute\__init__.py` in the working copy.
- Checked all three tiers, tier B context precedence, missing and zero usage or rates, HTTP request and response parsing, and failure traces using stubs and mocked HTTP. No live endpoint was contacted.
- Checked the README and session links and verified the original Part 1 archive contents.
- Ran `python -m unittest discover -s tests -v` in the staged editable virtual environment. The mocked empty answer reproduced the missing usage before the fix. After the fix, `ProviderError.call` recorded 100 input tokens, 20 output tokens, and $0.00014 at respective rates of $1 and $2 per million tokens.

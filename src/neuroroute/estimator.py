"""Estimate query complexity with one accounted provider call."""

import json
from dataclasses import dataclass
from time import perf_counter

from .config import ConfigurationError, TierConfig
from .cost_tracker import estimate_cost_usd
from .schemas import CallTrace, ComplexityEstimate, ModelResult, Query
from .tiers import ModelProvider, ProviderError


@dataclass(frozen=True)
class EstimationResult:
    estimate: ComplexityEstimate | None
    call: CallTrace
    fallback_reason: str | None = None


class ComplexityEstimator:
    def __init__(self, provider: ModelProvider, settings: TierConfig) -> None:
        if not settings.model_id:
            raise ConfigurationError("NEUROROUTE_ESTIMATOR_MODEL_ID is required")
        self._provider = provider
        self._settings = settings
        self._model_id = settings.model_id

    def estimate(self, query: Query) -> EstimationResult:
        prompt = (
            "Classify the query. Return a JSON object with an integer difficulty from "
            "1 (simple) to 10 (very hard), a boolean needs_retrieval for whether "
            "external context is required, and a boolean multi_step for whether "
            "the answer needs multiple reasoning steps. Use the keys difficulty, "
            "needs_retrieval, and multi_step. Return only the JSON object.\n\n"
            f"Query text\n{json.dumps(query.text, ensure_ascii=False)}"
        )
        started_at = perf_counter()
        try:
            outcome: ModelResult | ProviderError = self._provider.generate(
                model_id=self._model_id, prompt=prompt
            )
        except ProviderError as error:
            outcome = error
        latency_ms = (perf_counter() - started_at) * 1_000

        call = CallTrace(
            stage="estimate",
            model_id=self._model_id,
            latency_ms=latency_ms,
            input_tokens=outcome.input_tokens,
            output_tokens=outcome.output_tokens,
            estimated_cost_usd=estimate_cost_usd(
                self._settings,
                input_tokens=outcome.input_tokens,
                output_tokens=outcome.output_tokens,
            ),
        )
        if isinstance(outcome, ProviderError):
            return EstimationResult(None, call, "estimator call failure")

        estimate = _parse_estimate(outcome.text)
        if estimate is None:
            return EstimationResult(None, call, "malformed estimator output")
        return EstimationResult(estimate, call)


def _parse_estimate(text: str) -> ComplexityEstimate | None:
    try:
        data = json.loads(text)
    except (ValueError, RecursionError):
        return None
    if not isinstance(data, dict):
        return None

    difficulty = data.get("difficulty")
    needs_retrieval = data.get("needs_retrieval")
    multi_step = data.get("multi_step")
    if (
        type(difficulty) is not int
        or not 1 <= difficulty <= 10
        or not isinstance(needs_retrieval, bool)
        or not isinstance(multi_step, bool)
    ):
        return None
    return ComplexityEstimate(difficulty, needs_retrieval, multi_step)

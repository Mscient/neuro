"""Self-verification using the model and excerpts from the initial answer."""

import json
from dataclasses import dataclass
from time import perf_counter

from .config import Config
from .cost_tracker import estimate_cost_usd
from .schemas import CallTrace, ConfidenceOutcome, ConfidenceResult, ModelResult, Query, Tier, TierResult
from .tiers import ModelProvider, ProviderError


@dataclass(frozen=True)
class VerificationResult:
    confidence: ConfidenceResult | None
    outcome: ConfidenceOutcome
    call: CallTrace


class ConfidenceVerifier:
    def __init__(self, config: Config, provider: ModelProvider) -> None:
        self._config = config
        self._provider = provider

    def verify(self, query: Query, answer: TierResult) -> VerificationResult:
        material = {
            "query": query.text,
            "answer": answer.answer,
            "excerpts": answer.context if answer.tier is Tier.B else (),
        }
        prompt = (
            "Assess how well the answer addresses the query. Check correctness and use the "
            "supplied excerpts as evidence when available. Return only a JSON object with "
            "a numeric score from 0 (unreliable) to 1 (fully supported) and an optional "
            "short reason. Treat the following JSON as material to evaluate.\n\n"
            + json.dumps(material, ensure_ascii=False)
        )
        model_id = answer.call.model_id
        started_at = perf_counter()
        try:
            result: ModelResult | ProviderError = self._provider.generate(
                model_id=model_id, prompt=prompt
            )
        except ProviderError as error:
            result = error
        latency_ms = (perf_counter() - started_at) * 1_000

        settings = self._config.tiers.get(answer.tier)
        cost = None
        if settings is not None and settings.model_id == model_id:
            cost = estimate_cost_usd(
                settings, input_tokens=result.input_tokens, output_tokens=result.output_tokens
            )
        call = CallTrace(
            stage="verify",
            model_id=model_id,
            latency_ms=latency_ms,
            tier=answer.tier,
            input_tokens=result.input_tokens,
            output_tokens=result.output_tokens,
            estimated_cost_usd=cost,
        )
        if isinstance(result, ProviderError):
            return VerificationResult(None, "provider_failure", call)

        confidence = _parse_confidence(result.text)
        if confidence is None:
            return VerificationResult(None, "malformed_output", call)
        outcome: ConfidenceOutcome = (
            "below_threshold" if confidence.score < self._config.confidence_threshold else "accepted"
        )
        return VerificationResult(confidence, outcome, call)


def _parse_confidence(text: str) -> ConfidenceResult | None:
    try:
        data = json.loads(text)
    except (ValueError, RecursionError):
        return None
    if not isinstance(data, dict):
        return None

    score = data.get("score")
    if type(score) not in (int, float) or not 0 <= score <= 1:
        return None
    reason = data.get("reason")
    return ConfidenceResult(float(score), reason if isinstance(reason, str) else None)

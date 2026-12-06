"""Query routing with confidence checks and single-hop escalation."""

from dataclasses import dataclass, replace
from typing import Protocol

from .confidence import ConfidenceVerifier
from .config import ConfigurationError
from .estimator import ComplexityEstimator
from .schemas import (
    ComplexityEstimate,
    ConfidenceOutcome,
    Query,
    RouteResponse,
    RoutingDecision,
    RoutingTrace,
    Tier,
    TierResult,
)
from .tiers import ProviderError, TierExecutor


_NEXT_TIER = {Tier.A: Tier.B, Tier.B: Tier.C}
_ESCALATION_REASONS: dict[ConfidenceOutcome, str] = {
    "below_threshold": "Confidence below threshold",
    "malformed_output": "Malformed verifier output",
    "provider_failure": "Verifier provider call failed",
}


class RoutingError(RuntimeError):
    """Routing stopped before a response could be produced."""

    def __init__(self, *args: object, trace: RoutingTrace | None = None) -> None:
        super().__init__(*args)
        self.trace = trace


class Router(Protocol):
    def route(self, query: Query) -> RouteResponse:
        """Return an answer and its trace for a validated query.

        Raise ConfigurationError for missing required settings, with a trace
        if the selected tier failed configuration. Raise RoutingError when
        routing cannot produce an answer, chaining a terminal ProviderError
        when applicable.
        """
        ...


@dataclass(frozen=True)
class RoutingPolicy:
    """Choose a tier by retrieval need, multi-step reasoning, then difficulty."""

    medium_min_difficulty: int = 5
    heavy_min_difficulty: int = 8
    retrieval_tier: Tier = Tier.B
    multi_step_tier: Tier = Tier.C
    easy_tier: Tier = Tier.A
    medium_tier: Tier = Tier.B
    heavy_tier: Tier = Tier.C
    fallback_tier: Tier = Tier.B

    def __post_init__(self) -> None:
        if (
            type(self.medium_min_difficulty) is not int
            or type(self.heavy_min_difficulty) is not int
            or not 1 <= self.medium_min_difficulty < self.heavy_min_difficulty <= 10
        ):
            raise ConfigurationError(
                "Difficulty thresholds must be integers with 1 <= medium < heavy <= 10"
            )

    def select(self, estimate: ComplexityEstimate) -> RoutingDecision:
        if estimate.needs_retrieval:
            return RoutingDecision(self.retrieval_tier, "Retrieval required")
        if estimate.multi_step:
            return RoutingDecision(self.multi_step_tier, "Multi-step reasoning required")

        score = estimate.difficulty
        if score >= self.heavy_min_difficulty:
            return RoutingDecision(
                self.heavy_tier, f"Difficulty {score} meets heavy threshold {self.heavy_min_difficulty}"
            )
        if score >= self.medium_min_difficulty:
            return RoutingDecision(
                self.medium_tier, f"Difficulty {score} meets medium threshold {self.medium_min_difficulty}"
            )
        return RoutingDecision(
            self.easy_tier, f"Difficulty {score} is below medium threshold {self.medium_min_difficulty}"
        )


class ConfiguredRouter:
    def __init__(
        self,
        estimator: ComplexityEstimator,
        tiers: TierExecutor,
        policy: RoutingPolicy = RoutingPolicy(),
        *,
        verifier: ConfidenceVerifier | None = None,
    ) -> None:
        self._estimator = estimator
        self._tiers = tiers
        self._policy = policy
        self._verifier = verifier

    def route(self, query: Query) -> RouteResponse:
        estimation = self._estimator.estimate(query)
        if estimation.estimate is None:
            reason = estimation.fallback_reason or "an unavailable estimate"
            decision = RoutingDecision(self._policy.fallback_tier, f"Fallback after {reason}")
        else:
            decision = self._policy.select(estimation.estimate)

        trace = RoutingTrace(decision, (estimation.call,), estimate=estimation.estimate)
        initial = self._answer(decision.initial_tier, query, trace)
        trace = replace(trace, calls=(*trace.calls, initial.call))
        if self._verifier is None:
            return RouteResponse(initial.answer, trace)

        verification = self._verifier.verify(query, initial)
        trace = replace(
            trace,
            calls=(*trace.calls, verification.call),
            confidence=verification.confidence,
            confidence_outcome=verification.outcome,
        )
        next_tier = _NEXT_TIER.get(decision.initial_tier)
        escalation_reason = _ESCALATION_REASONS.get(verification.outcome)
        if next_tier is None or escalation_reason is None:
            return RouteResponse(initial.answer, trace)

        decision = replace(decision, escalated_to=next_tier, escalation_reason=escalation_reason)
        trace = replace(trace, decision=decision)
        context = initial.context if initial.tier is Tier.B else ()
        escalated = self._answer(next_tier, query, trace, context=context)
        trace = replace(trace, calls=(*trace.calls, escalated.call))
        return RouteResponse(escalated.answer, trace)

    def _answer(
        self, tier: Tier, query: Query, trace: RoutingTrace, *, context: tuple[str, ...] = ()
    ) -> TierResult:
        try:
            return self._tiers.execute(tier, query, context=context)
        except ConfigurationError as error:
            error.trace = trace
            raise
        except ProviderError as error:
            if error.call is not None:
                trace = replace(trace, calls=(*trace.calls, error.call))
            raise RoutingError("Selected tier could not produce an answer", trace=trace) from error

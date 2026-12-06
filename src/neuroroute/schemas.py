"""Shared request, response, decision, and trace data contracts."""

from dataclasses import dataclass
from enum import StrEnum
from typing import Literal


class Tier(StrEnum):
    A = "A"
    B = "B"
    C = "C"


@dataclass(frozen=True)
class Query:
    text: str

    def __post_init__(self) -> None:
        if not self.text.strip():
            raise ValueError("Query text must not be blank")


@dataclass(frozen=True)
class ModelResult:
    """Generated text and any token counts reported by the provider."""

    text: str
    input_tokens: int | None = None
    output_tokens: int | None = None


@dataclass(frozen=True)
class CallTrace:
    """Accounting for one model call. None represents unavailable usage or cost."""

    stage: Literal["estimate", "answer", "verify"]
    model_id: str
    latency_ms: float
    tier: Tier | None = None
    input_tokens: int | None = None
    output_tokens: int | None = None
    estimated_cost_usd: float | None = None


@dataclass(frozen=True)
class TierResult:
    tier: Tier
    answer: str
    call: CallTrace
    context: tuple[str, ...] = ()


ConfidenceOutcome = Literal["accepted", "below_threshold", "malformed_output", "provider_failure"]


@dataclass(frozen=True)
class ConfidenceResult:
    score: float
    reason: str | None = None

    def __post_init__(self) -> None:
        if not 0.0 <= self.score <= 1.0:
            raise ValueError("Confidence score must be between 0 and 1")


@dataclass(frozen=True)
class ComplexityEstimate:
    difficulty: int
    needs_retrieval: bool
    multi_step: bool


@dataclass(frozen=True)
class RoutingDecision:
    initial_tier: Tier
    reason: str
    escalated_to: Tier | None = None
    escalation_reason: str | None = None

    @property
    def final_tier(self) -> Tier:
        return self.escalated_to or self.initial_tier


@dataclass(frozen=True)
class RoutingTrace:
    """The initial estimate, routing decision, and calls in execution order."""

    decision: RoutingDecision
    calls: tuple[CallTrace, ...] = ()
    confidence: ConfidenceResult | None = None
    estimate: ComplexityEstimate | None = None
    confidence_outcome: ConfidenceOutcome | None = None

    @property
    def total_call_latency_ms(self) -> float:
        """Sum provider-call latency across the recorded attempts."""
        return sum((call.latency_ms for call in self.calls), 0.0)

    @property
    def total_estimated_cost_usd(self) -> float | None:
        """Return the total when every recorded attempt has a known cost."""
        total = 0.0
        for call in self.calls:
            if call.estimated_cost_usd is None:
                return None
            total += call.estimated_cost_usd
        return total


@dataclass(frozen=True)
class RouteResponse:
    answer: str
    trace: RoutingTrace

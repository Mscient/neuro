"""Provider and tier interfaces with configured A/B/C execution."""

from time import perf_counter
from typing import Protocol

from .config import Config, ConfigurationError
from .cost_tracker import estimate_cost_usd
from .retrieval import Retriever
from .schemas import CallTrace, ModelResult, Query, Tier, TierResult


class ProviderError(RuntimeError):
    """A failed model call with any reported usage and an optional execution trace."""

    def __init__(
        self, *args: object, input_tokens: int | None = None, output_tokens: int | None = None
    ) -> None:
        super().__init__(*args)
        self.input_tokens = input_tokens
        self.output_tokens = output_tokens
        self.call: CallTrace | None = None


class ModelProvider(Protocol):
    def generate(self, *, model_id: str, prompt: str) -> ModelResult:
        """Generate text for the given model or raise ProviderError on failure."""
        ...


class TierExecutor(Protocol):
    def execute(
        self, tier: Tier, query: Query, *, context: tuple[str, ...] = ()
    ) -> TierResult:
        """Answer on one tier, with optional supplied context for tiers B and C.

        Raise ConfigurationError when a required setting is missing and
        ProviderError when model generation fails.
        """
        ...


class ConfiguredTierExecutor:
    def __init__(
        self, config: Config, provider: ModelProvider, retriever: Retriever | None = None
    ) -> None:
        self._config = config
        self._provider = provider
        self._retriever = retriever

    def execute(
        self, tier: Tier, query: Query, *, context: tuple[str, ...] = ()
    ) -> TierResult:
        settings = self._config.tiers.get(tier)
        if settings is None or not settings.model_id:
            raise ConfigurationError(f"NEUROROUTE_TIER_{tier.value}_MODEL_ID is required")

        model_id = settings.model_id
        if tier is Tier.A:
            context = ()
        elif tier is Tier.B and not context and self._retriever is not None:
            context = self._retriever.retrieve(query)

        prompt = query.text
        if context:
            excerpts = "\n\n".join(context)
            prompt = f"Retrieved context\n{excerpts}\n\nQuestion\n{query.text}"

        started_at = perf_counter()
        try:
            result = self._provider.generate(model_id=model_id, prompt=prompt)
        except ProviderError as error:
            error.call = CallTrace(
                stage="answer",
                model_id=model_id,
                latency_ms=(perf_counter() - started_at) * 1_000,
                tier=tier,
                input_tokens=error.input_tokens,
                output_tokens=error.output_tokens,
                estimated_cost_usd=estimate_cost_usd(
                    settings, input_tokens=error.input_tokens, output_tokens=error.output_tokens
                ),
            )
            raise
        latency_ms = (perf_counter() - started_at) * 1_000

        call = CallTrace(
            stage="answer",
            model_id=model_id,
            latency_ms=latency_ms,
            tier=tier,
            input_tokens=result.input_tokens,
            output_tokens=result.output_tokens,
            estimated_cost_usd=estimate_cost_usd(
                settings, input_tokens=result.input_tokens, output_tokens=result.output_tokens
            ),
        )
        return TierResult(tier=tier, answer=result.text, call=call, context=context)

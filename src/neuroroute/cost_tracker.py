"""Estimated USD cost for a model call."""

from .config import TierConfig


def estimate_cost_usd(
    settings: TierConfig, *, input_tokens: int | None, output_tokens: int | None
) -> float | None:
    """Compute cost when both token counts and both rates are available."""
    input_rate = settings.input_usd_per_million_tokens
    output_rate = settings.output_usd_per_million_tokens
    if (
        input_tokens is None
        or output_tokens is None
        or input_rate is None
        or output_rate is None
    ):
        return None
    return (
        (input_tokens / 1_000_000) * input_rate
        + (output_tokens / 1_000_000) * output_rate
    )

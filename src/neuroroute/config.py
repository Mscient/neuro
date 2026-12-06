"""Environment-backed application and tier configuration."""

import os
from collections.abc import Mapping
from dataclasses import dataclass, field
from math import isfinite
from types import MappingProxyType

from .schemas import RoutingTrace, Tier


class ConfigurationError(ValueError):
    """A required setting is missing or a supplied setting is invalid."""

    trace: RoutingTrace | None = None


@dataclass(frozen=True)
class TierConfig:
    name: str
    model_id: str | None = None
    input_usd_per_million_tokens: float | None = None
    output_usd_per_million_tokens: float | None = None


@dataclass(frozen=True)
class Config:
    tiers: Mapping[Tier, TierConfig]
    confidence_threshold: float
    provider_api_key: str | None = field(default=None, repr=False)
    provider_url: str | None = None
    estimator: TierConfig = TierConfig("estimator")


def load_config(environ: Mapping[str, str] | None = None) -> Config:
    """Load process settings, or an explicit mapping for offline use."""
    env = os.environ if environ is None else environ
    threshold_error = "NEUROROUTE_CONFIDENCE_THRESHOLD must be a number between 0 and 1"
    try:
        threshold = float(_setting(env, "NEUROROUTE_CONFIDENCE_THRESHOLD") or "0.7")
    except ValueError:
        raise ConfigurationError(threshold_error) from None
    if not 0.0 <= threshold <= 1.0:
        raise ConfigurationError(threshold_error)

    tiers = {
        Tier.A: _load_model(env, "NEUROROUTE_TIER_A", "small"),
        Tier.B: _load_model(env, "NEUROROUTE_TIER_B", "medium"),
        Tier.C: _load_model(env, "NEUROROUTE_TIER_C", "heavy"),
    }
    return Config(
        tiers=MappingProxyType(tiers),
        confidence_threshold=threshold,
        provider_api_key=_setting(env, "NEUROROUTE_PROVIDER_API_KEY"),
        provider_url=_setting(env, "NEUROROUTE_PROVIDER_URL"),
        estimator=_load_model(env, "NEUROROUTE_ESTIMATOR", "estimator"),
    )


def _load_model(env: Mapping[str, str], prefix: str, default_name: str) -> TierConfig:
    return TierConfig(
        name=_setting(env, f"{prefix}_NAME") or default_name,
        model_id=_setting(env, f"{prefix}_MODEL_ID"),
        input_usd_per_million_tokens=_rate(env, f"{prefix}_INPUT_USD_PER_MILLION_TOKENS"),
        output_usd_per_million_tokens=_rate(env, f"{prefix}_OUTPUT_USD_PER_MILLION_TOKENS"),
    )


def _rate(env: Mapping[str, str], name: str) -> float | None:
    raw = _setting(env, name)
    if raw is None:
        return None
    error_message = f"{name} must be a finite, non-negative USD rate"
    try:
        rate = float(raw)
    except ValueError:
        raise ConfigurationError(error_message) from None
    if not isfinite(rate) or rate < 0:
        raise ConfigurationError(error_message)
    return rate


def _setting(env: Mapping[str, str], name: str) -> str | None:
    return env.get(name, "").strip() or None

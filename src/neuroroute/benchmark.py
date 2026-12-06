"""Run the same evaluation cases through the router and two fixed-tier baselines."""

import argparse
import json
import re
import unicodedata
from dataclasses import asdict, dataclass, replace
from math import ceil
from pathlib import Path
from statistics import median
from time import perf_counter

from .confidence import ConfidenceVerifier
from .config import Config, ConfigurationError, load_config
from .estimator import ComplexityEstimator
from .provider import ChatCompletionsProvider
from .router import ConfiguredRouter, RoutingError
from .schemas import ModelResult, Query, RoutingDecision, RoutingTrace, Tier
from .tiers import ConfiguredTierExecutor, ModelProvider, ProviderError


MODES = {"always-A": Tier.A, "neuroroute": None, "always-C": Tier.C}
EVIDENCE_POLICY = {
    "always-A": "Question only.",
    "neuroroute": (
        "The estimator and an initial A or C receive the question only. Tier B receives "
        "up to two lexically matched corpus excerpts. Its verifier and a C answer after B "
        "inherit those excerpts."
    ),
    "always-C": "Question only.",
}

_FIXTURE_RATES = {
    "NEUROROUTE_ESTIMATOR": (1, 2),
    "NEUROROUTE_TIER_A": (1, 2),
    "NEUROROUTE_TIER_B": (2, 4),
    "NEUROROUTE_TIER_C": (4, 8),
}


@dataclass(frozen=True)
class EvaluationCase:
    id: str
    category: str
    question: str
    accepted_answers: tuple[str, ...]


@dataclass(frozen=True)
class Source:
    id: str
    keywords: tuple[str, ...]
    text: str


class CorpusRetriever:
    def __init__(self, sources: tuple[Source, ...]) -> None:
        self._sources = sources
        self.source_ids: tuple[str, ...] = ()

    def retrieve(self, query: Query) -> tuple[str, ...]:
        words = set(re.findall(r"[a-z0-9]+", query.text.casefold()))
        matches = [
            (-len(words.intersection(source.keywords)), source.id, source.text)
            for source in self._sources
        ]
        selected = sorted(match for match in matches if match[0] < 0)[:2]
        self.source_ids = tuple(source_id for _, source_id, _ in selected)
        return tuple(f"[{source_id}]\n{text}" for _, source_id, text in selected)


class FixtureProvider:
    """Scripted completions with synthetic token counts and failure cases."""

    def __init__(self, responses: dict) -> None:
        self._responses = responses

    def generate(self, *, model_id: str, prompt: str) -> ModelResult:
        responses = self._responses
        if model_id == "fixture-estimator":
            output = {
                "difficulty": responses["difficulty"],
                "needs_retrieval": responses.get("needs_retrieval", False),
                "multi_step": responses.get("multi_step", False),
            }
            return ModelResult(json.dumps(output), 100, 20)

        if prompt.startswith("Assess how well the answer addresses the query."):
            score = responses.get("score", 0.9)
            if score is None:
                raise ProviderError("Fixture verifier failure", input_tokens=120, output_tokens=8)
            return ModelResult(json.dumps({"score": score}), 120, 8)

        tier = model_id.removeprefix("fixture-")
        source = responses.get("source")
        reply = responses.get(tier, responses["answer"])
        if source is not None and f"[{source}]\n" not in prompt:
            reply = "Cannot determine"

        input_tokens = 50 + len(prompt.split())
        if reply is None:
            if responses.get("unknown_usage_on") == tier:
                raise ProviderError("Fixture transport failure")
            raise ProviderError("Fixture answer failure", input_tokens=input_tokens, output_tokens=7)
        return ModelResult(reply, input_tokens, len(reply.split()))


@dataclass(frozen=True)
class QueryRun:
    query_id: str
    mode: str
    answer: str | None
    error: dict[str, str] | None
    correct: bool | None
    wall_clock_ms: float
    retrieved_source_ids: tuple[str, ...]
    trace: RoutingTrace | None

    @property
    def cost(self) -> float | None:
        return self.trace.total_estimated_cost_usd if self.trace is not None else None

    @property
    def initial_tier(self) -> Tier | None:
        return self.trace.decision.initial_tier if self.trace is not None else None

    @property
    def returned_tier(self) -> Tier | None:
        if self.trace is None or self.answer is None:
            return None
        return self.trace.decision.final_tier

    def to_dict(self) -> dict:
        return {
            **asdict(self),
            "initial_tier": self.initial_tier,
            "returned_tier": self.returned_tier,
            "estimated_cost_usd": self.cost,
        }


def grade(case: EvaluationCase, answer: str | None) -> bool | None:
    if not case.accepted_answers:
        return None
    if answer is None:
        return False
    return normalize_answer(answer) in {normalize_answer(value) for value in case.accepted_answers}


def normalize_answer(text: str) -> str:
    normalized = unicodedata.normalize("NFKC", text).casefold()
    return " ".join(normalized.split()).rstrip(".!?").rstrip()


def run_query(
    case: EvaluationCase, mode: str, config: Config, provider: ModelProvider, sources: tuple[Source, ...]
) -> QueryRun:
    query = Query(case.question)
    retriever = CorpusRetriever(sources)
    executor = ConfiguredTierExecutor(config, provider, retriever)
    fixed_tier = MODES[mode]
    router = None
    trace = None
    if fixed_tier is None:
        router = ConfiguredRouter(
            ComplexityEstimator(provider, config.estimator),
            executor,
            verifier=ConfidenceVerifier(config, provider),
        )
    else:
        trace = RoutingTrace(RoutingDecision(fixed_tier, "Fixed tier baseline"))

    answer = None
    error = None
    started = perf_counter()
    try:
        if fixed_tier is None:
            assert router is not None
            response = router.route(query)
            answer, trace = response.answer, response.trace
        else:
            result = executor.execute(fixed_tier, query)
            answer = result.answer
            assert trace is not None
            trace = replace(trace, calls=(result.call,))
    except (ConfigurationError, RoutingError) as failure:
        trace = failure.trace or trace
        error = _error_details(failure)
    except ProviderError as failure:
        if trace is not None and failure.call is not None:
            trace = replace(trace, calls=(failure.call,))
        error = _error_details(failure)
    elapsed_ms = (perf_counter() - started) * 1_000

    return QueryRun(
        case.id, mode, answer, error, grade(case, answer), elapsed_ms, retriever.source_ids, trace
    )


def _error_details(error: Exception) -> dict[str, str]:
    details = {"type": type(error).__name__, "message": str(error)}
    if isinstance(error.__cause__, ProviderError):
        details["provider_message"] = str(error.__cause__)
    return details


def summarize(records: list[QueryRun]) -> dict:
    query_count = len(records)
    scored = sum(record.correct is not None for record in records)
    correct = sum(record.correct is True for record in records)
    unknown_costs = sum(record.cost is None for record in records)
    known_subtotal = sum(
        call.estimated_cost_usd
        for record in records
        if record.trace is not None
        for call in record.trace.calls
        if call.estimated_cost_usd is not None
    )
    latencies = sorted(record.wall_clock_ms for record in records)
    escalations = sum(
        record.trace is not None and record.trace.decision.escalated_to is not None
        for record in records
    )
    return {
        "queries": query_count,
        "accuracy": {"correct": correct, "scored": scored, "rate": correct / scored if scored else None},
        "failures": sum(record.error is not None for record in records),
        "estimated_cost_usd": None if unknown_costs else known_subtotal,
        "known_cost_subtotal_usd": known_subtotal,
        "queries_with_unknown_cost": unknown_costs,
        "wall_clock_ms": {
            "median": median(latencies) if latencies else None,
            "p95": latencies[ceil(0.95 * query_count) - 1] if latencies else None,
        },
        "initial_tier_counts": {
            tier: sum(record.initial_tier == tier for record in records) for tier in Tier
        },
        "returned_tier_counts": {
            tier: sum(record.returned_tier == tier for record in records) for tier in Tier
        },
        "escalation": {
            "count": escalations,
            "queries": query_count,
            "rate": escalations / query_count if query_count else None,
        },
    }


def _fixture_config() -> Config:
    settings = {
        "NEUROROUTE_ESTIMATOR_MODEL_ID": "fixture-estimator",
        **{f"NEUROROUTE_TIER_{tier}_MODEL_ID": f"fixture-{tier}" for tier in Tier},
    }
    for prefix, (input_rate, output_rate) in _FIXTURE_RATES.items():
        settings[f"{prefix}_INPUT_USD_PER_MILLION_TOKENS"] = str(input_rate)
        settings[f"{prefix}_OUTPUT_USD_PER_MILLION_TOKENS"] = str(output_rate)
    return load_config(settings)


def _read_json(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--queries", type=Path, default=Path("data/test_queries.json"))
    parser.add_argument("--corpus", type=Path, default=Path("data/retrieval_corpus.json"))
    parser.add_argument("--fixture-responses", type=Path, default=Path("benchmarks/fixture_responses.json"))
    parser.add_argument("--live", action="store_true", help="Call the endpoint configured in the environment")
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()

    try:
        cases = tuple(
            EvaluationCase(item["id"], item["category"], item["question"], tuple(item.get("accepted_answers", ())))
            for item in _read_json(args.queries)
        )
        sources = tuple(
            Source(item["id"], tuple(item["keywords"]), item["text"]) for item in _read_json(args.corpus)
        )
        case_ids = {case.id for case in cases}
        if not cases or len(case_ids) != len(cases):
            raise ValueError("Evaluation queries must have unique IDs and include at least one case")
        if len({source.id for source in sources}) != len(sources):
            raise ValueError("Corpus excerpts must have unique IDs")
        for case in cases:
            Query(case.question)

        fixture_responses = None
        live_provider = None
        if args.live:
            config = load_config()
            missing = [
                f"NEUROROUTE_TIER_{tier}_MODEL_ID"
                for tier in Tier
                if not config.tiers[tier].model_id
            ]
            if not config.estimator.model_id:
                missing.append("NEUROROUTE_ESTIMATOR_MODEL_ID")
            if missing:
                raise ConfigurationError("Missing model IDs: " + ", ".join(missing))
            live_provider = ChatCompletionsProvider(config)
        else:
            config = _fixture_config()
            fixture_responses = _read_json(args.fixture_responses)
            if fixture_responses.keys() != case_ids:
                raise ValueError("Fixture response IDs must match the evaluation query IDs")
    except (KeyError, OSError, TypeError, ValueError) as error:
        parser.error(str(error))

    records = []
    for case in cases:
        provider = live_provider
        if fixture_responses is not None:
            provider = FixtureProvider(fixture_responses[case.id])
        assert provider is not None
        records.extend(run_query(case, mode, config, provider, sources) for mode in MODES)

    run_kind = "provider" if args.live else "fixture"
    output = args.output or Path(f"benchmarks/{run_kind}-run.json")
    output.parent.mkdir(parents=True, exist_ok=True)
    report = {
        "schema_version": 1,
        "run_kind": run_kind,
        "modes": list(MODES),
        "evidence_policy": EVIDENCE_POLICY,
        "config": {
            "confidence_threshold": config.confidence_threshold,
            "estimator": asdict(config.estimator),
            "tiers": {tier: asdict(settings) for tier, settings in config.tiers.items()},
        },
        "queries": [asdict(case) for case in cases],
        "sources": [{"id": source.id, "text": source.text} for source in sources],
        "summary": {
            mode: summarize([record for record in records if record.mode == mode]) for mode in MODES
        },
        "results": [record.to_dict() for record in records],
    }
    output.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"Saved {len(records)} {run_kind} query results to {output}")


if __name__ == "__main__":
    main()

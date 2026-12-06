import json
import unittest
from unittest.mock import Mock, patch

from neuroroute.confidence import ConfidenceVerifier
from neuroroute.config import Config, ConfigurationError, load_config
from neuroroute.estimator import ComplexityEstimator
from neuroroute.retrieval import Retriever
from neuroroute.router import ConfiguredRouter, RoutingError
from neuroroute.schemas import ModelResult, Query, Tier
from neuroroute.tiers import ConfiguredTierExecutor, ModelProvider, ProviderError


QUERY = Query("How should I handle the handbook's reporting deadline?")
EXCERPTS = ('Report by Friday.\nUse the "Weekly" form.', "Submit to the duty officer.")
CASES = (
    ("Exact threshold", 2, '{"score": 0.75}', Tier.A, Tier.A, "accepted", None),
    ("A to B", 2, '{"score": 0.40}', Tier.A, Tier.B, "below_threshold", "Confidence below threshold"),
    ("B to C", 6, '{"score": 0.45}', Tier.B, Tier.C, "below_threshold", "Confidence below threshold"),
    ("Low confidence at C", 9, '{"score": 0.15}', Tier.C, Tier.C, "below_threshold", None),
    ("Malformed verifier response", 2, '{"score": true}', Tier.A, Tier.B, "malformed_output", "Malformed verifier output"),
)


class ConfidenceRoutingTests(unittest.TestCase):
    def setUp(self) -> None:
        self.settings = {
            "NEUROROUTE_CONFIDENCE_THRESHOLD": "0.75",
            "NEUROROUTE_ESTIMATOR_MODEL_ID": "mock-estimator",
            "NEUROROUTE_ESTIMATOR_INPUT_USD_PER_MILLION_TOKENS": "1",
            "NEUROROUTE_ESTIMATOR_OUTPUT_USD_PER_MILLION_TOKENS": "2",
            **{f"NEUROROUTE_TIER_{tier}_MODEL_ID": f"mock-tier-{tier}" for tier in Tier},
            "NEUROROUTE_TIER_A_INPUT_USD_PER_MILLION_TOKENS": "1",
            "NEUROROUTE_TIER_A_OUTPUT_USD_PER_MILLION_TOKENS": "2",
            "NEUROROUTE_TIER_B_INPUT_USD_PER_MILLION_TOKENS": "2",
            "NEUROROUTE_TIER_B_OUTPUT_USD_PER_MILLION_TOKENS": "4",
            "NEUROROUTE_TIER_C_INPUT_USD_PER_MILLION_TOKENS": "4",
            "NEUROROUTE_TIER_C_OUTPUT_USD_PER_MILLION_TOKENS": "8",
        }
        self.provider = Mock(spec=ModelProvider)
        self.retriever = Mock(spec=Retriever)
        self.router = self._make_router(load_config(self.settings))

    def _make_router(self, config: Config) -> ConfiguredRouter:
        return ConfiguredRouter(
            ComplexityEstimator(self.provider, config.estimator),
            ConfiguredTierExecutor(config, self.provider, self.retriever),
            verifier=ConfidenceVerifier(config, self.provider),
        )

    def _prepare_calls(
        self,
        difficulty: int,
        verification: ModelResult | ProviderError,
        escalated: ModelResult | ProviderError | None = None,
    ) -> None:
        self.provider.generate.reset_mock()
        self.retriever.retrieve.reset_mock()
        self.retriever.retrieve.side_effect = [EXCERPTS]
        estimate = json.dumps({
            "difficulty": difficulty, "needs_retrieval": False, "multi_step": False,
        })
        results = [
            ModelResult(estimate, 100, 20),
            ModelResult("initial answer", 200, 50),
            verification,
        ]
        if escalated is not None:
            results.append(escalated)
        self.provider.generate.side_effect = results

    def test_offline_review_cases(self) -> None:
        for label, difficulty, output, initial, final, outcome, reason in CASES:
            with self.subTest(case=label):
                escalates = initial != final
                higher_answer = f"answer on {final}"
                self._prepare_calls(
                    difficulty,
                    ModelResult(output, 300, 10),
                    ModelResult(higher_answer, 250, 60) if escalates else None,
                )
                with (
                    patch("neuroroute.estimator.perf_counter", side_effect=[1.0, 1.03125]),
                    patch("neuroroute.tiers.perf_counter", side_effect=[2.0, 2.125, 4.0, 4.1875]),
                    patch("neuroroute.confidence.perf_counter", side_effect=[3.0, 3.0625]),
                ):
                    response = self.router.route(QUERY)

                trace = response.trace
                self.assertEqual(trace.decision.initial_tier, initial)
                self.assertEqual(trace.decision.final_tier, final)
                self.assertEqual(trace.decision.escalated_to, final if escalates else None)
                self.assertEqual(trace.decision.escalation_reason, reason)
                self.assertEqual(trace.confidence_outcome, outcome)
                if outcome == "malformed_output":
                    self.assertIsNone(trace.confidence)
                else:
                    assert trace.confidence is not None
                    self.assertEqual(trace.confidence.score, json.loads(output)["score"])

                self.assertEqual(response.answer, higher_answer if escalates else "initial answer")
                stages = ["estimate", "answer", "verify"]
                models = ["mock-estimator", f"mock-tier-{initial}", f"mock-tier-{initial}"]
                if escalates:
                    stages.append("answer")
                    models.append(f"mock-tier-{final}")
                self.assertEqual([call.stage for call in trace.calls], stages)
                self.assertEqual([call.model_id for call in trace.calls], models)
                self.assertEqual(
                    [call.kwargs["model_id"] for call in self.provider.generate.call_args_list],
                    models,
                )

                if initial is Tier.B or final is Tier.B:
                    self.retriever.retrieve.assert_called_once_with(QUERY)
                else:
                    self.retriever.retrieve.assert_not_called()
                answer_call = self.provider.generate.call_args_list[1]
                verifier_call = self.provider.generate.call_args_list[2]
                self.assertEqual(
                    json.loads(verifier_call.kwargs["prompt"].split("\n\n", 1)[1]),
                    {
                        "query": QUERY.text,
                        "answer": "initial answer",
                        "excerpts": list(EXCERPTS) if initial is Tier.B else [],
                    },
                )
                if initial is Tier.B:
                    excerpts = "\n\n".join(EXCERPTS)
                    grounded_prompt = f"Retrieved context\n{excerpts}\n\nQuestion\n{QUERY.text}"
                    self.assertEqual(answer_call.kwargs["prompt"], grounded_prompt)
                    if final is Tier.C:
                        escalated_call = self.provider.generate.call_args_list[-1]
                        self.assertEqual(escalated_call.kwargs["prompt"], grounded_prompt)
                if label == "A to B":
                    self.assertEqual(trace.total_call_latency_ms, 406.25)
                    self.assertAlmostEqual(trace.total_estimated_cost_usd, 0.00150, places=12)

    def test_billed_verifier_failure_escalates_with_accounting(self) -> None:
        failure = ProviderError("Unusable completion", input_tokens=300, output_tokens=10)
        self._prepare_calls(2, failure, ModelResult("higher answer", 250, 60))
        response = self.router.route(QUERY)

        self.assertEqual(response.answer, "higher answer")
        trace = response.trace
        self.assertIsNone(trace.confidence)
        self.assertEqual(trace.confidence_outcome, "provider_failure")
        self.assertEqual(trace.decision.escalated_to, Tier.B)
        self.assertEqual(trace.decision.escalation_reason, "Verifier provider call failed")
        self.assertEqual([call.stage for call in trace.calls], ["estimate", "answer", "verify", "answer"])
        attempt = trace.calls[2]
        self.assertEqual((attempt.input_tokens, attempt.output_tokens), (300, 10))
        self.assertGreaterEqual(attempt.latency_ms, 0)
        self.assertAlmostEqual(attempt.estimated_cost_usd, 0.00032, places=12)
        self.assertAlmostEqual(trace.total_estimated_cost_usd, 0.00150, places=12)

    def test_verifier_failure_at_c_with_unknown_usage(self) -> None:
        self._prepare_calls(9, ProviderError("Transport failed"))
        response = self.router.route(QUERY)

        self.assertEqual(response.answer, "initial answer")
        trace = response.trace
        self.assertEqual(trace.decision.final_tier, Tier.C)
        self.assertEqual(trace.confidence_outcome, "provider_failure")
        self.assertIsNone(trace.decision.escalated_to)
        self.assertEqual([call.stage for call in trace.calls], ["estimate", "answer", "verify"])
        self.assertIsNone(trace.calls[2].estimated_cost_usd)
        self.assertIsNone(trace.total_estimated_cost_usd)

    def test_escalated_provider_failure_preserves_every_attempt(self) -> None:
        failure = ProviderError("Unusable completion", input_tokens=250, output_tokens=60)
        self._prepare_calls(2, ModelResult('{"score": 0.4}', 300, 10), failure)
        with self.assertRaises(RoutingError) as raised:
            self.router.route(QUERY)

        self.assertIs(raised.exception.__cause__, failure)
        trace = raised.exception.trace
        assert trace is not None
        self.assertEqual(trace.decision.escalated_to, Tier.B)
        self.assertEqual(trace.confidence_outcome, "below_threshold")
        self.assertEqual([call.stage for call in trace.calls], ["estimate", "answer", "verify", "answer"])
        self.assertIs(trace.calls[-1], failure.call)
        self.assertEqual((trace.calls[-1].input_tokens, trace.calls[-1].output_tokens), (250, 60))
        self.assertAlmostEqual(trace.calls[-1].estimated_cost_usd, 0.00074, places=12)
        self.assertAlmostEqual(trace.total_estimated_cost_usd, 0.00150, places=12)

    def test_escalated_configuration_failure_preserves_completed_calls(self) -> None:
        config = load_config(self.settings | {"NEUROROUTE_TIER_B_MODEL_ID": ""})
        router = self._make_router(config)
        self._prepare_calls(2, ModelResult('{"score": 0.4}', 300, 10))
        with self.assertRaises(ConfigurationError) as raised:
            router.route(QUERY)

        trace = raised.exception.trace
        assert trace is not None
        self.assertEqual(trace.decision.escalated_to, Tier.B)
        self.assertEqual([call.stage for call in trace.calls], ["estimate", "answer", "verify"])
        self.assertEqual(self.provider.generate.call_count, 3)
        self.assertAlmostEqual(trace.total_estimated_cost_usd, 0.00076, places=12)

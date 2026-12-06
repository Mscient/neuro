import unittest
from unittest.mock import Mock, patch

from neuroroute.config import ConfigurationError, load_config
from neuroroute.estimator import ComplexityEstimator
from neuroroute.router import ConfiguredRouter, RoutingError, RoutingPolicy
from neuroroute.schemas import ComplexityEstimate, ModelResult, Query, Tier
from neuroroute.tiers import ConfiguredTierExecutor, ModelProvider, ProviderError


EXAMPLES = (
    (
        "What is 2 + 2?",
        '{"difficulty": 2, "needs_retrieval": false, "multi_step": false}',
        Tier.A,
        "Difficulty 2 is below medium threshold 5",
        0.00044,
    ),
    (
        "Compare two policy revisions in the project handbook.",
        '{"difficulty": 9, "needs_retrieval": true, "multi_step": true}',
        Tier.B,
        "Retrieval required",
        0.00074,
    ),
    (
        "Apply a discount, then calculate tax.",
        '{"difficulty": 3, "needs_retrieval": false, "multi_step": true}',
        Tier.C,
        "Multi-step reasoning required",
        None,
    ),
    (
        "What is the capital of France?",
        '{"difficulty":',
        Tier.B,
        "Fallback after malformed estimator output",
        0.00074,
    ),
)


class InitialRoutingTests(unittest.TestCase):
    def setUp(self) -> None:
        config = load_config({
            "NEUROROUTE_ESTIMATOR_MODEL_ID": "mock-estimator",
            "NEUROROUTE_ESTIMATOR_INPUT_USD_PER_MILLION_TOKENS": "1",
            "NEUROROUTE_ESTIMATOR_OUTPUT_USD_PER_MILLION_TOKENS": "2",
            **{f"NEUROROUTE_TIER_{tier}_MODEL_ID": f"mock-tier-{tier}" for tier in Tier},
            "NEUROROUTE_TIER_A_INPUT_USD_PER_MILLION_TOKENS": "1",
            "NEUROROUTE_TIER_A_OUTPUT_USD_PER_MILLION_TOKENS": "2",
            "NEUROROUTE_TIER_B_INPUT_USD_PER_MILLION_TOKENS": "2",
            "NEUROROUTE_TIER_B_OUTPUT_USD_PER_MILLION_TOKENS": "4",
        })
        self.provider = Mock(spec=ModelProvider)
        self.estimator = ComplexityEstimator(self.provider, config.estimator)
        self.tiers = ConfiguredTierExecutor(config, self.provider)
        self.router = ConfiguredRouter(self.estimator, self.tiers)

    def test_offline_examples(self) -> None:
        for question, output, tier, reason, total in EXAMPLES:
            with self.subTest(question=question):
                self.provider.generate.reset_mock()
                self.provider.generate.side_effect = [
                    ModelResult(output, 100, 20),
                    ModelResult("mock answer", 200, 50),
                ]
                with (
                    patch("neuroroute.estimator.perf_counter", side_effect=[1.0, 1.03125]),
                    patch("neuroroute.tiers.perf_counter", side_effect=[2.0, 2.125]),
                ):
                    response = self.router.route(Query(question))

                trace = response.trace
                estimator_call, answer_call = trace.calls
                self.assertEqual(response.answer, "mock answer")
                self.assertEqual(trace.decision.initial_tier, tier)
                self.assertEqual(trace.decision.reason, reason)
                self.assertEqual(
                    [call.kwargs["model_id"] for call in self.provider.generate.call_args_list],
                    ["mock-estimator", f"mock-tier-{tier}"],
                )
                self.assertEqual((estimator_call.stage, answer_call.stage), ("estimate", "answer"))
                self.assertEqual(estimator_call.latency_ms, 31.25)
                self.assertEqual(estimator_call.input_tokens, 100)
                self.assertEqual(estimator_call.output_tokens, 20)
                self.assertAlmostEqual(estimator_call.estimated_cost_usd, 0.00014, places=12)
                self.assertEqual(answer_call.tier, tier)
                self.assertEqual(trace.total_call_latency_ms, 156.25)
                if total is None:
                    self.assertIsNone(trace.total_estimated_cost_usd)
                else:
                    self.assertAlmostEqual(trace.total_estimated_cost_usd, total, places=12)

    def test_policy_can_remap_thresholds_flags_and_fallback(self) -> None:
        policy = RoutingPolicy(
            medium_min_difficulty=4,
            heavy_min_difficulty=9,
            medium_tier=Tier.C,
            retrieval_tier=Tier.A,
            multi_step_tier=Tier.B,
            fallback_tier=Tier.C,
        )
        self.assertEqual(policy.select(ComplexityEstimate(3, False, False)).initial_tier, Tier.A)
        self.assertEqual(policy.select(ComplexityEstimate(4, False, False)).initial_tier, Tier.C)
        self.assertEqual(policy.select(ComplexityEstimate(9, False, False)).initial_tier, Tier.C)
        self.assertEqual(policy.select(ComplexityEstimate(9, False, True)).initial_tier, Tier.B)
        self.assertEqual(policy.select(ComplexityEstimate(9, True, True)).initial_tier, Tier.A)
        with self.assertRaises(ConfigurationError):
            RoutingPolicy(medium_min_difficulty=8, heavy_min_difficulty=8)

        self.provider.generate.side_effect = [
            ProviderError("Unusable completion", input_tokens=100, output_tokens=20),
            ModelResult("mock answer", 200, 50),
        ]
        trace = ConfiguredRouter(self.estimator, self.tiers, policy).route(Query("test")).trace
        self.assertEqual(trace.decision.initial_tier, Tier.C)
        self.assertEqual(trace.decision.reason, "Fallback after estimator call failure")
        self.assertIsNone(trace.estimate)
        self.assertAlmostEqual(trace.calls[0].estimated_cost_usd, 0.00014, places=12)
        self.assertIsNone(trace.total_estimated_cost_usd)

    def test_unconfigured_fallback_preserves_estimator_trace(self) -> None:
        tiers = ConfiguredTierExecutor(load_config({}), self.provider)
        router = ConfiguredRouter(self.estimator, tiers)
        self.provider.generate.side_effect = [ModelResult('{"difficulty":', 100, 20)]

        with patch("neuroroute.estimator.perf_counter", side_effect=[1.0, 1.03125]):
            with self.assertRaisesRegex(
                ConfigurationError, "NEUROROUTE_TIER_B_MODEL_ID is required"
            ) as raised:
                router.route(Query("test"))

        trace = raised.exception.trace
        assert trace is not None
        self.assertEqual(trace.decision.initial_tier, Tier.B)
        self.assertEqual(trace.decision.reason, "Fallback after malformed estimator output")
        self.assertIsNone(trace.estimate)
        (estimator_call,) = trace.calls
        self.assertEqual(estimator_call.stage, "estimate")
        self.assertEqual((estimator_call.input_tokens, estimator_call.output_tokens), (100, 20))
        self.assertEqual(trace.total_call_latency_ms, 31.25)
        self.assertAlmostEqual(trace.total_estimated_cost_usd, 0.00014, places=12)
        self.provider.generate.assert_called_once()
        self.assertEqual(self.provider.generate.call_args.kwargs["model_id"], "mock-estimator")

    def test_failed_answer_keeps_both_call_records(self) -> None:
        failure = ProviderError("Unusable completion", input_tokens=200, output_tokens=50)
        self.provider.generate.side_effect = [ModelResult(EXAMPLES[0][1], 100, 20), failure]
        with self.assertRaises(RoutingError) as raised:
            self.router.route(Query("test"))

        self.assertIs(raised.exception.__cause__, failure)
        trace = raised.exception.trace
        assert trace is not None
        self.assertEqual([call.stage for call in trace.calls], ["estimate", "answer"])
        self.assertIs(trace.calls[1], failure.call)
        self.assertAlmostEqual(trace.total_estimated_cost_usd, 0.00044, places=12)

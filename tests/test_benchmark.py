import unittest
from unittest.mock import Mock, patch

from neuroroute.benchmark import CorpusRetriever, EvaluationCase, Source, _fixture_config, run_query, summarize
from neuroroute.schemas import ModelResult, Tier
from neuroroute.tiers import ModelProvider, ProviderError


class BenchmarkTests(unittest.TestCase):
    def setUp(self) -> None:
        self.config = _fixture_config()
        self.case = EvaluationCase("Q1", "retrieval", "When is the report due?", ("Friday", "rubric only"))
        self.provider = Mock(spec=ModelProvider)

    def test_routing_includes_retrieval_time_and_keeps_rubric_out_of_prompts(self) -> None:
        sources = (Source("deadline", ("report",), "The deadline is Friday."),)
        self.provider.generate.side_effect = [
            ModelResult('{"difficulty":4,"needs_retrieval":true,"multi_step":false}', 100, 20),
            ModelResult("Friday", 100, 10),
            ModelResult('{"score":0.4}', 100, 10),
            ModelResult("Friday", 100, 10),
        ]
        events = []

        class TrackedRetriever(CorpusRetriever):
            def retrieve(self, query):
                events.append("retrieval")
                return super().retrieve(query)

        times = iter((1.0, 1.125))

        def clock():
            events.append("clock")
            return next(times)

        with (
            patch("neuroroute.benchmark.CorpusRetriever", TrackedRetriever),
            patch("neuroroute.benchmark.perf_counter", side_effect=clock),
        ):
            result = run_query(self.case, "neuroroute", self.config, self.provider, sources)

        self.assertEqual(events, ["clock", "retrieval", "clock"])
        self.assertEqual(result.wall_clock_ms, 125.0)
        self.assertTrue(result.correct)
        self.assertEqual(result.returned_tier, Tier.C)
        self.assertEqual(result.retrieved_source_ids, ("deadline",))
        prompts = [call.kwargs["prompt"] for call in self.provider.generate.call_args_list]
        self.assertTrue(all(self.case.question in prompt for prompt in prompts))
        self.assertTrue(all("rubric only" not in prompt for prompt in prompts))
        self.assertEqual(prompts[1], prompts[3])

    def test_fixed_baselines_get_the_same_question_without_corpus_excerpts(self) -> None:
        sources = (Source("deadline", ("report",), "The deadline is Friday."),)
        self.provider.generate.return_value = ModelResult("Friday", 10, 10)
        for mode, tier in (("always-A", Tier.A), ("always-C", Tier.C)):
            with self.subTest(mode=mode):
                self.provider.generate.reset_mock()
                result = run_query(self.case, mode, self.config, self.provider, sources)
                self.provider.generate.assert_called_once_with(
                    model_id=f"fixture-{tier}", prompt=self.case.question
                )
                self.assertEqual(result.retrieved_source_ids, ())
                self.assertEqual(result.returned_tier, tier)

    def test_scored_failures_and_partially_known_query_cost(self) -> None:
        estimate = ModelResult('{"difficulty":2,"needs_retrieval":false,"multi_step":false}', 100, 20)
        self.provider.generate.side_effect = [
            estimate, ProviderError("Billed failure", input_tokens=100, output_tokens=20),
            estimate, ProviderError("Unknown usage"),
        ]
        results = [
            run_query(self.case, "neuroroute", self.config, self.provider, ()),
            run_query(self.case, "neuroroute", self.config, self.provider, ()),
        ]
        self.assertEqual([result.correct for result in results], [False, False])
        self.assertEqual([result.returned_tier for result in results], [None, None])
        self.assertEqual(results[0].trace.calls[-1].input_tokens, 100)
        self.assertAlmostEqual(results[0].cost, 0.00028, places=12)
        self.assertIsNone(results[1].cost)
        summary = summarize(results)
        self.assertEqual(summary["failures"], 2)
        self.assertEqual(summary["accuracy"], {"correct": 0, "scored": 2, "rate": 0.0})
        self.assertIsNone(summary["estimated_cost_usd"])
        self.assertAlmostEqual(summary["known_cost_subtotal_usd"], 0.00042, places=12)

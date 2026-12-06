import io
import json
import unittest
from unittest.mock import patch

from neuroroute.config import load_config
from neuroroute.provider import ChatCompletionsProvider
from neuroroute.schemas import Query, Tier
from neuroroute.tiers import ConfiguredTierExecutor, ProviderError


class TierAccountingTests(unittest.TestCase):
    def test_unusable_answer_preserves_reported_usage_and_cost(self) -> None:
        config = load_config({
            "NEUROROUTE_PROVIDER_URL": "https://provider.example.invalid/v1/chat/completions",
            "NEUROROUTE_TIER_A_MODEL_ID": "test-model",
            "NEUROROUTE_TIER_A_INPUT_USD_PER_MILLION_TOKENS": "1",
            "NEUROROUTE_TIER_A_OUTPUT_USD_PER_MILLION_TOKENS": "2",
        })
        executor = ConfiguredTierExecutor(config, ChatCompletionsProvider(config))
        body = {
            "choices": [{"message": {"content": ""}, "finish_reason": "length"}],
            "usage": {"prompt_tokens": 100, "completion_tokens": 20},
        }

        with patch("neuroroute.provider.urlopen", return_value=io.BytesIO(json.dumps(body).encode())):
            with self.assertRaises(ProviderError) as raised:
                executor.execute(Tier.A, Query("Test question"))

        call = raised.exception.call
        assert call is not None
        self.assertEqual(call.input_tokens, 100)
        self.assertEqual(call.output_tokens, 20)
        self.assertAlmostEqual(call.estimated_cost_usd, 0.00014, places=12)

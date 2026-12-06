"""HTTP adapter for a configurable Chat Completions-compatible endpoint."""

import json
from http.client import HTTPException
from urllib.error import HTTPError
from urllib.parse import urlsplit
from urllib.request import Request, urlopen

from .config import Config, ConfigurationError
from .schemas import ModelResult
from .tiers import ProviderError


class ChatCompletionsProvider:
    def __init__(self, config: Config) -> None:
        url = config.provider_url
        if url is None:
            raise ConfigurationError("NEUROROUTE_PROVIDER_URL is required")

        invalid_url = "NEUROROUTE_PROVIDER_URL must be an HTTP(S) endpoint without credentials"
        try:
            endpoint = urlsplit(url)
            host = endpoint.hostname
        except ValueError:
            raise ConfigurationError(invalid_url) from None
        if (
            endpoint.scheme not in ("http", "https")
            or not host
            or endpoint.username is not None
            or endpoint.fragment
        ):
            raise ConfigurationError(invalid_url)
        if config.provider_api_key and endpoint.scheme != "https":
            raise ConfigurationError("An authenticated provider endpoint requires HTTPS")

        self._url = url
        self._api_key = config.provider_api_key

    def generate(self, *, model_id: str, prompt: str) -> ModelResult:
        payload = {"model": model_id, "messages": [{"role": "user", "content": prompt}]}
        request = Request(
            self._url,
            data=json.dumps(payload).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        if self._api_key:
            request.add_unredirected_header("Authorization", f"Bearer {self._api_key}")

        try:
            with urlopen(request, timeout=30) as response:
                body = response.read()
        except HTTPError as error:
            error.close()
            raise ProviderError(f"Provider returned HTTP {error.code}") from None
        except (HTTPException, OSError, ValueError):
            raise ProviderError("Provider request failed") from None

        try:
            data = json.loads(body)
        except ValueError:
            data = None
        if not isinstance(data, dict):
            raise ProviderError("Provider response did not contain an answer")

        usage = data.get("usage")
        if not isinstance(usage, dict):
            usage = {}
        input_tokens = _token_count(usage.get("prompt_tokens"))
        output_tokens = _token_count(usage.get("completion_tokens"))

        try:
            answer = data["choices"][0]["message"]["content"]
        except (TypeError, KeyError, IndexError):
            answer = None
        if not isinstance(answer, str) or not answer.strip():
            raise ProviderError(
                "Provider response did not contain an answer",
                input_tokens=input_tokens,
                output_tokens=output_tokens,
            )
        return ModelResult(answer, input_tokens=input_tokens, output_tokens=output_tokens)


def _token_count(value: object) -> int | None:
    if type(value) is int and value >= 0:
        return value
    return None

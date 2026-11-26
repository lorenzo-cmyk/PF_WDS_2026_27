"""Models for the evaluation, by OpenRouter id, with Phone Finder's settings (its key, provider policy, usage
accounting and prompt caching) plus what long runs need:

- an HTTP client that waits and tries again on 429, 502 and 503 (honouring Retry-After), so a rate limit slows a
  run down instead of ending a dialogue. Free models allow about 20 requests a minute.
- for free models (ids ending in ':free'), prompts may be used by the provider: OpenRouter routes free models only
  to such providers. The evaluation's prompts are synthetic personas and the catalogue, nothing personal.
"""

from __future__ import annotations

import httpx2 as httpx  # what pydantic-ai 2.x wants for OpenAI-compatible providers (httpx is deprecated)
from pydantic_ai.retries import AsyncHTTPX2TenacityTransport, RetryConfig, wait_retry_after
from tenacity import retry_if_exception_type, stop_after_attempt, wait_exponential

RETRY_STATUSES = (429, 502, 503)
ATTEMPTS = 8
MAX_WAIT_S = 90.0
TIMEOUT_S = 300.0


def is_free(name: str) -> bool:
    return name.endswith(":free")


def check_response(response: httpx.Response) -> None:
    if response.status_code in RETRY_STATUSES:
        response.raise_for_status()


def retrying_client() -> httpx.AsyncClient:
    config = RetryConfig(
        retry=retry_if_exception_type((httpx.HTTPStatusError, httpx.TransportError)),
        wait=wait_retry_after(fallback_strategy=wait_exponential(multiplier=2, max=MAX_WAIT_S), max_wait=MAX_WAIT_S),
        stop=stop_after_attempt(ATTEMPTS),
        reraise=True,
    )
    return httpx.AsyncClient(
        transport=AsyncHTTPX2TenacityTransport(config, validate_response=check_response), timeout=TIMEOUT_S
    )


def make_model(name: str):
    from phonefinder import agent, config
    from pydantic_ai.models.openrouter import OpenRouterModel
    from pydantic_ai.providers.openrouter import OpenRouterProvider

    settings = None
    if is_free(name):
        settings = {"openrouter_provider": {"data_collection": "allow", **({"zdr": True} if config.ZDR else {})}}
    base = agent.make_model(name, settings=settings)  # Phone Finder's settings, and its check that a key is set
    provider = OpenRouterProvider(
        api_key=config.openrouter_api_key(),
        base_url=config.OPENROUTER_BASE_URL,
        app_title="Phone Finder",
        http_client=retrying_client(),
    )
    return OpenRouterModel(name, provider=provider, settings=base.settings)

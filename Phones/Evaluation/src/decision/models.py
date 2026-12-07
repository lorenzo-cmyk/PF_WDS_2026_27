"""Models for the evaluation, named `provider@model` (OpenRouter's ids when there is no `provider@`: `deepseek/x`,
`ollama@qwen3:8b`, `alibaba@qwen-plus`, `opencode@deepseek-v4.1-flash`), so that each arm, the simulated user and the
readers of replies can be served by a different provider. A model on OpenRouter has Phone Finder's settings (its key,
provider policy, usage accounting and prompt caching) plus what long runs need:

- an HTTP client that waits and tries again on 429, 502 and 503 (honouring Retry-After), so a rate limit slows a
  run down instead of ending a dialogue. Free models allow about 20 requests a minute.
- a provider to leave out for a model that one of its providers cannot serve (`IGNORE_PROVIDERS`): OpenRouter falls
  back to another provider when the first is rate-limited, and a fallback that refuses what Pydantic AI sends (a forced
  `tool_choice`) ends the call with a 400 that no retry cures.
- OpenCode Go (`opencode@<id>`, the ids of its public list `https://opencode.ai/inference/go/v1/models`): served by
  Phone Finder's own provider (`phonefinder.opencode`: its own User-Agent and `x-opencode-session`, the API its list
  recommends, GPT-6 Luna's empty final message after tools taken for the end of the turn). It is a subscription with
  an allowance, not a bill, so no cost is reported and `--cost-from` counts it as free. Its key is OPENCODE_API_KEY. A
  model is built per dialogue here, so each has its own session.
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


# OpenRouter providers to leave out, by model. Muse Ember: Meta's own endpoint answers 400 to any `tool_choice` but
# "auto", which the readers of replies (structured output) send; Google serves it.
IGNORE_PROVIDERS = {"meta/muse-ember": ["Meta"]}


def is_free(name: str) -> bool:
    return name.endswith(":free")


def check_response(response: httpx.Response) -> None:
    if response.status_code in RETRY_STATUSES:
        response.raise_for_status()


def retrying_client(headers: dict[str, str] | None = None) -> httpx.AsyncClient:
    config = RetryConfig(
        retry=retry_if_exception_type((httpx.HTTPStatusError, httpx.TransportError)),
        wait=wait_retry_after(fallback_strategy=wait_exponential(multiplier=2, max=MAX_WAIT_S), max_wait=MAX_WAIT_S),
        stop=stop_after_attempt(ATTEMPTS),
        reraise=True,
    )
    return httpx.AsyncClient(
        transport=AsyncHTTPX2TenacityTransport(config, validate_response=check_response),
        timeout=TIMEOUT_S,
        headers=headers,
    )


DEFAULT_PROVIDER = "openrouter"  # the provider of a name with no `provider@`: fixed, not the app's environment, so
# that an evaluation says the same thing wherever it runs


def providers() -> tuple[str, ...]:
    from phonefinder import config

    return tuple(config.PROVIDERS)


def split_spec(spec: str) -> tuple[str, str]:
    """'ollama@qwen3:8b' -> ('ollama', 'qwen3:8b'); 'deepseek/x' -> ('openrouter', 'deepseek/x'). A provider the
    evaluation does not have is an error."""
    provider, at, name = spec.partition("@")
    if not at:
        provider, name = DEFAULT_PROVIDER, spec
    if provider not in providers() or not name:
        raise ValueError(f"model {spec!r}: write it provider@model, a provider among {', '.join(providers())}")
    return provider, name


def label(spec: str) -> str:
    """The model as records and arm names write it: the bare name on OpenRouter, else `provider@name`."""
    provider, name = split_spec(spec)
    return name if provider == DEFAULT_PROVIDER else f"{provider}@{name}"


def tool_choice_forced(model) -> bool:
    """Whether a structured output may be asked for by forcing a tool call. OpenCode Go's models take only
    `tool_choice: auto` (some of them reject anything else with a 400), so they return it as a JSON schema instead.
    Told by the endpoint the model talks to (Phone Finder's `OPENCODE_BASE_URL`), so another one is OpenCode too."""
    from phonefinder import config

    client = getattr(model, "client", None)
    return not (client is not None and str(client.base_url).startswith(config.OPENCODE_BASE_URL))


def make_model(spec: str):
    from phonefinder import agent, config

    provider, name = split_spec(spec)
    if provider != DEFAULT_PROVIDER:  # Ollama, Alibaba, OpenCode: Phone Finder's own settings and check for it
        return agent.make_model(name, provider=provider)
    from pydantic_ai.models.openrouter import OpenRouterModel
    from pydantic_ai.providers.openrouter import OpenRouterProvider

    settings = None
    if is_free(name) or name in IGNORE_PROVIDERS:
        routing = {"data_collection": "allow" if is_free(name) else config.DATA_COLLECTION}
        routing |= {"zdr": True} if config.ZDR else {}
        routing |= {"ignore": IGNORE_PROVIDERS[name]} if name in IGNORE_PROVIDERS else {}
        settings = {"openrouter_provider": routing}
    base = agent.make_model(
        name, settings=settings, provider=DEFAULT_PROVIDER
    )  # Phone Finder's settings, and its check that a key is set
    provider = OpenRouterProvider(
        api_key=config.openrouter_api_key(),
        base_url=config.OPENROUTER_BASE_URL,
        app_title="Phone Finder",
        http_client=retrying_client(),
    )
    return OpenRouterModel(name, provider=provider, settings=base.settings)

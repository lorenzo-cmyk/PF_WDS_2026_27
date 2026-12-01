"""Models for the evaluation, named `provider@model` (OpenRouter's ids when there is no `provider@`: `deepseek/x`,
`ollama@qwen3:8b`, `alibaba@qwen-plus`, `opencode@deepseek-v4.1-flash`), so that each arm, the simulated user and the
readers of replies can be served by a different provider. A model on OpenRouter has Phone Finder's settings (its key,
provider policy, usage accounting and prompt caching) plus what long runs need:

- an HTTP client that waits and tries again on 429, 502 and 503 (honouring Retry-After), so a rate limit slows a
  run down instead of ending a dialogue. Free models allow about 20 requests a minute.
- a provider to leave out for a model that one of its providers cannot serve (`IGNORE_PROVIDERS`): OpenRouter falls
  back to another provider when the first is rate-limited, and a fallback that refuses what Pydantic AI sends (a forced
  `tool_choice`) ends the call with a 400 that no retry cures.
- OpenCode Go (`opencode@<id>`, the ids of its public list `https://opencode.ai/inference/go/v1/models`): a
  subscription with an allowance, not a bill, so no cost is reported and `--cost-from` counts it as free. Its key is
  OPENCODE_API_KEY. It asks every client for its own User-Agent and a stable `x-opencode-session` per conversation
  (a model is built per dialogue here, so each has its own); a text model is reached through the API that list
  recommends: Chat Completions, or Responses for OpenAI's (GPT-6 Luna ends its turn with an empty message after
  showing its answer with tools, which `EndsTurnOnEmpty` takes for the end of the turn). What a model takes (no
  temperature, the field its reasoning comes in) is read from that list.
- for free models (ids ending in ':free'), prompts may be used by the provider: OpenRouter routes free models only
  to such providers. The evaluation's prompts are synthetic personas and the catalogue, nothing personal.
"""

from __future__ import annotations

import functools
import uuid
from contextlib import asynccontextmanager
from dataclasses import replace

import httpx2 as httpx  # what pydantic-ai 2.x wants for OpenAI-compatible providers (httpx is deprecated)
from pydantic_ai.messages import ModelRequest, ModelResponse, TextPart, ToolCallPart, ToolReturnPart
from pydantic_ai.models.openai import OpenAIResponsesModel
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


OPENCODE = "opencode"
EXTRA_PROVIDERS = (OPENCODE,)  # providers of the evaluation that Phone Finder itself does not have
OPENCODE_URL = "https://opencode.ai/inference/go"  # OPENCODE_BASE_URL sets another (the pay-as-you-go one)
USER_AGENT = "gsmarena-datasheets-evaluation/1.0"  # OpenCode wants the client's own, not an SDK's


def providers() -> tuple[str, ...]:
    from phonefinder import config

    return (*config.PROVIDERS, *EXTRA_PROVIDERS)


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


def opencode_base() -> str:
    from phonefinder import config

    return config.env("OPENCODE_BASE_URL", OPENCODE_URL).rstrip("/")


@functools.lru_cache(maxsize=1)
def opencode_models() -> dict[str, dict]:
    """OpenCode Go's models by id, from its public list (no key needed); empty when it cannot be read."""
    try:
        res = httpx.get(f"{opencode_base()}/v1/models", timeout=15.0, headers={"User-Agent": USER_AGENT})
        res.raise_for_status()
        return {m["id"]: m for m in res.json()["data"]}
    except (httpx.HTTPError, ValueError, KeyError, TypeError):
        return {}


def opencode_profile(entry: dict) -> dict:
    """What a model of OpenCode Go takes, as a Pydantic AI profile: no sampling settings for one the list says takes no
    temperature (the agent would send temperature 0), and the field its reasoning comes in, sent back with its tool
    calls as DeepSeek's and Step's thinking modes want."""
    profile: dict = {}
    if (entry.get("capabilities") or {}).get("temperature") is False:
        profile["anthropic_disallows_sampling_settings"] = True  # the profile key Phone Finder's temperature rule reads
    field = (((entry.get("api") or {}).get("chat-completions") or {}).get("compatibility") or {}).get("reasoning_field")
    if field:
        profile |= {"openai_chat_thinking_field": field, "openai_chat_send_back_thinking_parts": "field"}
    return profile


END_OF_TURN = " "  # the text that stands for a final message a model left empty


def end_turn_if_empty(response: ModelResponse, messages: list) -> ModelResponse:
    """GPT-6 Luna writes its answer, calls the tools that show it, and then ends with a message whose text is empty:
    it has nothing left to say. Pydantic AI takes an empty reply for no output, asks again and gets the same, until the
    turn fails. A reply with no text and no tool call, to a request that carried tool results, ends the turn: the user
    has seen the answer already. A first reply that is empty stays empty (a real failure)."""
    last = messages[-1] if messages else None
    after_tools = isinstance(last, ModelRequest) and any(isinstance(p, ToolReturnPart) for p in last.parts)
    said = any(isinstance(p, ToolCallPart) or (isinstance(p, TextPart) and p.content.strip()) for p in response.parts)
    if said or not after_tools:
        return response
    return replace(response, parts=[*response.parts, TextPart(END_OF_TURN)])


class EndsTurnOnEmpty(OpenAIResponsesModel):
    """A Responses model whose empty final message, after tool calls, ends the turn (`end_turn_if_empty`)."""

    async def request(self, messages, *args, **kwargs):
        return end_turn_if_empty(await super().request(messages, *args, **kwargs), messages)

    @asynccontextmanager
    async def request_stream(self, messages, *args, **kwargs):
        async with super().request_stream(
            messages, *args, **kwargs
        ) as streamed:  # pylint: disable=contextmanager-generator-missing-cleanup
            get = streamed.get
            streamed.get = lambda: end_turn_if_empty(get(), messages)
            yield streamed


def opencode_uses_responses(entry: dict) -> bool:
    """Whether the list recommends the Responses API for a model: OpenAI's refuse tools together with reasoning over
    Chat Completions."""
    return entry.get("recommended_api") == "responses"


def opencode_model(name: str):
    """A model of OpenCode Go, through the API its list recommends (Chat Completions, or Responses for OpenAI's). The
    session header is stable for this model, which is built for one dialogue; the client has its own User-Agent."""
    from phonefinder import agent, config
    from pydantic_ai.models.openai import OpenAIChatModel
    from pydantic_ai.providers.openai import OpenAIProvider

    key = config.env("OPENCODE_API_KEY")
    if not key:
        raise RuntimeError("OPENCODE_API_KEY is not set")
    headers = {"User-Agent": USER_AGENT, "x-opencode-session": f"ses_{uuid.uuid4().hex}"}
    provider = OpenAIProvider(
        base_url=f"{opencode_base()}/openai/v1", api_key=key, http_client=retrying_client(headers)
    )
    entry = opencode_models().get(name, {})
    settings = {"max_tokens": agent.MAX_OUTPUT_TOKENS}
    if opencode_uses_responses(entry):
        return EndsTurnOnEmpty(name, provider=provider, settings=settings)
    return OpenAIChatModel(name, provider=provider, profile=opencode_profile(entry), settings=settings)


def tool_choice_forced(model) -> bool:
    """Whether a structured output may be asked for by forcing a tool call. OpenCode Go's models take only
    `tool_choice: auto` (some of them reject anything else with a 400), so they return it as a JSON schema instead."""
    client = getattr(model, "client", None)
    return not (client is not None and "opencode.ai" in str(client.base_url))


def make_model(spec: str):
    from phonefinder import agent, config

    provider, name = split_spec(spec)
    if provider == OPENCODE:
        return opencode_model(name)
    if provider != DEFAULT_PROVIDER:  # Ollama, Alibaba: Phone Finder's own settings and check for that provider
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

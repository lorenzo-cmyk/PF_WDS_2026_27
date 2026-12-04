"""OpenCode Go (`LAPTOP_FINDER_PROVIDER=opencode`, the model an id of its public list
`https://opencode.ai/inference/go/v1/models`): a subscription to open-weight and other models behind one key.

- OpenCode asks every client for its own User-Agent (not an SDK's) and a stable `x-opencode-session` header per
  conversation. Pydantic AI writes its own User-Agent into each request's `extra_headers` unless they hold one, so ours
  goes there, in the model's settings and in `session_settings` (a run's settings replace the model's `extra_headers`
  whole). The model's client sends one session id of its own; `session_settings` gives each conversation its own, sent
  with every request of its turns (the web app has one model for all of its conversations).
- What a model takes is read from the public list (no key needed): no temperature for one that says so, and the field
  its reasoning comes in. The list is kept once read; if it cannot be read, a model gets the plain Chat Completions
  defaults, and the list is tried again only after `RETRY_LIST_S` (the read blocks: a list that is down would stall
  every model built).
- A model whose list entry recommends the Responses API (OpenAI's: they refuse tools together with reasoning over Chat
  Completions) is served through `OpenAIResponsesModel`, the others through `OpenAIChatModel` on `{base}/openai/v1`.
- Its models take only `tool_choice: auto`; Laptop Finder never forces a tool call, so nothing to do here.
- The HTTP client waits and tries again on 429, 502 and 503 (honouring Retry-After): a subscription has a rate limit.
"""

from __future__ import annotations

import time
import uuid
from contextlib import asynccontextmanager
from dataclasses import replace

import httpx2 as httpx  # what pydantic-ai 2.x wants for OpenAI-compatible providers (httpx is deprecated)
from pydantic_ai.messages import ModelRequest, ModelResponse, TextPart, ToolCallPart, ToolReturnPart
from pydantic_ai.models.openai import OpenAIChatModel, OpenAIResponsesModel
from pydantic_ai.providers.openai import OpenAIProvider
from pydantic_ai.retries import AsyncHTTPX2TenacityTransport, RetryConfig, wait_retry_after
from tenacity import retry_if_exception_type, stop_after_attempt, wait_exponential

from . import config

USER_AGENT = "laptop-finder/1.0"
RETRY_STATUSES = (429, 502, 503)
ATTEMPTS = 8
MAX_WAIT_S = 90.0
TIMEOUT_S = 300.0


def check_response(response: httpx.Response) -> None:
    if response.status_code in RETRY_STATUSES:
        response.raise_for_status()


def retrying_client(headers: dict[str, str] | None = None) -> httpx.AsyncClient:
    retry = RetryConfig(
        retry=retry_if_exception_type((httpx.HTTPStatusError, httpx.TransportError)),
        wait=wait_retry_after(fallback_strategy=wait_exponential(multiplier=2, max=MAX_WAIT_S), max_wait=MAX_WAIT_S),
        stop=stop_after_attempt(ATTEMPTS),
        reraise=True,
    )
    return httpx.AsyncClient(
        transport=AsyncHTTPX2TenacityTransport(retry, validate_response=check_response),
        timeout=TIMEOUT_S,
        headers=headers,
    )


LISTS: dict[str, dict[str, dict]] = {}  # base URL -> its model list, once read
FAILED: dict[str, float] = {}  # base URL -> when reading its list last failed (time.monotonic)
RETRY_LIST_S = 300.0


def models_list(base: str) -> dict[str, dict]:
    """OpenCode Go's models by id, from its public list (no key needed); empty when it cannot be read. A list read is
    kept for the process; after a failure, the list is read again only once `RETRY_LIST_S` have passed."""
    if base in LISTS:
        return LISTS[base]
    if base in FAILED and time.monotonic() - FAILED[base] < RETRY_LIST_S:
        return {}
    try:
        res = httpx.get(f"{base}/v1/models", timeout=15.0, headers={"User-Agent": USER_AGENT})
        res.raise_for_status()
        LISTS[base] = {m["id"]: m for m in res.json()["data"]}
    except (httpx.HTTPError, ValueError, KeyError, TypeError):
        FAILED[base] = time.monotonic()
        return {}
    FAILED.pop(base, None)
    return LISTS[base]


def profile_of(entry: dict) -> dict:
    """What a model takes, as a Pydantic AI profile: no sampling settings for one the list says takes no temperature
    (the agent would send temperature 0; `agent.sampling_settings` reads this key), and the field its reasoning comes
    in, sent back with its tool calls as DeepSeek's and Step's thinking modes want."""
    profile: dict = {}
    if (entry.get("capabilities") or {}).get("temperature") is False:
        profile["anthropic_disallows_sampling_settings"] = True
    field = (((entry.get("api") or {}).get("chat-completions") or {}).get("compatibility") or {}).get("reasoning_field")
    if field:
        profile |= {"openai_chat_thinking_field": field, "openai_chat_send_back_thinking_parts": "field"}
    return profile


def uses_responses(entry: dict) -> bool:
    return entry.get("recommended_api") == "responses"


END_OF_TURN = " "  # the text that stands for a final message a model left empty


def end_turn_if_empty(response: ModelResponse, messages: list) -> ModelResponse:
    """GPT-6 Luna writes its answer, calls the tools that show it (show_picks, suggest_followups), and then ends with a
    message whose text is empty: it has nothing left to say. Pydantic AI takes an empty reply for no output, asks again
    and gets the same, until the turn fails. A reply with no text and no tool call, to a request that carried tool
    results, ends the turn: the user has seen the answer already (it was streamed before the tools). A first reply that
    is empty stays empty (a real failure)."""
    last = messages[-1] if messages else None
    after_tools = isinstance(last, ModelRequest) and any(isinstance(p, ToolReturnPart) for p in last.parts)
    said = any(isinstance(p, ToolCallPart) or (isinstance(p, TextPart) and p.content.strip()) for p in response.parts)
    if said or not after_tools:
        return response
    return replace(response, parts=[*response.parts, TextPart(END_OF_TURN)])


class OpenCode:  # pylint: disable=too-few-public-methods
    """Marks a model served by OpenCode Go, whatever its endpoint: `is_opencode`."""


class OpenCodeChat(OpenCode, OpenAIChatModel):  # pylint: disable=abstract-method  # pydantic-ai's optional methods
    """An OpenCode Go model through Chat Completions."""


def is_opencode(model) -> bool:
    return isinstance(model, OpenCode)


def session_settings(model, conversation_id: str) -> dict:
    """Model settings that send a conversation's own `x-opencode-session`, with our User-Agent (they replace the
    model's `extra_headers`); nothing for a model of another provider."""
    if not is_opencode(model):
        return {}
    return {"extra_headers": {"User-Agent": USER_AGENT, "x-opencode-session": f"ses_{conversation_id}"}}


class EndsTurnOnEmpty(OpenCode, OpenAIResponsesModel):
    """A Responses model whose empty final message, after tool calls, ends the turn (`end_turn_if_empty`)."""

    async def request(self, messages, *args, **kwargs):
        return end_turn_if_empty(await super().request(messages, *args, **kwargs), messages)

    @asynccontextmanager
    async def request_stream(self, messages, *args, **kwargs):
        # pylint: disable-next=contextmanager-generator-missing-cleanup
        async with super().request_stream(messages, *args, **kwargs) as streamed:
            get = streamed.get
            streamed.get = lambda: end_turn_if_empty(get(), messages)
            yield streamed


def opencode_model(name: str, api_key: str | None = None, settings: dict | None = None):
    """A model of OpenCode Go, through the API its list recommends (Chat Completions, or Responses for OpenAI's).
    `settings` are the model's (agent.make_model adds the output cap)."""
    key = api_key or config.opencode_api_key()
    if not key:
        raise RuntimeError("OPENCODE_API_KEY is not set")
    base = config.OPENCODE_BASE_URL
    headers = {"User-Agent": USER_AGENT, "x-opencode-session": f"ses_{uuid.uuid4().hex}"}
    provider = OpenAIProvider(base_url=f"{base}/openai/v1", api_key=key, http_client=retrying_client(headers))
    settings = dict(settings or {})
    settings["extra_headers"] = {"User-Agent": USER_AGENT, **(settings.get("extra_headers") or {})}
    entry = models_list(base).get(name, {})
    profile = profile_of(entry)
    if uses_responses(entry):
        return EndsTurnOnEmpty(name, provider=provider, profile=profile, settings=settings)
    return OpenCodeChat(name, provider=provider, profile=profile, settings=settings)

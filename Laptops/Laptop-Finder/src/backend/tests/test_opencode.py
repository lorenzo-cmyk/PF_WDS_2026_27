"""The OpenCode Go provider and the end of a turn that a model leaves with an empty message. No network: the model
list is stubbed and no request leaves."""

import pytest
from pydantic_ai import Agent
from pydantic_ai.messages import ModelRequest, ModelResponse, TextPart, ToolCallPart, ToolReturnPart, UserPromptPart
from pydantic_ai.models.openai import OpenAIChatModel, OpenAIResponsesModel
from pydantic_ai.models.test import TestModel
from pydantic_ai.providers.openai import OpenAIProvider

from laptopfinder import agent, config, opencode

REAL_MODELS_LIST = opencode.models_list  # the autouse fixture replaces it in the module

LIST = {
    "plain": {"id": "plain"},
    "deepseek": {
        "id": "deepseek",
        "capabilities": {"temperature": False},
        "api": {"chat-completions": {"compatibility": {"reasoning_field": "reasoning_content"}}},
    },
    "luna": {"id": "luna", "recommended_api": "responses", "capabilities": {"temperature": False}},
}


@pytest.fixture(autouse=True)
def _list(monkeypatch):
    monkeypatch.setattr(opencode, "models_list", lambda base: LIST)
    monkeypatch.setenv("OPENCODE_API_KEY", "sk-oc-test")


def headers_of(model):
    return model.client._client.headers  # pylint: disable=protected-access


def test_opencode_is_a_provider_with_its_own_key_and_needs_a_model_and_a_key(monkeypatch):
    assert "opencode" in config.PROVIDERS
    assert config.provider_api_key("opencode") == "sk-oc-test"
    monkeypatch.setattr(config, "PROVIDER", "opencode")
    monkeypatch.setattr(config, "MODEL", "")
    assert not config.llm_configured()
    with pytest.raises(SystemExit, match="LAPTOP_FINDER_PROVIDER=opencode needs LAPTOP_FINDER_MODEL"):
        config.check_provider()
    monkeypatch.setattr(config, "MODEL", "plain")
    config.check_provider()
    assert config.llm_configured()
    monkeypatch.setenv("OPENCODE_API_KEY", "")
    assert not config.llm_configured()
    with pytest.raises(RuntimeError, match="OPENCODE_API_KEY"):
        agent.make_model("plain", provider="opencode")


def test_a_chat_model_has_the_base_url_its_own_user_agent_and_a_stable_session(monkeypatch):
    monkeypatch.setattr(config, "OPENCODE_BASE_URL", "http://10.0.0.9:9000/go")
    model = agent.make_model("plain", provider="opencode")
    assert model.__class__ is opencode.OpenCodeChat and isinstance(model, OpenAIChatModel)
    assert str(model.client.base_url).rstrip("/") == "http://10.0.0.9:9000/go/openai/v1"
    assert model.settings == {
        "max_tokens": agent.MAX_OUTPUT_TOKENS,
        "extra_headers": {"User-Agent": opencode.USER_AGENT},
    }
    headers = headers_of(model)
    assert headers["user-agent"] == opencode.USER_AGENT
    assert headers["x-opencode-session"].startswith("ses_")
    other = headers_of(agent.make_model("plain", provider="opencode"))
    assert other["x-opencode-session"] != headers["x-opencode-session"]  # one per model object (per conversation)


def test_what_the_list_says_a_model_takes_decides_its_profile_and_the_temperature():
    plain = agent.make_model("plain", provider="opencode")
    assert agent.sampling_settings(plain) == {"temperature": agent.TEMPERATURE}
    deepseek = agent.make_model("deepseek", provider="opencode")
    assert agent.sampling_settings(deepseek) == {}  # takes no temperature
    assert deepseek.profile["openai_chat_thinking_field"] == "reasoning_content"
    assert deepseek.profile["openai_chat_send_back_thinking_parts"] == "field"
    assert opencode.profile_of({}) == {}


def test_a_model_the_list_recommends_responses_for_goes_through_the_responses_api():
    model = agent.make_model("luna", provider="opencode")
    assert isinstance(model, OpenAIResponsesModel) and isinstance(model, opencode.EndsTurnOnEmpty)
    assert agent.sampling_settings(model) == {}
    assert not isinstance(agent.make_model("plain", provider="opencode"), opencode.EndsTurnOnEmpty)


def test_a_model_missing_from_an_unreadable_list_is_chat_with_defaults(monkeypatch):
    monkeypatch.setattr(opencode, "models_list", lambda base: {})
    assert agent.make_model("anything", provider="opencode").__class__ is opencode.OpenCodeChat


def test_the_models_list_is_empty_when_it_cannot_be_read(monkeypatch):
    def refuse(*args, **kwargs):
        raise opencode.httpx.ConnectError("no network")

    monkeypatch.setattr(opencode.httpx, "get", refuse)
    monkeypatch.setattr(opencode, "LISTS", {})
    monkeypatch.setattr(opencode, "FAILED", {})
    assert REAL_MODELS_LIST("http://127.0.0.1:1") == {} and not opencode.LISTS  # a failure is not kept


def test_the_models_list_is_read_again_after_a_failure_and_kept_once_read(monkeypatch):
    import httpx2

    calls = []

    def get(url, **kwargs):
        calls.append(url)
        if len(calls) == 1:
            raise opencode.httpx.ConnectError("no network")
        return httpx2.Response(200, json={"data": [{"id": "m"}]}, request=httpx2.Request("GET", url))

    now = [1000.0]
    monkeypatch.setattr(opencode.httpx, "get", get)
    monkeypatch.setattr(opencode.time, "monotonic", lambda: now[0])
    monkeypatch.setattr(opencode, "LISTS", {})
    monkeypatch.setattr(opencode, "FAILED", {})
    assert REAL_MODELS_LIST("http://x") == {}
    now[0] += opencode.RETRY_LIST_S - 1
    assert REAL_MODELS_LIST("http://x") == {} and len(calls) == 1  # too soon: not read again
    now[0] += 1
    assert REAL_MODELS_LIST("http://x") == {"m": {"id": "m"}} == REAL_MODELS_LIST("http://x")
    assert len(calls) == 2 and not opencode.FAILED


def test_each_conversation_has_its_own_session(monkeypatch):
    monkeypatch.setenv("OPENCODE_API_KEY", "k")
    model = opencode.opencode_model("ds")
    assert opencode.session_settings(model, "abc") == {
        "extra_headers": {"User-Agent": opencode.USER_AGENT, "x-opencode-session": "ses_abc"}
    }
    assert not opencode.session_settings(TestModel(), "abc")  # another provider: nothing


def test_the_client_retries_rate_limits_only():
    import httpx2

    for status in opencode.RETRY_STATUSES:
        with pytest.raises(httpx2.HTTPStatusError):
            opencode.check_response(httpx2.Response(status, request=httpx2.Request("POST", "http://x")))
    opencode.check_response(httpx2.Response(400))


# --- an empty final message after tool calls ends the turn ---------------------------------------------------------

TOOL_RESULT = ModelRequest(parts=[ToolReturnPart(tool_name="show_picks", content="Shown.", tool_call_id="1")])
FIRST = ModelRequest(parts=[UserPromptPart("hi")])


def test_an_empty_reply_after_tool_results_ends_the_turn_and_adds_no_visible_text():
    out = opencode.end_turn_if_empty(ModelResponse(parts=[]), [FIRST, TOOL_RESULT])
    assert [p.content for p in out.parts] == [opencode.END_OF_TURN]
    out = opencode.end_turn_if_empty(ModelResponse(parts=[TextPart("  ")]), [FIRST, TOOL_RESULT])
    assert out.parts[-1].content == opencode.END_OF_TURN


def test_a_reply_with_text_or_a_tool_call_and_a_first_empty_reply_are_left_alone():
    said = ModelResponse(parts=[TextPart("Here you go")])
    assert opencode.end_turn_if_empty(said, [FIRST, TOOL_RESULT]) is said
    called = ModelResponse(parts=[ToolCallPart("show_picks", {})])
    assert opencode.end_turn_if_empty(called, [FIRST, TOOL_RESULT]) is called
    empty = ModelResponse(parts=[])
    assert opencode.end_turn_if_empty(empty, [FIRST]) is empty  # a real failure stays one
    assert opencode.end_turn_if_empty(empty, []) is empty


async def test_a_turn_that_ends_with_an_empty_message_after_its_tools_completes(monkeypatch):
    sent = []

    async def scripted(self, messages, *args, **kwargs):
        sent.append(messages)
        if len(sent) == 1:
            return ModelResponse(parts=[TextPart("The answer."), ToolCallPart("show", {})])
        return ModelResponse(parts=[])  # nothing left to say

    monkeypatch.setattr(OpenAIResponsesModel, "request", scripted)
    model = opencode.EndsTurnOnEmpty("m", provider=OpenAIProvider(api_key="k", base_url="http://127.0.0.1:1/v1"))
    ag = Agent(model, retries=3)
    ag.tool_plain(lambda: "Shown.", name="show")
    result = await ag.run("hi")
    assert len(sent) == 2  # no retries: the empty message ended the turn
    assert result.output.strip() == ""


async def test_another_model_still_fails_on_an_empty_reply():
    from pydantic_ai.exceptions import UnexpectedModelBehavior
    from pydantic_ai.models.function import FunctionModel

    def empty(messages, info):
        return ModelResponse(parts=[])

    with pytest.raises(UnexpectedModelBehavior):
        await Agent(FunctionModel(empty), retries=3).run("hi")


def test_the_assistant_sends_each_conversations_session(monkeypatch):
    """The web app has one model for every conversation: each turn carries its conversation's own session id."""
    import asyncio

    from laptopfinder.agent import Assistant, Conversation

    seen = []
    model = opencode.opencode_model("plain")

    class Stop(Exception):
        pass

    def stream(self, *args, model_settings=None, **kwargs):
        seen.append(model_settings)
        raise Stop

    monkeypatch.setattr(Agent, "run_stream_events", stream)
    store = type("S", (), {})()
    a = Assistant(store, model=model, model_name="plain")
    for conv in (Conversation(id="one"), Conversation(id="two")):
        asyncio.run(_drain(a.run(conv, {"text": "hi"})))  # the turn fails (an error event): the request is what counts
    assert [s["extra_headers"]["x-opencode-session"] for s in seen] == ["ses_one", "ses_two"]


async def _drain(events):
    return [e async for e in events]


def test_requests_carry_our_user_agent_and_the_conversation_s_session(monkeypatch):
    """Pydantic AI writes its own User-Agent into a request unless the settings hold one: ours must reach the wire."""
    import asyncio

    import httpx2

    seen = []

    def answer(request):
        seen.append(request.headers)
        message = {"role": "assistant", "content": "hi"}
        return httpx2.Response(
            200,
            json={
                "id": "x",
                "object": "chat.completion",
                "created": 0,
                "model": "plain",
                "choices": [{"index": 0, "finish_reason": "stop", "message": message}],
            },
        )

    monkeypatch.setattr(
        opencode,
        "retrying_client",
        lambda headers=None: httpx2.AsyncClient(transport=httpx2.MockTransport(answer), headers=headers),
    )
    model = opencode.opencode_model("plain")
    asyncio.run(Agent(model).run("hi"))
    asyncio.run(Agent(model).run("hi", model_settings=opencode.session_settings(model, "abc")))
    assert [h["user-agent"] for h in seen] == [opencode.USER_AGENT] * 2
    assert seen[1]["x-opencode-session"] == "ses_abc"

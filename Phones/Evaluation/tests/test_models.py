import asyncio

import httpx2 as httpx
import pytest

from src.decision import cli, models


def test_is_free():
    assert models.is_free("google/gemma-4-31b-it:free") and not models.is_free("anthropic/claude-opus-5.5")


def test_make_model_free_and_paid(monkeypatch):
    from phonefinder import config

    monkeypatch.setattr(config, "openrouter_api_key", lambda: "sk-test")
    free = models.make_model("x/y:free")
    assert free.model_name == "x/y:free" and free.settings["openrouter_provider"]["data_collection"] == "allow"
    assert free.settings["openrouter_usage"] == {"include": True}
    paid = models.make_model("x/y")
    assert paid.settings["openrouter_provider"]["data_collection"] == config.DATA_COLLECTION
    assert cli.make_model("x/z").model_name == "x/z"


def test_make_model_zdr(monkeypatch):
    from phonefinder import config

    monkeypatch.setattr(config, "openrouter_api_key", lambda: "sk-test")
    monkeypatch.setattr(config, "ZDR", True)
    assert models.make_model("x/y:free").settings["openrouter_provider"]["zdr"] is True


def test_retrying_client_waits_on_429(monkeypatch):
    calls = []

    def handler(request):
        calls.append(request)
        if len(calls) < 3:
            return httpx.Response(429, headers={"Retry-After": "0"})
        return httpx.Response(200, json={"ok": True})

    client = models.retrying_client()
    client._transport.wrapped = httpx.MockTransport(handler)  # pylint: disable=protected-access

    async def go():
        async with client:
            return await client.get("https://example.invalid/")

    assert asyncio.run(go()).status_code == 200 and len(calls) == 3


def testcheck_response_lets_other_errors_through():
    models.check_response(httpx.Response(400, request=httpx.Request("GET", "https://x.invalid")))
    with pytest.raises(httpx.HTTPStatusError):
        models.check_response(httpx.Response(503, request=httpx.Request("GET", "https://x.invalid")))


def test_models_name_their_provider():
    assert models.split_spec("deepseek/x") == ("openrouter", "deepseek/x")
    assert models.split_spec("ollama@qwen3:8b") == ("ollama", "qwen3:8b")
    assert models.split_spec("openrouter@x/y:free") == ("openrouter", "x/y:free")
    assert models.label("openrouter@x/y") == "x/y" and models.label("alibaba@qwen-plus") == "alibaba@qwen-plus"
    for bad in ("nowhere@x", "ollama@", "@x"):
        with pytest.raises(ValueError, match="provider@model"):
            models.split_spec(bad)


def test_make_model_on_other_providers(monkeypatch):
    from phonefinder import config

    ollama = models.make_model("ollama@qwen3:8b")
    assert ollama.model_name == "qwen3:8b" and ollama.settings["extra_body"]["options"]["num_ctx"]
    monkeypatch.setattr(config, "alibaba_api_key", lambda: "sk-test")
    assert models.make_model("alibaba@qwen-plus").model_name == "qwen-plus"
    monkeypatch.setattr(config, "openrouter_api_key", lambda: "sk-test")
    monkeypatch.setattr(config, "PROVIDER", "ollama")  # the app's environment does not change an evaluation's model
    assert models.make_model("x/y").settings["openrouter_usage"] == {"include": True}


def test_a_provider_that_cannot_serve_a_model_is_left_out(monkeypatch):
    from phonefinder import config

    monkeypatch.setattr(config, "openrouter_api_key", lambda: "sk-test")
    ember = models.make_model("meta/muse-ember").settings["openrouter_provider"]
    assert ember["ignore"] == ["Meta"] and ember["data_collection"] == config.DATA_COLLECTION
    assert "ignore" not in models.make_model("x/y").settings["openrouter_provider"]


REASONING = {"chat-completions": {"compatibility": {"reasoning_field": "reasoning_content"}}}
LIST = {
    "ds": {"capabilities": {"temperature": True}, "api": REASONING},
    "claude": {"capabilities": {"temperature": False}, "api": {"messages": {}}},
}


def test_opencode_is_a_provider_of_the_evaluation():
    assert models.split_spec("opencode@deepseek-v4.1-flash") == ("opencode", "deepseek-v4.1-flash")
    assert models.label("opencode@x") == "opencode@x" and "opencode" in models.providers()
    with pytest.raises(ValueError, match="opencode"):
        models.split_spec("nowhere@x")


def test_opencode_profile_follows_the_models_list():
    assert models.opencode_profile(LIST["claude"]) == {"anthropic_disallows_sampling_settings": True}
    assert models.opencode_profile(LIST["ds"]) == {
        "openai_chat_thinking_field": "reasoning_content",
        "openai_chat_send_back_thinking_parts": "field",
    }
    assert models.opencode_profile({}) == {}  # a model the list does not have, or a list that could not be read


def test_an_opencode_model_has_its_own_user_agent_and_a_session_of_its_own(monkeypatch):
    monkeypatch.setattr(models, "opencode_models", lambda: LIST)
    monkeypatch.setenv("OPENCODE_API_KEY", "k-test")
    a, b = models.make_model("opencode@ds"), models.make_model("opencode@claude")
    ha, hb = a.client._client.headers, b.client._client.headers  # pylint: disable=protected-access
    assert ha["user-agent"] == models.USER_AGENT and ha["x-opencode-session"].startswith("ses_")
    assert ha["x-opencode-session"] != hb["x-opencode-session"]  # one per model, which is built for one dialogue
    assert str(a.client.base_url) == "https://opencode.ai/inference/go/openai/v1/" and a.model_name == "ds"
    assert a.profile.get("openai_chat_thinking_field") == "reasoning_content"
    assert b.profile.get("anthropic_disallows_sampling_settings") is True
    monkeypatch.delenv("OPENCODE_API_KEY")
    with pytest.raises(RuntimeError, match="OPENCODE_API_KEY"):
        models.make_model("opencode@ds")


def _turn(*, tool_return: bool) -> list:
    from pydantic_ai.messages import ModelRequest, ToolReturnPart, UserPromptPart

    part = ToolReturnPart("show_picks", "Shown to the user.") if tool_return else UserPromptPart("hi")
    return [ModelRequest(parts=[part])]


def test_an_empty_final_message_after_tool_calls_ends_the_turn():
    from pydantic_ai.messages import ModelResponse, TextPart, ThinkingPart, ToolCallPart

    empty = ModelResponse(parts=[TextPart("")])
    ended = models.end_turn_if_empty(empty, _turn(tool_return=True))
    assert [p.content for p in ended.parts] == ["", models.END_OF_TURN]  # something to take as the final text
    thinking = ModelResponse(parts=[ThinkingPart("")])  # a reply of thinking only is the same
    assert models.end_turn_if_empty(thinking, _turn(tool_return=True)).parts[-1].content == models.END_OF_TURN
    # not when the model did answer or call a tool, nor when it is the first reply to the user
    said = ModelResponse(parts=[TextPart("Here you go")])
    call = ModelResponse(parts=[ToolCallPart("run_sql", "{}")])
    assert models.end_turn_if_empty(said, _turn(tool_return=True)) is said
    assert models.end_turn_if_empty(call, _turn(tool_return=True)) is call
    assert models.end_turn_if_empty(empty, _turn(tool_return=False)) is empty
    assert models.end_turn_if_empty(empty, []) is empty


def test_an_opencode_model_the_list_recommends_responses_for_is_served_through_it(monkeypatch):
    from pydantic_ai.models.openai import OpenAIChatModel, OpenAIResponsesModel

    monkeypatch.setattr(models, "opencode_models", lambda: {**LIST, "luna": {"recommended_api": "responses"}})
    monkeypatch.setenv("OPENCODE_API_KEY", "k-test")
    luna = models.make_model("opencode@luna")
    assert isinstance(luna, models.EndsTurnOnEmpty) and isinstance(luna, OpenAIResponsesModel)
    assert luna.model_name == "luna"
    assert str(luna.client.base_url) == "https://opencode.ai/inference/go/openai/v1/"
    assert luna.client._client.headers["user-agent"] == models.USER_AGENT  # pylint: disable=protected-access
    assert isinstance(models.make_model("opencode@ds"), OpenAIChatModel)  # the others stay on Chat Completions
    assert not models.tool_choice_forced(luna)  # as every OpenCode model: structured output as a JSON schema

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


def test_opencode_is_a_provider_of_the_evaluation():
    assert models.split_spec("opencode@deepseek-v4.1-flash") == ("opencode", "deepseek-v4.1-flash")
    assert models.label("opencode@x") == "opencode@x" and "opencode" in models.providers()
    with pytest.raises(ValueError, match="opencode"):
        models.split_spec("nowhere@x")


def test_an_opencode_model_is_phone_finders(monkeypatch):
    """OpenCode's code lives in Phone Finder (`phonefinder.opencode`, tested there): here, that the evaluation builds
    its models through it, with the app's output cap, and asks for structured output the way those models take it."""
    from phonefinder import agent, opencode

    monkeypatch.setattr(opencode, "models_list", lambda base: {"luna": {"recommended_api": "responses"}})
    monkeypatch.setenv("OPENCODE_API_KEY", "k-test")
    chat, luna = models.make_model("opencode@ds"), models.make_model("opencode@luna")
    assert chat.model_name == "ds" and chat.settings["max_tokens"] == agent.MAX_OUTPUT_TOKENS
    assert isinstance(luna, opencode.EndsTurnOnEmpty) and luna.settings["max_tokens"] == agent.MAX_OUTPUT_TOKENS
    assert not models.tool_choice_forced(chat) and not models.tool_choice_forced(
        luna
    )  # a JSON schema, not a forced tool
    monkeypatch.delenv("OPENCODE_API_KEY")
    with pytest.raises(RuntimeError, match="OPENCODE_API_KEY"):
        models.make_model("opencode@ds")


def test_another_opencode_endpoint_is_opencode_too(monkeypatch):
    from phonefinder import config, opencode

    monkeypatch.setattr(opencode, "models_list", lambda base: {})  # no network
    monkeypatch.setenv("OPENCODE_API_KEY", "k-test")
    monkeypatch.setenv("OPENROUTER_API_KEY", "k-test")
    monkeypatch.setattr(config, "OPENCODE_BASE_URL", "https://pay-as-you-go.example/zen")
    assert not models.tool_choice_forced(models.make_model("opencode@ds"))
    assert models.tool_choice_forced(models.make_model("deepseek/deepseek-v4"))  # OpenRouter: a forced tool

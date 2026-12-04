"""Settings: one .env, an empty value counts as unset, OpenRouter's URL is configurable."""

from pathlib import Path

import pytest

from phonefinder import agent, config


def test_an_empty_setting_counts_as_unset(monkeypatch):
    monkeypatch.setenv("PF_TEST", "")
    assert config.env("PF_TEST", "fallback") == "fallback"
    monkeypatch.setenv("PF_TEST", "  value ")
    assert config.env("PF_TEST", "fallback") == "value"
    monkeypatch.delenv("PF_TEST")
    assert config.env("PF_TEST") == ""


def test_the_key_is_read_when_asked(monkeypatch):
    monkeypatch.setenv("OPENROUTER_API_KEY", "")
    assert config.openrouter_api_key() == ""
    monkeypatch.setenv("OPENROUTER_API_KEY", "sk-test")
    assert config.openrouter_api_key() == "sk-test"


def test_the_openrouter_url_and_model_come_from_the_settings(monkeypatch):
    monkeypatch.setattr(config, "OPENROUTER_BASE_URL", "http://10.0.0.5:8000/v1")
    model = agent.make_model("some/model", "sk-test")
    assert str(model.client.base_url).rstrip("/") == "http://10.0.0.5:8000/v1"
    assert model.model_name == "some/model"


def test_the_default_url_is_openrouters():
    assert config.env("PF_UNSET_FOR_TEST", "https://openrouter.ai/api/v1") == "https://openrouter.ai/api/v1"
    assert config.OPENROUTER_BASE_URL  # never empty


def test_without_prices_there_is_no_catalogue(tmp_path, monkeypatch):
    assert config.missing_prices(tmp_path)
    (tmp_path / "2026-11-20").mkdir()
    assert config.missing_prices(tmp_path)  # a folder with no parsed files is not a snapshot
    with pytest.raises(SystemExit) as exc:
        config.require_dataset(config.DATA_DIR, tmp_path)
    assert "no idealo prices" in str(exc.value) and "PHONE_FINDER_PRICES_DIR" in str(exc.value)
    (tmp_path / "2026-11-20" / "products.jsonl").write_text("")
    (tmp_path / "2026-11-20" / "matches.jsonl").write_text("")
    assert not config.missing_prices(tmp_path)


def test_providers_are_asked_not_to_train_and_optionally_not_to_retain(monkeypatch):
    monkeypatch.setattr(config, "ZDR", False)
    s = agent.make_model("some/model", "sk-test").settings
    assert s["openrouter_provider"] == {"data_collection": config.DATA_COLLECTION}
    assert s["openrouter_usage"] == {"include": True}  # the cost of each request comes back with it
    assert s["max_tokens"] == agent.MAX_OUTPUT_TOKENS  # else OpenRouter holds the whole output window against credit
    # prompt caching: tools, the fixed system prompt, and the conversation (applied where the model supports it)
    assert s["openrouter_cache_tool_definitions"] is s["openrouter_cache_instructions"] is True
    assert s["openrouter_cache_messages"] is True
    monkeypatch.setattr(config, "ZDR", True)
    assert agent.make_model("some/model", "sk-test").settings["openrouter_provider"]["zdr"] is True


@pytest.mark.parametrize("model,marks", [("anthropic/claude-sonnet-4.5", 3), ("openai/gpt-5", 0)])
def test_cache_breakpoints_reach_the_request_where_the_model_takes_them(monkeypatch, store, model, marks):
    """On a Claude model the request marks the last tool, the system prompt and the last message for caching;
    a model that caches on its own gets no marks. The request never leaves: a fake transport records it."""
    import json

    import httpx2
    from pydantic_ai.providers.openrouter import OpenRouterProvider

    sent = []

    def record(request):
        sent.append(json.loads(request.content))
        return httpx2.Response(500)

    real = OpenRouterProvider.__init__

    def offline(self, **kw):
        real(self, **{**kw, "http_client": httpx2.AsyncClient(transport=httpx2.MockTransport(record))})

    monkeypatch.setattr(OpenRouterProvider, "__init__", offline)
    agent.Assistant(store, model_name=model, api_key="sk-test", limits={"request_limit": 1}).run_sync(
        agent.Conversation(), "hi"
    )
    body = sent[0]
    assert json.dumps(body).count("cache_control") == marks
    if marks:
        assert "cache_control" in body["tools"][-1]
        assert "cache_control" in json.dumps(body["messages"][0]) and "cache_control" in json.dumps(
            body["messages"][-1]
        )


def test_the_ollama_provider_needs_no_key_and_none_of_openrouters_settings(monkeypatch):
    monkeypatch.setattr(config, "PROVIDER", "ollama")
    monkeypatch.setattr(config, "OLLAMA_BASE_URL", "http://10.0.0.7:11434/v1")
    monkeypatch.setenv("OPENROUTER_API_KEY", "")
    model = agent.make_model("qwen3.5:0.8b")
    assert type(model).__name__ == "OpenAIChatModel"
    assert model.model_name == "qwen3.5:0.8b"
    assert str(model.client.base_url).rstrip("/") == "http://10.0.0.7:11434/v1"
    # the context window Ollama is asked for with every request (its own default is smaller)
    assert model.settings == {"max_tokens": agent.MAX_OUTPUT_TOKENS, "extra_body": {"options": {"num_ctx": 12288}}}


def test_the_alibaba_provider_uses_its_own_key_and_url_and_none_of_openrouters_settings(monkeypatch):
    monkeypatch.setattr(config, "PROVIDER", "alibaba")
    monkeypatch.setattr(config, "ALIBABA_BASE_URL", "http://10.0.0.8:9000/compatible-mode/v1")
    monkeypatch.setenv("OPENROUTER_API_KEY", "")
    monkeypatch.setenv("ALIBABA_API_KEY", "")
    monkeypatch.setenv("DASHSCOPE_API_KEY", "")
    with pytest.raises(RuntimeError, match="ALIBABA_API_KEY"):
        agent.make_model("qwen-plus")
    monkeypatch.setenv("DASHSCOPE_API_KEY", "sk-dash")  # Alibaba's own docs name the key this way
    assert config.alibaba_api_key() == "sk-dash"
    model = agent.make_model("qwen-plus", config.provider_api_key())
    assert type(model).__name__ == "OpenAIChatModel"
    assert model.model_name == "qwen-plus"
    assert str(model.client.base_url).rstrip("/") == "http://10.0.0.8:9000/compatible-mode/v1"
    assert model.settings == {"max_tokens": agent.MAX_OUTPUT_TOKENS}


def test_alibaba_needs_a_model_and_a_key_to_be_the_llm(monkeypatch):
    monkeypatch.setattr(config, "PROVIDER", "alibaba")
    monkeypatch.setattr(config, "MODEL", "")
    with pytest.raises(SystemExit, match="needs PHONE_FINDER_MODEL"):
        config.check_provider()
    monkeypatch.setattr(config, "MODEL", "qwen-plus")
    monkeypatch.setenv("ALIBABA_API_KEY", "")
    monkeypatch.setenv("DASHSCOPE_API_KEY", "")
    assert not config.llm_configured()
    monkeypatch.setenv("ALIBABA_API_KEY", "sk-x")
    assert config.llm_configured()
    assert config.provider_api_key() == "sk-x"


def test_an_unknown_provider_or_a_stale_prefix_stops_at_startup(monkeypatch):
    monkeypatch.setattr(config, "PROVIDER", "nope")
    with pytest.raises(SystemExit, match="not one of"):
        config.check_provider()
    monkeypatch.setattr(config, "PROVIDER", "openrouter")
    monkeypatch.setattr(config, "MODEL", "ollama:qwen3.5:0.8b")
    with pytest.raises(SystemExit, match="PHONE_FINDER_PROVIDER=ollama and PHONE_FINDER_MODEL=qwen3.5:0.8b"):
        config.check_provider()
    monkeypatch.setattr(config, "PROVIDER", "ollama")
    monkeypatch.setattr(config, "MODEL", "")
    with pytest.raises(SystemExit, match="needs PHONE_FINDER_MODEL"):
        config.check_provider()


def test_llm_is_configured_by_a_key_for_openrouter_and_a_model_for_ollama(monkeypatch):
    monkeypatch.setenv("OPENROUTER_API_KEY", "")
    monkeypatch.setattr(config, "PROVIDER", "openrouter")
    assert not config.llm_configured()
    monkeypatch.setenv("OPENROUTER_API_KEY", "sk-x")
    assert config.llm_configured()
    monkeypatch.setattr(config, "PROVIDER", "ollama")
    monkeypatch.setattr(config, "MODEL", "qwen3.5:0.8b")
    monkeypatch.setenv("OPENROUTER_API_KEY", "")
    assert config.llm_configured()


@pytest.mark.parametrize("raw", ["abc", "0", "-3", "inf", "nan"])
def test_a_bad_turn_timeout_stops_with_a_plain_message(monkeypatch, raw):
    monkeypatch.setenv("PF_TEST_TIMEOUT", raw)
    with pytest.raises(SystemExit, match="PF_TEST_TIMEOUT"):
        config._positive_float("PF_TEST_TIMEOUT", "90")  # pylint: disable=protected-access


def test_a_good_timeout_is_read(monkeypatch):
    monkeypatch.setenv("PF_TEST_TIMEOUT", "12.5")
    assert config._positive_float("PF_TEST_TIMEOUT", "90") == 12.5  # pylint: disable=protected-access
    monkeypatch.delenv("PF_TEST_TIMEOUT")
    assert config._positive_float("PF_TEST_TIMEOUT", "90") == 90  # pylint: disable=protected-access


def test_the_amazon_extra_is_read_from_prices_extra_by_default():
    import os

    assert config.DEFAULT_AMAZON_DIR.parts[-5:] == ("Prices", "data", "extra", "amazon", "parsed")
    # The suite runs isolated: the extra points at an empty folder, so no phone has listings.
    assert config.AMAZON_DIR == Path(os.environ["PHONE_FINDER_AMAZON_DIR"])

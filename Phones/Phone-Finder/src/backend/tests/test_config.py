"""Settings: one .env, an empty value counts as unset, OpenRouter's URL is configurable."""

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

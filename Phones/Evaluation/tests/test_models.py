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

import json

import pytest
from fastapi.testclient import TestClient
from pydantic_ai.messages import TextPart, ToolCallPart

from phonefinder.agent import Assistant
from phonefinder.store import DuckStore
from .test_agent import scripted  # noqa: E402


@pytest.fixture()
def client(monkeypatch):
    monkeypatch.delenv("OPENROUTER_API_KEY", raising=False)
    from app.main import app
    with TestClient(app) as c:
        yield c


def events(resp):
    return [json.loads(l[5:]) for l in resp.text.splitlines() if l.startswith("data:")]


def test_health_and_stub_mode(client):
    assert client.get("/api/health").json()["phones"] > 2000
    assert client.get("/api/chat/info").json() == {"mode": "stub"}
    ev = events(client.post("/api/chat", json={"text": "tell me about the iphone 15"}))
    assert ev[-1]["type"] == "done"


@pytest.mark.parametrize("q", ["weight=abc", "weight=nan", "price=a-b", "page=-5", "sort=bogus", "refresh=zz"])
def test_bad_filters_do_not_crash(client, q):
    assert client.get(f"/api/phones?{q}&items=0").status_code == 200


def test_chat_input_validation(client):
    assert client.post("/api/chat", content="{").status_code == 400
    assert client.post("/api/chat", content="x" * 20_000).status_code == 413
    assert events(client.post("/api/chat", content="[]"))[-1]["type"] == "done"
    with client.websocket_connect("/api/chat/ws") as ws:
        ws.send_text("{")
        assert ws.receive_json()["type"] == "error"
        ws.send_text(json.dumps({"text": "5G"}))
        while ws.receive_json()["type"] != "done":
            pass


def test_llm_mode_keeps_the_session(client):
    from app.main import state
    store = DuckStore(state["cat"], __import__("phonefinder.config", fromlist=["DATA_DIR"]).DATA_DIR)
    slug = store.query("select slug from phones limit 1").rows[0][0]
    seen = []

    def parts(messages):
        seen.append(len(messages))
        return [TextPart("Here."), ToolCallPart("show_picks", {"items": [{"slug": slug, "note": "n"}]})] if len(seen) % 2 else [TextPart("ok")]

    from .test_agent import model_from
    state["assistant"] = Assistant(store, model_from(parts))
    assert client.get("/api/chat/info").json()["mode"] == "llm"
    a = events(client.post("/api/chat", json={"text": "hi", "session": "s1"}))
    b = events(client.post("/api/chat", json={"text": "again", "session": "s1"}))
    assert [e["type"] for e in a if e["type"] in ("picks", "done")] == ["picks", "done"]
    assert b[-1]["type"] == "done"
    assert seen[-1] > seen[0]  # the second turn saw the first turn's messages

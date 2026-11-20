import json

import pytest
from fastapi.testclient import TestClient
from pydantic_ai.messages import TextPart, ToolCallPart

from phonefinder.agent import Assistant
from phonefinder.store import DuckStore


@pytest.fixture()
def client(monkeypatch):
    monkeypatch.delenv("OPENROUTER_API_KEY", raising=False)
    from app.main import app

    with TestClient(app) as c:
        yield c


def events(resp):
    return [json.loads(line[5:]) for line in resp.text.splitlines() if line.startswith("data:")]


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


def test_sessions_are_separate(client):
    from app.main import state
    from phonefinder.config import DATA_DIR

    from .test_agent import model_from

    seen = {}

    def parts(messages):
        who = next(p.content for m in messages for p in m.parts if p.part_kind == "user-prompt")
        seen.setdefault(who, []).append(len(messages))
        return [TextPart("ok")]

    state["assistant"] = Assistant(DuckStore(state["cat"], DATA_DIR), model_from(parts))
    A, B = "a" * 24, "b" * 24
    for text, sid in [("A1", A), ("B1", B), ("A2", A), ("B2", B)]:
        events(client.post("/api/chat", json={"text": text, "session": sid}))
    # Each second turn sees its own first turn (3 messages) and starts from its own first prompt:
    # a shared conversation would have B's turns under the key "A1".
    assert seen["A1"] == [1, 3] and seen["B1"] == [1, 3] and "B2" not in seen and "A2" not in seen
    for text, sid in [("N1", None), ("N2", None), ("S1", "x"), ("S2", "x")]:
        events(client.post("/api/chat", json={"text": text, **({"session": sid} if sid else {})}))
    # no id, or an id too short to be random: every turn stands alone
    assert seen["N1"] == [1] and seen["N2"] == [1] and seen["S1"] == [1] and seen["S2"] == [1]


def test_llm_mode_keeps_the_session(client):
    from app.main import state

    store = DuckStore(state["cat"], __import__("phonefinder.config", fromlist=["DATA_DIR"]).DATA_DIR)
    slug = store.query("select slug from phones limit 1").rows[0][0]
    seen = []

    def parts(messages):
        seen.append(len(messages))
        return (
            [TextPart("Here."), ToolCallPart("show_picks", {"items": [{"slug": slug, "note": "n"}]})]
            if len(seen) % 2
            else [TextPart("ok")]
        )

    from .test_agent import model_from

    state["assistant"] = Assistant(store, model_from(parts))
    assert client.get("/api/chat/info").json()["mode"] == "llm"
    a = events(client.post("/api/chat", json={"text": "hi", "session": "s" * 24}))
    b = events(client.post("/api/chat", json={"text": "again", "session": "s" * 24}))
    assert [e["type"] for e in a if e["type"] in ("picks", "done")] == ["picks", "done"]
    assert b[-1]["type"] == "done"
    assert seen[-1] > seen[0]  # the second turn saw the first turn's messages


@pytest.mark.parametrize(
    "q", ["refresh=inf", "ram=1e999", "storage=-inf", "price=nan-nan", "year=1e999-", "page=99999999999999999999"]
)
def test_non_finite_filters_do_not_crash(client, q):
    assert client.get(f"/api/phones?{q}&items=0").status_code == 200


@pytest.mark.parametrize(
    "body",
    [
        {"text": 5},
        {"text": ["a"]},
        {"answer": 7},
        {"context": "str"},
        {"context": {"lastPicks": 5}},
        {"context": {"lastPicks": [1, 2]}},
        {"session": 5},
    ],
)
def test_malformed_turns_are_refused(client, body):
    assert client.post("/api/chat", json=body).status_code == 422
    with client.websocket_connect("/api/chat/ws") as ws:
        ws.send_text(json.dumps(body))
        assert ws.receive_json()["type"] == "error"
        ws.send_text(json.dumps({"text": "5G"}))  # the socket stays usable
        while ws.receive_json()["type"] != "done":
            pass


def test_odd_but_valid_answers_do_not_crash_the_stub(client):
    for value in (
        '"abc"',
        '["a", "b"]',
        "[null, 1e999]",
        '{"x": 1}',
        "7",
    ):  # raw JSON: 1e999 is not a float json= can send
        ev = events(client.post("/api/chat", content=f'{{"answer": {{"questionId": "budget", "value": {value}}}}}'))
        assert ev[-1]["type"] == "done"
    ev = events(
        client.post(
            "/api/chat",
            json={"answer": {"questionId": "priorities", "value": [["x"], {"a": 1}], "context": {"price": "x"}}},
        )
    )
    assert ev[-1]["type"] == "done"


def test_health_does_not_show_paths(client):
    assert "dataDir" not in client.get("/api/health").json()


def test_overlong_text_is_cut_not_refused(client):
    ev = events(client.post("/api/chat", json={"text": "5G " * 3000}))
    assert ev[-1]["type"] == "done"

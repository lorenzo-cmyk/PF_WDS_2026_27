import json

import pytest
from pydantic_ai.messages import TextPart, ToolCallPart

from phonefinder.agent import Assistant
from phonefinder.store import DuckStore


def events(resp):
    return [json.loads(line[5:]) for line in resp.text.splitlines() if line.startswith("data:")]


def test_health_and_stub_mode(client):
    from app.main import state

    assert client.get("/api/health").json()["phones"] == len(state["cat"].phones)
    assert client.get("/api/chat/info").json() == {"mode": "stub"}
    ev = events(client.post("/api/chat", json={"text": "tell me about the acme one"}))
    assert ev[-1]["type"] == "done"


@pytest.mark.parametrize("q", ["weight=abc", "weight=nan", "price=a-b", "page=-5", "sort=bogus", "refresh=zz"])
def test_bad_filters_do_not_crash(client, q):
    assert client.get(f"/api/phones?{q}&items=0").status_code == 200


def test_chat_stream_is_never_transformed(client):
    # Without no-transform, Next.js's proxy gzips the stream and delivers every event at the end of the turn.
    r = client.post("/api/chat", json={"text": "hello"})
    assert r.headers["content-type"].startswith("text/event-stream")
    assert r.headers["cache-control"] == "no-cache, no-transform"


def test_chat_input_validation(client):
    assert client.post("/api/chat", content="{").status_code == 400
    assert client.post("/api/chat", content="x" * 20_000).status_code == 413
    assert events(client.post("/api/chat", content="[]"))[-1]["type"] == "done"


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


def test_a_crash_in_the_scripted_demo_ends_the_stream_with_an_error_event(client, monkeypatch):
    async def boom(self):
        raise RuntimeError("scripted failure")
        yield  # pylint: disable=unreachable  # makes this an async generator

    monkeypatch.setattr("app.main.Script.run", boom)
    ev = events(client.post("/api/chat", json={"text": "hello"}))
    assert ev[-1]["type"] == "error"


def test_the_datasheet_carries_the_amazon_listings_where_there_are_some(monkeypatch, tmp_path):
    from fastapi.testclient import TestClient

    from app import main

    rows = {
        "products.jsonl": [
            {
                "asin": "B0FQFJRZNZ",
                "url": "https://www.amazon.it/dp/B0FQFJRZNZ",
                "title": "Acme One 256 GB",
                "price": {"amount": 949.0, "currency": "EUR"},
                "scraped_at": "2026-11-24T12:18:12+00:00",
            }
        ],
        "matches.jsonl": [
            {
                "asin": "B0FQFJRZNZ",
                "status": "matched",
                "slug": "acme_one-101",
                "memory": {"ram_gb": 8, "storage_gb": 256},
            }
        ],
    }
    for name, docs in rows.items():
        (tmp_path / name).write_text("\n".join(json.dumps(d) for d in docs) + "\n", encoding="utf-8")
    monkeypatch.delenv("OPENROUTER_API_KEY", raising=False)
    monkeypatch.setattr(main, "AMAZON_DIR", tmp_path)
    with TestClient(main.app) as c:
        sheet = c.get("/api/phones/acme_one-101").json()
    first = sheet["versions"][0]
    assert first["amazon"] == {
        "price": "€949",
        "detail": "1 listing on Amazon.it",
        "listings": [
            {
                "name": "Acme One 256 GB",
                "price": "€949",
                "seen": "24 Nov 2026",
                "href": "https://www.amazon.it/dp/B0FQFJRZNZ",
            }
        ],
    }
    assert first["price"] == "€838" and sheet["price"] == "€838"  # the phone's price is idealo's

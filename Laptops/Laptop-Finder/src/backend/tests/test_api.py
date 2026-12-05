import json

import pytest
from pydantic_ai.messages import TextPart, ToolCallPart

from laptopfinder.agent import Assistant
from laptopfinder.config import DATA_DIR
from laptopfinder.store import DuckStore


def events(resp):
    return [json.loads(line[5:]) for line in resp.text.splitlines() if line.startswith("data:")]


def test_health_and_stub_mode(client):
    assert client.get("/api/health").json() == {"ok": True, "laptops": 11, "skus": 14}
    assert client.get("/api/chat/info").json() == {"mode": "stub"}
    ev = events(client.post("/api/chat", json={"text": "tell me about the Blaze 16 B16"}))
    assert ev[-1]["type"] == "done"


@pytest.mark.parametrize("q", ["weight=abc", "weight=nan", "price=a-b", "page=-5", "sort=bogus", "refresh=zz"])
def test_bad_filters_do_not_crash(client, q):
    assert client.get(f"/api/laptops?{q}&items=0").status_code == 200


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

    store = DuckStore(state["cat"], DATA_DIR)
    slug = store.query("select slug from laptops limit 1").rows[0][0]
    seen = []

    def parts(messages):
        seen.append(len(messages))
        return (
            [
                TextPart("Here."),
                ToolCallPart("show_picks", {"items": [{"slug": slug, "note": "n"}]}),
            ]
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
    "q",
    [
        "refresh=inf",
        "ram=1e999",
        "storage=-inf",
        "price=nan-nan",
        "cpu=1e999",
        "page=99999999999999999999",
    ],
)
def test_non_finite_filters_do_not_crash(client, q):
    assert client.get(f"/api/laptops?{q}&items=0").status_code == 200


@pytest.mark.parametrize("q", ["cpu=7", "cpu=2.9", "cpu=0", "cpu=abc", "gpu=9", "gpu=-1"])
def test_a_class_outside_1_to_4_filters_nothing(client, q):
    """Not "only the laptops whose class is unknown", which is all an impossible threshold would leave."""
    every = client.get("/api/laptops?items=0").json()["total"]
    assert client.get(f"/api/laptops?{q}&items=0").json()["total"] == every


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
            json={
                "answer": {
                    "questionId": "priorities",
                    "value": [["x"], {"a": 1}],
                    "context": {"price": "x"},
                }
            },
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


def test_catalogue_search_and_filters_over_http(client):
    r = client.get("/api/laptops?use=gaming&sort=price&dir=asc").json()
    assert r["total"] == 2 and [i["slug"] for i in r["items"]][0] == "acme-nitro-15-n15-113"
    assert r["items"][0]["price"] == "€899" and r["items"][0]["href"] == "/laptop/acme-nitro-15-n15-113"
    assert client.get("/api/laptops?items=0").json().get("items") is None
    assert client.get("/api/laptops?q=rtx 4050&chip=AMD&os=Windows&f=oled&cpu=3&gpu=2").json()["total"] == 1
    assert client.get("/api/laptops?q=blze").json()["didYouMean"] == {"q": "blaze", "count": 1}


def test_the_datasheet_over_http(client):
    d = client.get("/api/laptops/acme-blaze-16-b16-101").json()
    assert d["reviewUrl"].endswith("P.101.0.html") and d["fullName"] == "Acme Blaze 16 B16" and d["price"] == "€1,499"
    assert d["priceUrl"].startswith("https://www.idealo.it/") and {"match", "candidates", "notices"}.isdisjoint(d)
    assert [v["price"] for v in d["versions"]] == ["€1,199", "€1,499", "€1,549"] and d["versions"][1]["source"] is True
    assert d["versions"][0]["listings"][0]["note"].startswith("Medium")
    assert client.get("/api/laptops/nope").status_code == 404
    assert client.get("/api/laptops/beta-flip-13-f13-7").status_code == 404  # the old slugs are gone


def test_cards_in_the_order_given_and_unknown_slugs_dropped(client):
    r = client.get("/api/cards?slugs=beta-chromebook-14-c14-106,nope,acme-blaze-16-b16-101").json()
    assert [c["slug"] for c in r] == ["beta-chromebook-14-c14-106", "acme-blaze-16-b16-101"]


def test_pictures_are_served_and_cached(client):
    r = client.get("/images/1.jpg")
    assert r.status_code == 200 and r.headers["cache-control"] == "public, max-age=86400"
    assert client.get("/images/17.jpg").status_code == 404  # only the cheapest product's picture is kept

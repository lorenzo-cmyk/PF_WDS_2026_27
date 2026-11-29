"""The API with an assistant behind it (a fake one: no network), and the parts the demo mode never reaches."""

import asyncio
import json
import runpy
import sys

import pytest
from fastapi.testclient import TestClient

from app import main
from laptopfinder.config import DATA_DIR


class FakeAssistant:
    model_name = "fake/model"

    def __init__(self, events=None):
        self.events = events or [
            {"type": "text", "delta": "hi"},
            {"type": "done", "suggestions": []},
        ]
        self.convs = []
        self.delay = 0.0  # seconds before the first event: a model slow to start

    async def run(self, conv, turn):
        self.convs.append(conv)
        await asyncio.sleep(self.delay)
        for e in self.events:
            yield e


@pytest.fixture(scope="module")
def app_with_key():
    """The app started with a key (one start for the module: loading the catalogue takes seconds). Returns the
    client and what the lifespan built, before a fake assistant is swapped in."""
    with pytest.MonkeyPatch.context() as mp:
        mp.setenv("OPENROUTER_API_KEY", "sk-test")
        with TestClient(main.app) as c:
            built = main.state["assistant"]
            info = c.get("/api/chat/info").json()
            yield c, built, info


@pytest.fixture()
def llm(app_with_key):
    c = app_with_key[0]
    fake = FakeAssistant()
    main.state["assistant"] = fake
    main.state["slots"] = asyncio.Semaphore(main.MAX_PARALLEL_TURNS)
    yield c, fake


def sse(resp):
    return [json.loads(x[5:]) for x in resp.text.split("\n\n") if x.startswith("data:")]


def test_a_key_builds_the_llm_assistant_and_the_info_says_so(app_with_key):
    _, built, info = app_with_key
    assert built is not None and info["mode"] == "llm" and info["model"] == built.model_name


def test_the_info_names_the_model_in_use(llm):
    assert llm[0].get("/api/chat/info").json() == {"mode": "llm", "model": "fake/model"}


def test_a_session_keeps_its_conversation_between_turns(llm):
    c, fake = llm
    sid = "s" * 24
    for _ in range(2):
        assert sse(c.post("/api/chat", json={"text": "hi", "session": sid}))[-1]["type"] == "done"
    assert fake.convs[0] is fake.convs[1]


def test_a_short_or_missing_session_id_is_a_throwaway(llm):
    c, fake = llm
    for body in ({"text": "hi"}, {"text": "hi", "session": "abc"}):
        c.post("/api/chat", json=body)
    assert fake.convs[0] is not fake.convs[1]


def test_a_busy_assistant_says_so(llm, monkeypatch):
    c, _ = llm
    main.state["slots"] = asyncio.Semaphore(0)
    real = asyncio.timeout
    monkeypatch.setattr(main.asyncio, "timeout", lambda _s: real(0.01))
    ev = sse(c.post("/api/chat", json={"text": "hi", "session": "b" * 24}))
    assert ev == [{"type": "error", "message": "The assistant is busy. Try again in a moment."}]


def test_the_slot_is_released_after_a_turn(llm):
    c, _ = llm
    c.post("/api/chat", json={"text": "hi", "session": "r" * 24})
    assert main.state["slots"]._value == main.MAX_PARALLEL_TURNS  # pylint: disable=protected-access


def test_the_stream_stops_when_the_client_is_gone(llm, monkeypatch):
    c, fake = llm
    fake.events = [{"type": "text", "delta": str(i)} for i in range(50)] + [{"type": "done"}]

    async def gone(self):
        return True

    monkeypatch.setattr(main.Request, "is_disconnected", gone)
    assert sse(c.post("/api/chat", json={"text": "hi"})) == []


def test_pictures_are_cached_for_a_day_and_a_miss_is_not(llm):
    client = llm[0]
    image = next((DATA_DIR / "images").iterdir())
    hit = client.get("/images/" + image.name)
    assert hit.status_code == 200 and hit.headers["cache-control"] == "public, max-age=86400"
    miss = client.get("/images/definitely-not-there.jpg")
    assert miss.status_code == 404 and "max-age" not in miss.headers.get("cache-control", "")


def test_cards_come_in_the_order_asked_and_skip_unknown_slugs(llm, catalogue):
    client = llm[0]
    a, b = (p.rec["slug"] for p in catalogue.laptops[:2])
    got = client.get("/api/cards", params={"slugs": f"{b},nope,{a}"}).json()
    assert [x["slug"] for x in got] == [b, a]


def test_the_openapi_module_writes_the_schema(monkeypatch, capsys):
    written = {}
    monkeypatch.setattr(
        "pathlib.Path.write_text",
        lambda self, text, encoding=None: written.update({self.name: text}),
    )
    monkeypatch.delitem(sys.modules, "app.openapi", raising=False)  # run it fresh, as `python -m` would
    runpy.run_module("app.openapi", run_name="__main__")
    assert json.loads(written["openapi.json"])["info"]["title"] == "Laptop Finder API"
    assert "wrote" in capsys.readouterr().out


def test_a_conversation_the_server_lost_is_announced(llm):
    """The browser resumes a thread the server no longer has (restart, idle): a notice first, then the answer."""
    c, _ = llm
    ev = sse(c.post("/api/chat", json={"text": "and the cheaper one?", "session": "z" * 24, "resume": True}))
    assert ev[0] == {"type": "notice", "message": main.FORGOTTEN} and ev[-1]["type"] == "done"


def test_a_new_or_known_conversation_has_no_notice(llm):
    c, fake = llm
    fake.events = [{"type": "done"}]
    first = sse(c.post("/api/chat", json={"text": "hi", "session": "k" * 24}))
    fake.convs[0].messages.append("a turn")  # what the real assistant keeps after a turn
    again = sse(c.post("/api/chat", json={"text": "more", "session": "k" * 24, "resume": True}))
    assert first == again == [{"type": "done"}]


class TimedAssistant(FakeAssistant):
    """Like the real assistant: a time limit around the whole turn, which here sends a word and then stalls."""

    async def run(self, conv, turn):
        try:
            async with asyncio.timeout(0.2):
                yield {"type": "text", "delta": "Let me look"}
                await asyncio.sleep(30)
                yield {"type": "done", "suggestions": []}
        except TimeoutError:
            yield {"type": "error", "message": "timed out"}


def test_the_turn_limit_still_cuts_a_turn_off_after_its_first_words(llm, monkeypatch):
    """The limit is set inside the turn and must fire whatever the stream has already sent: the API runs the turn
    in one task (a task per event would let the limit fire on a task already finished)."""
    c, _ = llm
    main.state["assistant"] = TimedAssistant()
    monkeypatch.setattr(main, "KEEPALIVE_S", 0.05)
    ev = sse(c.post("/api/chat", json={"text": "hi", "session": "t" * 24}))
    assert [e["type"] for e in ev] == ["text", "error"]


def test_a_failing_turn_still_ends_the_stream(llm):
    c, fake = llm

    async def boom(conv, turn):
        yield {"type": "text", "delta": "a"}
        raise RuntimeError("boom")

    fake.run = boom
    with pytest.raises(RuntimeError):
        c.post("/api/chat", json={"text": "hi", "session": "b" * 24})


def test_a_slow_turn_keeps_the_connection_alive(llm, monkeypatch):
    """While the model has sent nothing yet, comment lines keep idle-dropping proxies from closing the stream; they
    are not events."""
    c, fake = llm
    fake.delay = 0.12
    monkeypatch.setattr(main, "KEEPALIVE_S", 0.02)
    resp = c.post("/api/chat", json={"text": "hi", "session": "w" * 24})
    assert resp.text.startswith(": keep-alive\n\n") and resp.text.count(": keep-alive") >= 2
    assert [e["type"] for e in sse(resp)] == ["text", "done"]

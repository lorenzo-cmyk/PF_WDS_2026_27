"""Conversations in memory: one per session id, one turn at a time, dropped when idle or too many."""

import asyncio

from app import sessions as S
from app.sessions import Sessions


async def test_a_session_keeps_its_conversation():
    s = Sessions()
    async with s.lock("a" * 20) as first:
        pass
    async with s.lock("a" * 20) as again:
        assert again is first
    async with s.lock("b" * 20) as other:
        assert other is not first


async def test_no_session_id_gives_a_throwaway_conversation():
    s = Sessions()
    async with s.lock(None) as one:
        pass
    async with s.lock(None) as two:
        assert two is not one
    assert not s._items  # pylint: disable=protected-access


async def test_turns_of_one_session_run_one_at_a_time():
    s = Sessions()
    order = []

    async def turn(name):
        async with s.lock("x" * 20):
            order.append(name + " start")
            await asyncio.sleep(0.01)
            order.append(name + " end")

    await asyncio.gather(turn("one"), turn("two"))
    assert order in (
        ["one start", "one end", "two start", "two end"],
        ["two start", "two end", "one start", "one end"],
    )


async def test_idle_sessions_are_dropped(monkeypatch):
    s = Sessions()
    async with s.lock("old" * 8) as old:
        pass
    now = S.time.monotonic()
    monkeypatch.setattr(S.time, "monotonic", lambda: now + S.TTL_S + 1)
    async with s.lock("new" * 8):
        pass
    assert list(s._items) == ["new" * 8]  # pylint: disable=protected-access
    async with s.lock("old" * 8) as again:
        assert again is not old


async def test_a_session_in_use_is_not_swept(monkeypatch):
    s = Sessions()
    async with s.lock("busy" * 6) as busy:
        now = S.time.monotonic()
        monkeypatch.setattr(S.time, "monotonic", lambda: now + S.TTL_S + 1)
        s._sweep()  # pylint: disable=protected-access
        assert "busy" * 6 in s._items  # pylint: disable=protected-access
        assert busy is not None


async def test_the_oldest_idle_session_goes_first_when_there_are_too_many(monkeypatch):
    monkeypatch.setattr(S, "MAX_SESSIONS", 2)
    s = Sessions()
    for i, sid in enumerate(["a" * 20, "b" * 20, "c" * 20]):
        async with s.lock(sid):
            pass
        s._items[sid][2][0] = float(i)  # pylint: disable=protected-access
    async with s.lock("d" * 20):
        pass
    assert "a" * 20 not in s._items  # pylint: disable=protected-access
    assert len(s._items) <= 3  # pylint: disable=protected-access


async def test_sweep_stops_when_every_session_is_busy(monkeypatch):
    monkeypatch.setattr(S, "MAX_SESSIONS", 1)
    s = Sessions()
    async with s.lock("a" * 20):
        async with s.lock("b" * 20):
            s._sweep()  # pylint: disable=protected-access
            assert len(s._items) == 2  # pylint: disable=protected-access


async def test_an_existing_session_builds_no_new_conversation(monkeypatch):
    s = Sessions()
    async with s.lock("a" * 20):
        pass
    built = []
    monkeypatch.setattr(S, "Conversation", lambda: built.append(1))
    async with s.lock("a" * 20):
        pass
    assert not built

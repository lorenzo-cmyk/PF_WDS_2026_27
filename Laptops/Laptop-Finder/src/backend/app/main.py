"""Laptop Finder API: the catalogue, datasheets and the chat stream, from the local dataset."""

from __future__ import annotations

import asyncio
import contextlib
import json
import logging
import math
import re
from contextlib import asynccontextmanager
from typing import Any, AsyncIterator

from fastapi import FastAPI, HTTPException, Request
from fastapi import Query as Q
from fastapi.responses import StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import ValidationError

from laptopfinder import catalogue as C
from laptopfinder import config
from laptopfinder.agent import Assistant
from laptopfinder.config import DATA_DIR
from laptopfinder.store import DuckStore
from laptopfinder.stub import Script
from laptopfinder.turn import Turn

from .schemas import Card, CatalogueResponse, ChatInfo, Datasheet, Health
from .sessions import Sessions

config.require_dataset()

# The assistant's log (one line per turn, errors) goes to the console next to uvicorn's: nothing is written to disk.
# The two packages log under their own names ("laptopfinder.*", "app.*"): both get the handler.
for _name in ("laptopfinder", "app"):
    _log = logging.getLogger(_name)
    if not _log.handlers:
        _h = logging.StreamHandler()
        _h.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s"))
        _log.addHandler(_h)
        _log.setLevel(logging.INFO)
logger = logging.getLogger(__name__)
state: dict[str, Any] = {}
MAX_BODY = 16_000  # bytes per chat request
SESSION_ID = re.compile(r"[A-Za-z0-9-]{20,64}")
MAX_CARDS = 50  # slugs per /api/cards request
MAX_PARALLEL_TURNS = 4  # few users: a small cap is enough
# A comment line on the chat stream while nothing else is sent (the model thinking before its first token): a proxy
# that drops idle connections (Next.js's, after 30 s by default) keeps this one open. The browser ignores it.
KEEPALIVE_S = 10
FORGOTTEN = (
    "I was restarted, or this chat sat idle for too long: I no longer remember the messages above, "
    "so I'm answering this one on its own."
)


@asynccontextmanager
async def lifespan(app: FastAPI):
    state["cat"] = C.load(DATA_DIR)
    state["assistant"] = None
    state["sessions"] = Sessions()
    state["slots"] = asyncio.Semaphore(MAX_PARALLEL_TURNS)
    # With a key (and a model) for the configured provider, or Ollama (which needs none), the assistant is the LLM;
    # else the scripted demo.
    config.check_provider()
    if config.llm_configured():
        state["assistant"] = Assistant(
            DuckStore(state["cat"], DATA_DIR), model_name=config.MODEL, api_key=config.provider_api_key()
        )
        logger.info("chat assistant: LLM %s on %s", config.MODEL, config.PROVIDER)
    else:
        logger.info("chat assistant: scripted demo (no API key for %s, or no model)", config.PROVIDER)
    yield
    logger.info("shutting down")


app = FastAPI(title="Laptop Finder API", lifespan=lifespan)


class Pictures(StaticFiles):
    """The dataset's pictures, cached for a day; the ETag revalidates them after a new scrape."""

    async def get_response(self, path, scope):
        r = await super().get_response(path, scope)
        if r.status_code in (200, 304):
            r.headers["Cache-Control"] = "public, max-age=86400"
        return r


app.mount("/images", Pictures(directory=DATA_DIR / "images"), name="images")


def cat() -> C.Catalogue:
    return state["cat"]


def _int(s: str | None) -> int | None:
    try:
        return int(float(s)) if s else None
    except ValueError, OverflowError:  # "abc", "nan", "inf", "1e999"
        return None


def _class(s: str | None) -> int | None:
    """A processor or graphics class, 1 to 4, or no filter: any other value ("7", "2.9", "abc") filters nothing, since
    "at least 7" would keep only the laptops whose class is unknown (they pass the class filters)."""
    return int(s) if s and s.strip() in ("1", "2", "3", "4") else None


def _float(s: str | None) -> float | None:
    try:
        v = float(s) if s else None
    except ValueError:
        return None
    return v if v is not None and math.isfinite(v) else None


def _turn(data: Any) -> Turn:
    """A chat request is a JSON object (anything else is an empty turn) that must validate as a Turn.
    Raises ValidationError."""
    return Turn.model_validate(data if isinstance(data, dict) else {})


def _list(s: str | None) -> list[str]:
    return [x for x in (s or "").split(",") if x]


@app.get("/api/health", response_model=Health)
def health() -> dict:
    c = cat()
    return {"ok": True, "laptops": len(c.laptops), "skus": sum(len(p.rec["skus"]) for p in c.laptops)}


@app.get("/api/laptops", response_model=CatalogueResponse, response_model_exclude_none=True)
def laptops(
    q: str = "",
    price: str | None = None,
    brand: str | None = None,
    chip: str | None = None,
    use: str | None = None,
    os: str | None = None,
    screen: str | None = None,
    weight: str | None = None,
    battery: str | None = None,
    refresh: str | None = None,
    ram: str | None = None,
    storage: str | None = None,
    cpu: str | None = None,
    gpu: str | None = None,
    f: str | None = None,
    sort: str = C.DEFAULT_SORT,
    # pylint: disable-next=redefined-builtin  # the public query parameter
    dir: str = Q(
        C.DEFAULT_DIR, pattern="^(asc|desc)$"
    ),  # pylint: disable=redefined-builtin  # the public query parameter
    page: int = 1,
    items: int = 1,
) -> dict[str, Any]:
    """Catalogue search: filters, sort, 24 per page, facet counts and histograms."""
    query = C.Query(
        q=q,
        price=C.parse_range(price),
        brand=_list(brand),
        vendor=_list(chip),
        use=_list(use),
        os=_list(os),
        screen=C.parse_range(screen),
        weight=_float(weight),
        battery=C.parse_range(battery),
        refresh=_int(refresh),
        ram=_int(ram),
        storage=_int(storage),
        cpu=_class(cpu),
        gpu=_class(gpu),
        features=_list(f),
        sort=sort if sort in C.SORTS else C.DEFAULT_SORT,
        dir=dir,
        page=page,
    )
    return C.search(cat(), query, with_items=bool(items))


@app.get("/api/laptops/{slug}", response_model=Datasheet, response_model_exclude_none=True)
def laptop(slug: str) -> dict[str, Any]:
    lp = cat().by_slug.get(slug)
    if not lp:
        logger.debug("unknown laptop slug requested")
        raise HTTPException(404, "We couldn't find that laptop")
    return C.datasheet(cat(), lp)


@app.get("/api/cards", response_model=list[Card], response_model_exclude_none=True)
def cards(slugs: str) -> list[dict]:
    """Card props for laptops named by slug, in the order given (the chat's picks)."""
    out = []
    for s in _list(slugs)[:MAX_CARDS]:
        lp = cat().by_slug.get(s)
        if lp:
            out.append(lp.card)
    return out


@app.get("/api/chat/info", response_model=ChatInfo, response_model_exclude_none=True)
def chat_info() -> dict:
    """Which assistant answers: "stub" (scripted demo) or "llm" (and which model)."""
    a = state.get("assistant")
    return {"mode": "llm", "model": a.model_name} if a else {"mode": "stub"}


async def turn_events(turn: Turn) -> AsyncIterator[dict]:
    """One chat turn as events, from the LLM assistant when there is one, else the scripted stub."""
    assistant: Assistant | None = state["assistant"]
    if assistant is None:
        try:
            async for ev in Script(cat(), turn.model_dump()).run():
                yield ev
        except Exception:  # pylint: disable=broad-exception-caught  # never leave the stream without an ending
            logger.exception("scripted turn failed")
            yield {"type": "error", "message": "Something went wrong. Try again."}
        return
    # A conversation belongs to the random id the browser made for it. No usable id (missing, or too
    # short to be random): the turn stands alone and nothing is kept, so strangers never share one.
    sid = turn.session or ""
    sessions: Sessions = state["sessions"]
    async with sessions.lock(sid if SESSION_ID.fullmatch(sid) else None) as conv:
        try:
            async with asyncio.timeout(5):
                await state["slots"].acquire()
        except TimeoutError:
            logger.warning("chat turn refused: all %d turn slots busy", MAX_PARALLEL_TURNS)
            yield {"type": "error", "message": "The assistant is busy. Try again in a moment."}
            return
        try:
            # The browser still shows earlier turns the server no longer has (a restart, or 2 h idle): say so.
            if turn.resume and not conv.messages:
                yield {"type": "notice", "message": FORGOTTEN}
            async for ev in assistant.run(conv, turn):
                yield ev
        finally:
            state["slots"].release()


@app.post("/api/chat")
async def chat_sse(request: Request) -> StreamingResponse:
    """The chat stream over HTTP: Server-Sent Events, one structured message per event."""
    raw = await request.body()
    if len(raw) > MAX_BODY:
        logger.warning("chat request refused: %d bytes is over the %d limit", len(raw), MAX_BODY)
        raise HTTPException(413, "The request is too large")
    try:
        data = json.loads(raw)
    except ValueError:
        logger.warning("chat request refused: not JSON")
        raise HTTPException(400, "The request must be JSON") from None
    try:
        turn = _turn(data)
    except ValidationError as e:
        logger.warning("chat request refused: %d invalid fields", e.error_count())  # never the body
        raise HTTPException(422, "The request is not valid") from None

    async def gen():
        # The whole turn runs in one task, which hands its events over a queue. One task matters: the turn's
        # time limit (`asyncio.timeout`) cancels the task that entered it, so stepping the generator from a new
        # task per event would let the limit fire on a task long finished, and a turn would never be cut off.
        queue: asyncio.Queue = asyncio.Queue()
        end = object()

        async def produce():
            try:
                async for ev in turn_events(turn):
                    await queue.put(ev)
            except Exception:
                logger.exception("chat stream failed")
                raise
            finally:
                queue.put_nowait(end)

        producer = asyncio.create_task(produce())
        try:
            while True:
                try:
                    ev = await asyncio.wait_for(queue.get(), timeout=KEEPALIVE_S)
                except TimeoutError:
                    ev = None
                if await request.is_disconnected():
                    break
                if ev is None:
                    yield ": keep-alive\n\n"
                elif ev is end:
                    break
                else:
                    yield f"data: {json.dumps(ev, ensure_ascii=False)}\n\n"
        finally:
            # A client gone mid-turn: stop the turn (and its model request) instead of leaving it running.
            if not producer.done():
                producer.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await producer

    # no-transform: a proxy must pass the stream on as it is. Next.js's server otherwise gzips it for any browser
    # (they all accept gzip) and holds every event back until the turn ends.
    headers = {"Cache-Control": "no-cache, no-transform", "X-Accel-Buffering": "no"}
    return StreamingResponse(gen(), media_type="text/event-stream", headers=headers)

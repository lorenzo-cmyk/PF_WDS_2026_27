"""Phone Finder API: the catalogue, datasheets and the chat stream, from the local dataset."""
from __future__ import annotations

import asyncio
import json
import math
import os
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any, AsyncIterator

from fastapi import FastAPI, HTTPException, Query as Q, Request, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse
from fastapi.staticfiles import StaticFiles

from phonefinder import catalogue as C
from phonefinder import config
from phonefinder.agent import Assistant
from phonefinder.config import CORS_ORIGINS, DATA_DIR
from phonefinder.stub import Script
from phonefinder.store import DuckStore

from .sessions import Sessions

try:  # an untracked .env next to src/backend holds OPENROUTER_API_KEY and PHONE_FINDER_MODEL
    from dotenv import load_dotenv
    load_dotenv(Path(__file__).resolve().parents[1] / ".env")
except ImportError:
    pass

config.require_dataset()
state: dict[str, Any] = {}
MAX_BODY = 16_000       # bytes per chat request
MAX_TEXT = 2_000        # characters per user message
MAX_PARALLEL_TURNS = 4  # few users: a small cap is enough


@asynccontextmanager
async def lifespan(app: FastAPI):
    state["cat"] = C.load(DATA_DIR)
    state["assistant"] = None
    state["sessions"] = Sessions()
    state["slots"] = asyncio.Semaphore(MAX_PARALLEL_TURNS)
    # With an OpenRouter key the assistant is the LLM; without one, the scripted demo answers.
    if os.environ.get("OPENROUTER_API_KEY"):
        config.OPENROUTER_API_KEY = os.environ["OPENROUTER_API_KEY"]
        config.MODEL = os.environ.get("PHONE_FINDER_MODEL", config.MODEL)
        state["assistant"] = Assistant(DuckStore(state["cat"], DATA_DIR), model_name=config.MODEL, api_key=config.OPENROUTER_API_KEY)
    yield


app = FastAPI(title="Phone Finder API", lifespan=lifespan)
app.add_middleware(CORSMiddleware, allow_origins=CORS_ORIGINS, allow_methods=["*"], allow_headers=["*"])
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
    except ValueError:
        return None


def _float(s: str | None) -> float | None:
    try:
        v = float(s) if s else None
    except ValueError:
        return None
    return v if v is not None and math.isfinite(v) else None


def _body(data: Any) -> dict:
    """A chat request must be a JSON object; anything else is treated as an empty turn."""
    return data if isinstance(data, dict) else {}


def _list(s: str | None) -> list[str]:
    return [x for x in (s or "").split(",") if x]


@app.get("/api/health")
def health() -> dict:
    c = cat()
    return {"ok": True, "phones": len(c.phones), "combos": len(c.combos), "dataDir": str(DATA_DIR)}


@app.get("/api/phones")
def phones(
    q: str = "", price: str | None = None, brand: str | None = None, year: str | None = None,
    screen: str | None = None, weight: str | None = None, battery: str | None = None,
    refresh: str | None = None, ram: str | None = None, storage: str | None = None,
    f: str | None = None, sort: str = "released", dir: str = Q("desc", pattern="^(asc|desc)$"),
    page: int = 1, items: int = 1,
) -> dict[str, Any]:
    """Catalogue search: filters, sort, 24 per page, facet counts and histograms."""
    query = C.Query(
        q=q, price=C.parse_range(price), brand=_list(brand), year=C.parse_range(year),
        screen=C.parse_range(screen), weight=_float(weight),
        battery=C.parse_range(battery), refresh=_int(refresh), ram=_int(ram), storage=_int(storage),
        features=_list(f), sort=sort if sort in C.SORTS else "released", dir=dir, page=page,
    )
    return C.search(cat(), query, with_items=bool(items))


@app.get("/api/phones/{slug}")
def phone(slug: str) -> dict[str, Any]:
    ph = cat().by_slug.get(slug)
    if not ph:
        raise HTTPException(404, "We couldn't find that phone")
    return C.datasheet(cat(), ph)


@app.get("/api/cards")
def cards(slugs: str) -> list[dict]:
    """Card props for phones named by slug, in the order given (the chat's picks)."""
    out = []
    for s in _list(slugs):
        ph = cat().by_slug.get(s)
        if ph:
            out.append(ph.card)
    return out


@app.get("/api/chat/info")
def chat_info() -> dict:
    """Which assistant answers: "stub" (scripted demo) or "llm" (and which model)."""
    a = state.get("assistant")
    return {"mode": "llm", "model": a.model_name} if a else {"mode": "stub"}


async def turn_events(body: dict) -> AsyncIterator[dict]:
    """One chat turn as events, from the LLM assistant when there is one, else the scripted stub."""
    text = body.get("text")
    if isinstance(text, str) and len(text) > MAX_TEXT:
        body = {**body, "text": text[:MAX_TEXT]}
    assistant: Assistant | None = state["assistant"]
    if assistant is None:
        async for ev in Script(cat(), body).run():
            yield ev
        return
    sid = str(body.get("session") or "")[:64] or "anonymous"
    sessions: Sessions = state["sessions"]
    async with sessions.lock(sid) as conv:
        try:
            async with asyncio.timeout(5):
                await state["slots"].acquire()
        except TimeoutError:
            yield {"type": "error", "message": "The assistant is busy. Try again in a moment."}
            return
        try:
            async for ev in assistant.run(conv, body):
                yield ev
        finally:
            state["slots"].release()


@app.post("/api/chat")
async def chat_sse(request: Request) -> StreamingResponse:
    """The chat stream over HTTP: Server-Sent Events, one structured message per event."""
    raw = await request.body()
    if len(raw) > MAX_BODY:
        raise HTTPException(413, "The request is too large")
    try:
        body = _body(json.loads(raw))
    except ValueError:
        raise HTTPException(400, "The request must be JSON")

    async def gen():
        async for ev in turn_events(body):
            if await request.is_disconnected():
                break
            yield f"data: {json.dumps(ev, ensure_ascii=False)}\n\n"

    return StreamingResponse(gen(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


@app.websocket("/api/chat/ws")
async def chat_ws(ws: WebSocket) -> None:
    """The same stream over a WebSocket: send one request per turn, receive events until 'done'."""
    await ws.accept()
    try:
        while True:
            raw = await ws.receive_text()
            try:
                if len(raw) > MAX_BODY:
                    raise ValueError
                body = _body(json.loads(raw))
            except ValueError:
                await ws.send_text(json.dumps({"type": "error", "message": "The request must be JSON"}))
                continue
            async for ev in turn_events(body):
                await ws.send_text(json.dumps(ev, ensure_ascii=False))
    except WebSocketDisconnect:
        pass

"""Phone Finder API: the catalogue, datasheets and the chat stream, from the local dataset."""
from __future__ import annotations

import json
import math
from contextlib import asynccontextmanager
from typing import Any

from fastapi import FastAPI, HTTPException, Query as Q, Request, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse
from fastapi.staticfiles import StaticFiles

from . import catalogue as C
from .chat import MODE, Script
from .config import CORS_ORIGINS, DATA_DIR

state: dict[str, C.Catalogue] = {}


@asynccontextmanager
async def lifespan(app: FastAPI):
    state["cat"] = C.load(DATA_DIR)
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
    """Which assistant answers: "stub" (scripted demo) or the real one."""
    return {"mode": MODE}


@app.post("/api/chat")
async def chat_sse(request: Request) -> StreamingResponse:
    """The chat stream over HTTP: Server-Sent Events, one structured message per event."""
    try:
        body = _body(await request.json())
    except ValueError:
        raise HTTPException(400, "The request must be JSON")

    async def gen():
        async for ev in Script(cat(), body).run():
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
            try:
                body = _body(json.loads(await ws.receive_text()))
            except ValueError:
                await ws.send_text(json.dumps({"type": "error", "message": "The request must be JSON"}))
                continue
            async for ev in Script(cat(), body).run():
                await ws.send_text(json.dumps(ev, ensure_ascii=False))
    except WebSocketDisconnect:
        pass

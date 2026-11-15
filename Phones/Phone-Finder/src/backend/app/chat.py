"""Chat endpoint stub: a scripted assistant that streams structured events.

The real chatbot is not chosen yet. This stub follows the same protocol it will use, so the
UI can be built and tested end to end. Its replies are scripted, but every phone, number and
count in them is read from the catalogue.

Request (one per user turn):
    {"text": "...", "answer": {"questionId", "value", "context"}, "context": {"slug", "lastPicks"}}

Events streamed back, one JSON object each (SSE `data:` lines or WebSocket text frames):
    {"type": "typing"}
    {"type": "text", "delta": "..."}                        appended to the assistant's message
    {"type": "picks", "items": [{"slug", "note"}], "more": {"count", "href"}}
    {"type": "question", "id", "kind": "range"|"choice", "question", "range"?, "options"?, "multiple"?, "context"}
    {"type": "compare", "phones": [...], "rows": [...], "note"?}
    {"type": "error", "message"}
    {"type": "done", "suggestions": [...]}
"""
from __future__ import annotations

import asyncio
import re
from typing import Any, AsyncIterator
from urllib.parse import urlencode

from . import format as fmt
from .catalogue import SCALES, Catalogue, Phone, Query, search

# What answers the chat: "stub" until the real assistant is plugged in. The UI says so.
MODE = "stub"

PRIORITIES = [
    {"value": "battery", "label": "Long battery", "hint": "5,000 mAh or more"},
    {"value": "small", "label": "Small screen", "hint": '6.3" or smaller'},
    {"value": "light", "label": "Light", "hint": "185 g or less"},
    {"value": "5g", "label": "5G", "hint": "Works on 5G networks"},
    {"value": "ip68", "label": "Water resistant", "hint": "IP68 or better: dust tight, survives immersion"},
]


def _eur(x: float) -> str:
    return fmt.eur(x)


def budget_words(lo: float | None, hi: float | None) -> str:
    if lo is None and hi is None:
        return "at any price"
    if lo is None:
        return f"up to {_eur(hi)}"
    if hi is None:
        return f"from {_eur(lo)} up"
    return f"between {_eur(lo)} and {_eur(hi)}"


def note(ph: Phone, extra: str | None = None) -> str:
    """A one-line, checkable reason built from the record."""
    f = ph.facts
    parts = []
    if f["screen"]:
        parts.append(f'{fmt.num(f["screen"])}"')
    if f["weight"]:
        parts.append(f"{fmt.num(f['weight'])} g")
    if f["battery"]:
        parts.append(f"{fmt.num(f['battery'])} mAh")
    if extra:
        parts.append(extra)
    return ", ".join(parts) or "Not listed"


def query_href(q: Query) -> str:
    """The catalogue URL that applies the same filters (same parameters as the frontend)."""
    p: dict[str, str] = {}

    def rng(r):
        lo, hi = r
        return f"{'' if lo is None else fmt.num(lo).replace(',', '')}-{'' if hi is None else fmt.num(hi).replace(',', '')}"

    if q.price != (None, None):
        p["price"] = rng(q.price)
    if q.screen != (None, None):
        p["screen"] = rng(q.screen)
    if q.battery != (None, None):
        p["battery"] = rng(q.battery)
    if q.weight is not None:
        p["weight"] = fmt.num(q.weight).replace(",", "")
    if q.features:
        p["f"] = ",".join(q.features)
    if q.sort != "released" or q.dir != "desc":
        p["sort"], p["dir"] = q.sort, q.dir
    return "/" + ("?" + urlencode(p) if p else "")


class Script:
    def __init__(self, cat: Catalogue, req: dict):
        self.cat = cat
        self.req = req
        self.ctx = req.get("context") or {}

    async def run(self) -> AsyncIterator[dict]:
        yield {"type": "typing"}
        await asyncio.sleep(0.5)
        ans = self.req.get("answer")
        text = (self.req.get("text") or "").strip()
        if ans:
            async for e in self.on_answer(ans):
                yield e
            return
        low = text.lower()
        if low == "/error":  # test command: shows the UI's error state
            await asyncio.sleep(0.3)
            yield {"type": "error", "message": "Couldn't reach the assistant. Search and filters still work."}
            return
        if "help me choose" in low:
            async for e in self.say("Let's narrow it down, one question at a time. First, your budget."):
                yield e
            yield self.budget_question("help")
            yield {"type": "done", "suggestions": []}
            return
        if "battery" in low and "budget" in low:
            async for e in self.say("I'll find the biggest batteries in your price range. What's your budget?"):
                yield e
            yield self.budget_question("battery")
            yield {"type": "done", "suggestions": []}
            return
        if "compare" in low or " vs " in f" {low} ":
            async for e in self.compare(low):
                yield e
            return
        m = re.search(r"tell me about (?:the )?(.+)", low)
        if m or (self.ctx.get("slug") and "about" in low):
            ph = self.find_one(m.group(1) if m else "") or self.cat.by_slug.get(self.ctx.get("slug") or "")
            if ph:
                async for e in self.describe(ph):
                    yield e
                return
        async for e in self.free(low):
            yield e

    # -- pieces

    async def say(self, text: str) -> AsyncIterator[dict]:
        words = re.findall(r"\S+\s*", text)
        for i in range(0, len(words), 3):
            yield {"type": "text", "delta": "".join(words[i:i + 3])}
            await asyncio.sleep(0.04)

    def budget_question(self, flow: str) -> dict:
        return {
            "type": "question", "id": "budget", "kind": "range",
            "question": "What's your budget?",
            "range": {"field": "price", "value": [200, 500]},  # a starting position, moved by the user
            "context": {"flow": flow},
        }

    def pick(self, q: Query, n: int = 3) -> tuple[list[Phone], int]:
        res = search(self.cat, Query(**{**q.__dict__, "page": 1}))
        return [self.cat.by_slug[i["slug"]] for i in res["items"][:n]], res["total"]

    async def suggest(self, q: Query, intro: str, extra=None, empty: str | None = None) -> AsyncIterator[dict]:
        phones, total = self.pick(q)
        if not phones:
            async for e in self.say(empty or "No phone in the catalogue matches all of that. Try a wider budget or fewer priorities."):
                yield e
            yield {"type": "done", "suggestions": ["Help me choose", "Best battery for my budget"]}
            return
        count = "One phone fits" if total == 1 else f"{total:,} phones fit"
        async for e in self.say(f"{count}: {intro}" + (" Here are the first three." if total > 3 else "")):
            yield e
        ev: dict[str, Any] = {"type": "picks", "items": [{"slug": p.rec["slug"], "note": note(p, extra(p) if extra else None)} for p in phones]}
        if total > len(phones):
            ev["more"] = {"count": total, "href": query_href(q)}
        yield ev
        sugg = ["Show cheaper ones", "Best battery for my budget"]
        if len(phones) >= 2:
            sugg.insert(0, "Compare the first two")
        yield {"type": "done", "suggestions": sugg}

    async def on_answer(self, ans: dict) -> AsyncIterator[dict]:
        qid, value, ctx = ans.get("questionId"), ans.get("value"), ans.get("context") or {}
        if qid == "budget":
            lo, hi = (list(value or []) + [None, None])[:2]
            lo = None if lo is None or lo <= 0 else lo
            hi = None if hi is None or hi >= SCALES["price"][-1] else hi
            if ctx.get("flow") == "battery":
                q = Query(price=(lo, hi), sort="battery", dir="desc")
                async for e in self.suggest(q, f"the biggest batteries {budget_words(lo, hi)}, largest first."):
                    yield e
                return
            async for e in self.say("And what matters most? Pick any that apply."):
                yield e
            yield {"type": "question", "id": "priorities", "kind": "choice", "multiple": True,
                   "question": "What matters most?", "options": PRIORITIES,
                   "context": {"flow": "help", "price": [lo, hi]}}
            yield {"type": "done", "suggestions": []}
            return
        if qid == "priorities":
            lo, hi = (ctx.get("price") or [None, None])
            chosen = value if isinstance(value, list) else [value]
            q = Query(price=(lo, hi))
            said = [budget_words(lo, hi)]
            for c in chosen:
                if c == "battery":
                    q.battery = (5000, None); said.append("5,000 mAh or more")
                elif c == "small":
                    q.screen = (None, 6.3); said.append('6.3" or smaller')
                elif c == "light":
                    q.weight = 185; said.append("185 g or less")
                elif c in ("5g", "ip68"):
                    q.features.append(c); said.append("5G" if c == "5g" else "IP68 or better")
            async for e in self.suggest(q, "all are " + ", ".join(said) + ". These are the newest."):
                yield e
            return
        async for e in self.say("Thanks. I'm a scripted demo for now, so I can't use that answer yet."):
            yield e
        yield {"type": "done", "suggestions": ["Help me choose"]}

    def find_one(self, text: str) -> Phone | None:
        found = self.find_named(text)
        return found[0] if found else None

    def find_named(self, text: str) -> list[Phone]:
        """Phones whose full or model name appears in the text, longest names first."""
        text = f" {text.lower()} "
        hits: list[tuple[int, Phone]] = []
        for ph in self.cat.phones:
            for name in (ph.rec["name"].lower(), fmt.model_name(ph.rec).lower()):
                if len(name) >= 4 and f" {name} " in text.replace("?", " ").replace(",", " ").replace(".", " "):
                    hits.append((len(name), ph))
                    break
        hits.sort(key=lambda h: -h[0])
        out: list[Phone] = []
        used: list[str] = []
        for _, ph in hits:
            nm = fmt.model_name(ph.rec).lower()
            if any(nm in u for u in used):
                continue
            used.append(nm)
            out.append(ph)
        return out

    async def compare(self, low: str) -> AsyncIterator[dict]:
        phones = self.find_named(low)[:3]
        if len(phones) < 2:
            phones = [self.cat.by_slug[s] for s in (self.ctx.get("lastPicks") or []) if s in self.cat.by_slug][:2]
        if len(phones) < 2:
            async for e in self.say("Which phones? Name two or three, for example \"Compare the Pixel 9a and the iPhone 16e\"."):
                yield e
            yield {"type": "done", "suggestions": [s for s in ["Compare the Pixel 9a and the iPhone 16e"] if self.find_named(s.lower())]}
            return
        names = " and the ".join(f"{p.rec['name']}" for p in phones)
        async for e in self.say(f"Here are the {names} side by side, from our datasheets. Where one value is clearly better, it's marked."):
            yield e
        yield compare_event(phones)
        yield {"type": "done", "suggestions": ["Show cheaper ones", "Help me choose"]}

    async def describe(self, ph: Phone) -> AsyncIterator[dict]:
        c, f = ph.card, ph.facts
        bits = []
        s = c["specs"]
        if s.get("screen"):
            bits.append(f"a {s['screen']['value']} screen")
        if s.get("battery"):
            bits.append(f"a {s['battery']['value']} battery")
        if f["weight"]:
            bits.append(f"weighs {fmt.num(f['weight'])} g")
        when = f"Released {c['released']}" if c.get("released") else (f"Announced {c['announced']}" if c.get("announced") else "Its date is not listed")
        price = f" Its approximate price is {c['price']}." if c.get("price") else " Its € price is not listed."
        body = f"The {ph.rec['name']} has " + (", ".join(bits[:-1]) + " and " + bits[-1] if len(bits) > 1 else (bits[0] if bits else "few values listed")) + f". {when}.{price}"
        async for e in self.say(body):
            yield e
        yield {"type": "picks", "items": [{"slug": ph.rec["slug"], "note": note(ph)}]}
        yield {"type": "done", "suggestions": ["Show cheaper ones", "Best battery for my budget"]}

    async def free(self, low: str) -> AsyncIterator[dict]:
        q = Query()
        said = []
        m = re.search(r"(?:under|below|less than|up to)\s*€?\s*(\d[\d,]*)", low)
        if m:
            hi = float(m.group(1).replace(",", ""))
            q.price = (None, hi)
            said.append(f"under {_eur(hi)}")
        if "cheaper" in low:
            last = [self.cat.by_slug[s] for s in (self.ctx.get("lastPicks") or []) if s in self.cat.by_slug]
            prices = [p.facts["price"] for p in last if p.facts["price"]]
            if prices:
                q.price = (None, min(prices) - 1)
                said.append(f"under {_eur(min(prices))}")
            else:
                q.sort, q.dir = "price", "asc"
                said.append("cheapest first")
        if "battery" in low:
            q.sort, q.dir = "battery", "desc"
            said.append("biggest battery first")
        if re.search(r"\b(small|smaller|compact)\b", low):
            q.screen = (None, 6.3)
            said.append('6.3" or smaller')
        if re.search(r"\b(light|lighter)\b", low):
            q.weight = 185
            said.append("185 g or less")
        if "5g" in low:
            q.features.append("5g"); said.append("5G")
        if not said:
            async for e in self.say("I'm a scripted demo for now and understand only a few requests. "
                                    "Try a starter, or ask for phones under a price, with a big battery, small or light."):
                yield e
            yield {"type": "done", "suggestions": ["Help me choose", "Under €300", "Best battery for my budget"]}
            return
        async for e in self.suggest(q, ", ".join(said) + "."):
            yield e


def compare_event(phones: list[Phone]) -> dict:
    def val(p: Phone, key: str):
        c, f, s = p.card, p.facts, p.card["specs"]
        if key == "Price":
            return c.get("price"), f["price"]
        if key == "Screen":
            return (s.get("screen") or {}).get("value"), None
        if key == "Refresh":
            return (f"{fmt.num(f['refresh'])} Hz" if f["refresh"] else None), None
        if key == "Weight":
            return (f"{fmt.num(f['weight'])} g" if f["weight"] else None), f["weight"]
        if key == "Battery":
            return (f"{fmt.num(f['battery'])} mAh" if f["battery"] else None), f["battery"]
        if key == "Wired charging":
            return (f"{fmt.num(f['charging'])} W" if f["charging"] else None), None
        if key == "Chipset":
            return (s.get("soc") or {}).get("value"), None
        if key == "RAM":
            return p.cells.get("ram"), f["ram"]
        if key == "Storage":
            return p.cells.get("storage"), f["storage"]
        if key == "Rear camera":
            return s.get("rearCamera"), None
        if key == "Front camera":
            return s.get("frontCamera"), None
        if key == "Date":
            return ("Released " + c["released"]) if c.get("released") else (("Announced " + c["announced"]) if c.get("announced") else None), None
        return None, None

    better = {"Price": "low", "Weight": "low", "Battery": "high", "RAM": "high", "Storage": "high"}
    rows = []
    for key in ["Price", "Screen", "Refresh", "Weight", "Battery", "Wired charging", "Chipset", "RAM", "Storage",
                "Rear camera", "Front camera", "Date"]:
        vals = [val(p, key) for p in phones]
        row: dict[str, Any] = {"label": key, "values": [v[0] for v in vals]}
        if key in better:
            row["raw"] = [v[1] for v in vals]
            row["better"] = better[key]
        rows.append(row)
    return {
        "type": "compare",
        "phones": [{"slug": p.rec["slug"], "brand": p.card["brand"], "name": p.card["name"], "image": p.card.get("image"),
                    "href": p.card["href"]} for p in phones],
        "rows": rows,
        "note": "Prices are approximate. RAM and storage are the largest configuration.",
    }

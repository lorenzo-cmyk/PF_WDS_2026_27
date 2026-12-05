"""The scripted demo assistant: answers the chat, with the same events as the LLM assistant,
when the LLM assistant is not configured (no key or no model for the provider, `config.llm_configured`). Its
replies are scripted, but every laptop, number and count in them is read from the catalogue.

Request (one per user turn):
    {"text": "...", "answer": {"questionId", "value", "context"}, "context": {"slug", "lastPicks"}}

Events streamed back, one JSON object each (SSE `data:` lines):
    {"type": "typing"}
    {"type": "text", "delta": "..."}                        appended to the assistant's message
    {"type": "picks", "items": [{"slug", "note", "version"?: {"label", "price", "amount"}}], "more": {"count", "href"}}
    {"type": "question", "id", "kind": "range"|"choice", "question", "range"?, "options"?, "multiple"?, "context"}
    {"type": "compare", "laptops": [{..., "version"?}], "rows": [...], "note"?}
    {"type": "done", "suggestions": [...]}
"""

from __future__ import annotations

import asyncio
import logging
import math
import re
from typing import Any, AsyncIterator

from . import format as fmt
from .catalogue import SCALES, Catalogue, Laptop, Query, search
from .components import compare_event, query_href

logger = logging.getLogger(__name__)


def _num(x) -> float | None:
    """A number from the client, or None: strings, booleans and non-finite values are not numbers."""
    return float(x) if isinstance(x, (int, float)) and not isinstance(x, bool) and math.isfinite(x) else None


PRIORITIES = [
    {"value": "battery", "label": "Long battery", "hint": "70 Wh or more"},
    {"value": "light", "label": "Light", "hint": "1.4 kg or less"},
    {"value": "gaming", "label": "Gaming", "hint": "Mid or high-end dedicated graphics"},
    {"value": "ram", "label": "Plenty of RAM", "hint": "16 GB or more"},
    {"value": "oled", "label": "OLED screen", "hint": "An OLED panel"},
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


def note(ph: Laptop, extra: str | None = None) -> str:
    """A one-line, checkable reason built from the record."""
    f = ph.facts
    parts = []
    if f["screen"]:
        parts.append(f'{fmt.num(f["screen"])}"')
    if f["weight"]:
        parts.append(f"{fmt.num(f['weight'])} kg")
    if f["ram"]:
        parts.append(f"{fmt.gb_text(f['ram'])} RAM")
    if f["battery"]:
        parts.append(f"{fmt.num(f['battery'])} Wh")
    if extra:
        parts.append(extra)
    return ", ".join(parts) or "Not listed"


class Script:
    def __init__(self, cat: Catalogue, req: dict):
        self.cat = cat
        self.req = req
        self.ctx = req.get("context") or {}

    async def run(self) -> AsyncIterator[dict]:
        logger.debug("scripted turn (answer=%s)", bool(self.req.get("answer")))
        yield {"type": "typing"}
        await asyncio.sleep(0.5)
        ans = self.req.get("answer")
        text = (self.req.get("text") or "").strip()
        if ans:
            async for e in self.on_answer(ans):
                yield e
            return
        low = text.lower()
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
            yield {"type": "text", "delta": "".join(words[i : i + 3])}
            await asyncio.sleep(0.04)

    def budget_question(self, flow: str) -> dict:
        return {
            "type": "question",
            "id": "budget",
            "kind": "range",
            "question": "What's your budget?",
            "range": {
                "field": "price",
                "value": [600, 1200],
            },  # a starting position, moved by the user
            "context": {"flow": flow},
        }

    def pick(self, q: Query, n: int = 3) -> tuple[list[Laptop], int]:
        res = search(self.cat, Query(**{**q.__dict__, "page": 1}))
        return [self.cat.by_slug[i["slug"]] for i in res["items"][:n]], res["total"]

    async def suggest(self, q: Query, intro: str, extra=None, empty: str | None = None) -> AsyncIterator[dict]:
        laptops, total = self.pick(q)
        if not laptops:
            async for e in self.say(
                empty or "No laptop in the catalogue matches all of that. Try a wider budget or fewer priorities."
            ):
                yield e
            yield {"type": "done", "suggestions": ["Help me choose", "Best battery for my budget"]}
            return
        count = "One laptop fits" if total == 1 else f"{total:,} laptops fit"
        async for e in self.say(f"{count}: {intro}" + (" Here are the first three." if total > 3 else "")):
            yield e
        ev: dict[str, Any] = {
            "type": "picks",
            "items": [{"slug": p.rec["slug"], "note": note(p, extra(p) if extra else None)} for p in laptops],
        }
        if total > len(laptops):
            ev["more"] = {"count": total, "href": query_href(q)}
        yield ev
        sugg = ["Show cheaper ones", "Best battery for my budget"]
        if len(laptops) >= 2:
            sugg.insert(0, "Compare the first two")
        yield {"type": "done", "suggestions": sugg}

    async def on_answer(self, ans: dict) -> AsyncIterator[dict]:
        qid, value, ctx = ans.get("questionId"), ans.get("value"), ans.get("context") or {}
        if qid == "budget":
            lo, hi = ([_num(x) for x in value[:2]] + [None, None])[:2] if isinstance(value, list) else (None, None)
            lo = None if lo is None or lo <= 0 else lo
            hi = None if hi is None or hi >= SCALES["price"][-1] else hi
            if ctx.get("flow") == "battery":
                q = Query(price=(lo, hi), sort="battery", dir="desc")
                async for e in self.suggest(q, f"the biggest batteries {budget_words(lo, hi)}, largest first."):
                    yield e
                return
            async for e in self.say("And what matters most? Pick any that apply."):
                yield e
            yield {
                "type": "question",
                "id": "priorities",
                "kind": "choice",
                "multiple": True,
                "question": "What matters most?",
                "options": PRIORITIES,
                "context": {"flow": "help", "price": [lo, hi]},
            }
            yield {"type": "done", "suggestions": []}
            return
        if qid == "priorities":
            price = ctx.get("price")
            lo, hi = [_num(x) for x in price] if isinstance(price, list) and len(price) == 2 else (None, None)
            chosen = value if isinstance(value, list) else [value]
            q = Query(price=(lo, hi))
            said = [budget_words(lo, hi)]
            for c in chosen:
                if c == "battery":
                    q.battery = (70, None)
                    said.append("70 Wh or more")
                elif c == "light":
                    q.weight = 1.4
                    said.append("1.4 kg or less")
                elif c == "gaming":
                    q.use.append("gaming")
                    said.append("suit gaming")
                elif c == "ram":
                    q.ram = 16
                    said.append("16 GB of RAM or more")
                elif c == "oled":
                    q.features.append("oled")
                    said.append("OLED")
            async for e in self.suggest(
                q, "all are " + ", ".join(said) + ". These are the ones with most offers on idealo."
            ):
                yield e
            return
        async for e in self.say("Thanks. I'm a scripted demo for now, so I can't use that answer yet."):
            yield e
        yield {"type": "done", "suggestions": ["Help me choose"]}

    def find_one(self, text: str) -> Laptop | None:
        found = self.find_named(text)
        return found[0] if found else None

    def find_named(self, text: str) -> list[Laptop]:
        """Laptops whose full or model name appears in the text, longest names first."""
        text = f" {text.lower()} "
        hits: list[tuple[int, Laptop]] = []
        for ph in self.cat.laptops:
            for name in (ph.rec["full_name"].lower(), ph.rec["name"].lower()):
                if len(name) >= 4 and f" {name} " in text.replace("?", " ").replace(",", " ").replace(".", " "):
                    hits.append((len(name), ph))
                    break
        hits.sort(key=lambda h: -h[0])
        out: list[Laptop] = []
        used: list[str] = []
        for _, ph in hits:
            nm = ph.rec["name"].lower()
            if any(nm in u for u in used):
                continue
            used.append(nm)
            out.append(ph)
        return out

    async def compare(self, low: str) -> AsyncIterator[dict]:
        laptops = self.find_named(low)[:3]
        if len(laptops) < 2:
            laptops = [self.cat.by_slug[s] for s in (self.ctx.get("lastPicks") or []) if s in self.cat.by_slug][:2]
        if len(laptops) < 2:
            async for e in self.say("Which laptops? Name two or three by their model, as in the catalogue."):
                yield e
            yield {
                "type": "done",
                "suggestions": ["Help me choose", "Best battery for my budget"],
            }
            return
        names = " and the ".join(p.rec["full_name"] for p in laptops)
        async for e in self.say(
            f"Here are the {names} side by side, from our datasheets. Where one value is clearly better, it's marked."
        ):
            yield e
        yield compare_event(laptops)
        yield {"type": "done", "suggestions": ["Show cheaper ones", "Help me choose"]}

    async def describe(self, ph: Laptop) -> AsyncIterator[dict]:
        c, f = ph.card, ph.facts
        bits = []
        s = c["specs"]
        for key, words in (
            ("cpu", "the {}"),
            ("gpu", "{} graphics"),
            ("screen", "a {} screen"),
            ("battery", "a {} battery"),
        ):
            if s.get(key):
                bits.append(words.format(s[key]["value"]))
        if f["weight"]:
            bits.append(f"weighs {fmt.num(f['weight'])} kg")
        body = (
            f"The {ph.rec['full_name']} has "
            + (
                ", ".join(bits[:-1]) + " and " + bits[-1]
                if len(bits) > 1
                else (bits[0] if bits else "few values listed")
            )
            + f". Its lowest price on idealo.it is {c['price']}."
        )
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
            said.append("biggest battery first (Notebookcheck pages only)")
        if re.search(r"\b(small|smaller|compact)\b", low):
            q.screen = (None, 14.0)
            said.append('14" or smaller')
        if re.search(r"\b(light|lighter|portable)\b", low):
            q.weight = 1.4
            said.append("1.4 kg or less")
        if "gaming" in low:
            q.use.append("gaming")
            said.append("suit gaming")
        if not said:
            async for e in self.say(
                "I'm a scripted demo for now and understand only a few requests. "
                "Try a starter, or ask for laptops under a price, for gaming, with a big battery, small or light."
            ):
                yield e
            yield {
                "type": "done",
                "suggestions": ["Help me choose", "Under €800", "Best battery for my budget"],
            }
            return
        async for e in self.suggest(q, ", ".join(said) + "."):
            yield e

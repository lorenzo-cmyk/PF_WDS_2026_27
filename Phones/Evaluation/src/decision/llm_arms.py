"""The LLM without Phone Finder's harness, as an interface for the dialogue: a chat LLM with no tools and no data,
which answers from what it remembers. Its instructions (`prompts/bare.md`) are Phone Finder's system prompt without
what needs the tools and the data: the same scope, ways of working and talking, and camera and chipset rules, so
that what the comparison measures is the tools and the data, not a better prompt.

It answers in text. After every reply a fixed extractor model (`MentionReader`, the same for every arm, Phone
Finder's assistant included) lists the phones the reply recommends or offers as options, with the price it states;
the matcher places each name in the catalogue, the dataset or nowhere. The catalogue's phones become a `mentions`
event and count as recommended, like the phones of a card, table or comparison.
"""

from __future__ import annotations

import asyncio
import datetime as dt
import hashlib
import time
from pathlib import Path

from phonefinder.agent import sampling_settings
from pydantic import BaseModel, Field
from pydantic_ai import Agent
from pydantic_ai.messages import ModelMessage
from pydantic_ai.models import Model

from .dialogue import Step
from .names import Matcher
from .simuser import Usage, dump_messages, run_with_retry, usage_of

REPLY_MAX_TOKENS = 8000  # thinking models spend part of it before replying
EXTRACT_MAX_TOKENS = 2000
OUTPUT_RETRIES = 3  # smaller models sometimes get the structured output wrong the first time

BARE = (Path(__file__).parent / "prompts" / "bare.md").read_text(encoding="utf-8")
# The sections of Phone Finder's system prompt that need no tools, which the bare prompt holds word for word, so the
# two arms differ by the tools and the data, not by their instructions: (where a section starts, where it ends).
SHARED = (
    ("- **Relevant sensors only:**", "### Chipsets"),
    ("- **Raw performance", "## Particular features"),
    ("## Particular features", None),
)


def bare_instructions(today: dt.date) -> str:
    """The plain LLM's instructions: Phone Finder's system prompt without what needs its tools and data (the scope,
    how to work and talk, the camera and chipset rules), and the date the assistant is told too."""
    return BARE.replace("{today}", today.isoformat())


CONTEXT = (Path(__file__).parent / "prompts" / "context.md").read_text(encoding="utf-8")
SWITCH_NAMES = {"5g": "5G", "nfc": "NFC", "esim": "eSIM", "wireless": "wireless charging", "jack": "3.5 mm jack",
                "card": "microSD", "ip68": "IP68", "oled": "OLED"}  # fmt: skip


def catalogue_table(cat) -> str:
    """The whole catalogue as the context arm reads it: a line per phone with the facts the oracle judges by (the
    same ones the assistant's `phones` table holds, not the full datasheets), the switches it has and each version's
    price on idealo.it (the assistant's `skus` table; its Amazon.it extra is left out, the bare arm is told idealo
    too). Only what is known is written."""
    lines = []
    for ph in sorted(cat.phones, key=lambda p: p.rec["name"]):
        f = ph.facts
        bits = [
            f"{f['screen']:g}\"" if f.get("screen") else None,
            f"{f['weight']:g} g" if f.get("weight") else None,
            f"{f['battery']:,} mAh" if f.get("battery") else None,
            f"{f['refresh']} Hz" if f.get("refresh") else None,
            f"{f['charging']:g} W wired" if f.get("charging") else None,
            f"chip {f['vendor']}" if f.get("vendor") else None,
            ", ".join(name for key, name in SWITCH_NAMES.items() if f.get(key)) or None,
        ]
        versions: dict[str, float] = {}
        for sku in getattr(ph.price, "skus", ()) or ():
            if sku.memory:
                ram, sto = sku.memory
                label = (f"{ram:g}/" if ram else "") + (f"{sto / 1024:g} TB" if sto >= 1024 else f"{sto:g} GB")
            else:
                continue  # idealo's listing of the model as a whole: its price is the phone's own, below
            versions[label] = min(sku.amount, versions.get(label, sku.amount))
        price = "; ".join(f"{label} €{amount:.0f}" for label, amount in versions.items())
        price = price or (f"€{f['price']:.0f}" if f.get("price") else "no price")
        lines.append(f"- {ph.rec['name']} ({f.get('year')}): {', '.join(b for b in bits if b)}. Prices: {price}")
    return "\n".join(lines)


def context_instructions(today: dt.date, table: str) -> str:
    """The bare LLM's instructions with what it knows swapped for the whole catalogue: what the comparison with the
    assistant then leaves is the tools, the components and the way of asking, not who has the facts."""
    head, rest = BARE.split("## What you know", 1)
    tail = rest.split("## How to work", 1)[1]
    text = head + CONTEXT + "## The catalogue\n\n" + table + "\n\n## How to work" + tail
    return text.replace("{today}", today.isoformat())


def context_version() -> str:
    """A hash of what the context arm adds to the bare instructions (the catalogue itself is the snapshot's)."""
    return hashlib.sha256(CONTEXT.encode()).hexdigest()[:12]


def bare_version() -> str:
    """A hash of the bare LLM's instructions: records of different versions are not comparable."""
    return hashlib.sha256(BARE.encode()).hexdigest()[:12]


def section(text: str, start: str, end: str | None) -> str | None:
    """The text from `start` to `end` (or to the end), its spacing and indentation ignored; None if `start` is
    missing."""
    i = text.find(start)
    if i < 0:
        return None
    j = text.find(end, i + len(start)) if end else -1
    return " ".join(text[i : j if j >= 0 else len(text)].split())


def drift(system_prompt: str, bare: str = BARE) -> list[str]:
    """The shared sections that are not the same in Phone Finder's system prompt and the bare prompt (by their first
    words): copy them over, or the bare arm runs on other instructions than the assistant."""
    return [start for start, end in SHARED if section(system_prompt, start, end) != section(bare, start, end)]


class Mention(BaseModel):
    name: str = Field(description="the phone's full name as written, with the brand (add it if the text left it out)")
    price_eur: float | None = Field(None, description="the price the text gives for it, in euros; null if none")


class Mentions(BaseModel):
    phones: list[Mention] = Field(
        default_factory=list,
        description="the phones the message puts forward to the buyer as options or recommendations, in order; "
        "not phones it only mentions to rule out",
    )


EXTRACT = "List the phones this shopping assistant's message recommends or offers as options to the buyer."


class MentionReader:
    """Reads the phones a reply recommends, for every arm: an extractor model lists them, the matcher places them.

    Further models (`checkers`) read the same reply: the first model's phones are the ones that count, and the event
    says whether any checker found other phones (`disagree`), so the share of replies that are in doubt is known."""

    def __init__(self, matcher: Matcher, extractor: Model | str, *checkers: Model | str):
        self.matcher = matcher
        self.agents = [
            Agent(m, output_type=Mentions, instructions=EXTRACT, retries=OUTPUT_RETRIES) for m in (extractor, *checkers)
        ]
        self.usage = Usage()
        self.log: list[ModelMessage] = []  # one extraction per reply and model, each its own exchange

    async def _extract(self, agent: Agent, reply: str) -> tuple[list[dict], list[str]]:
        """The names one model finds, placed: [{name, price_eur, where, slugs}], and the catalogue slugs in order."""
        t = time.monotonic()
        res = await run_with_retry(agent, reply, model_settings={"max_tokens": EXTRACT_MAX_TOKENS})
        self.usage.add(usage_of(res, time.monotonic() - t))
        self.log += res.all_messages()
        named, slugs = [], []
        for m in res.output.phones:
            hit = self.matcher.match(m.name)
            named.append(
                {"name": m.name, "price_eur": m.price_eur, "where": hit.where, "slugs": hit.slugs, "brand": hit.brand}
            )
            slugs += [s for s in hit.slugs if s not in slugs]
        return named, slugs

    async def read(self, reply: str) -> dict | None:
        """A `mentions` event (its catalogue phones as items), or None for an empty reply. A failed extraction by the
        first model is recorded in the event and loses only this reply's phones, not the dialogue; a failed check
        counts as a disagreement."""
        if not reply.strip():
            return None
        results = await asyncio.gather(*(self._extract(a, reply) for a in self.agents), return_exceptions=True)
        if isinstance(results[0], BaseException):
            return {"type": "mentions", "items": [], "named": [], "error": repr(results[0])}
        named, slugs = results[0]
        event = {"type": "mentions", "items": [{"slug": s} for s in slugs], "named": named}
        if len(results) > 1:
            event["disagree"] = any(isinstance(r, BaseException) or set(r[1]) != set(slugs) for r in results[1:])
            event["checked"] = [r[1] if not isinstance(r, BaseException) else None for r in results[1:]]
        return event


class LLMInterface:
    def __init__(
        self,
        model: Model | str,
        model_name: str,
        reader: MentionReader,
        today: dt.date,
        *,
        kind: str = "bare",
        instructions: str | None = None,
    ):
        """`kind` is the arm's (`bare`, or `context`: the same LLM with the catalogue in its `instructions`)."""
        self.name = f"{kind}:{model_name}"
        self.reader = reader
        # the same sampling as Phone Finder's assistant: temperature 0 unless the model takes none
        self.agent = Agent(
            model,
            instructions=instructions if instructions is not None else bare_instructions(today),
            model_settings=sampling_settings(model) if not isinstance(model, str) else None,
        )
        self.history: list[ModelMessage] = []

    @property
    def extractor_usage(self) -> Usage:
        return self.reader.usage

    async def step(self, text: str) -> Step:
        t = time.monotonic()
        try:
            res = await run_with_retry(
                self.agent, text, message_history=self.history, model_settings={"max_tokens": REPLY_MAX_TOKENS}
            )
        except Exception as e:  # pylint: disable=broad-exception-caught  # the dialogue records it and stops
            return Step("", [{"type": "error", "message": str(e)}], error=repr(e), seconds=time.monotonic() - t)
        self.history = res.all_messages()
        reply = res.output.strip()
        u = usage_of(res, time.monotonic() - t)
        mentions = await self.reader.read(reply)
        usage = {
            "requests": u.requests,
            "input_tokens": u.input_tokens,
            "output_tokens": u.output_tokens,
            "cost": u.cost,
        }
        return Step(reply, [mentions] if mentions else [], usage, [], None, u.seconds)

    def messages(self) -> dict:
        return {"interface": dump_messages(self.history), "extractor": dump_messages(self.reader.log)}

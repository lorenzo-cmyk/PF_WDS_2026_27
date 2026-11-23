"""LLM interfaces without Phone Finder's harness, for the dialogue:

  bare     a plain chat LLM: no tools, no data, what people do today when they ask a chatbot. It answers from
           what it remembers.
  context  the same LLM with the catalogue pasted into its instructions (one line per phone: name, lowest idealo
           price, the facts the filters use), and no tools. It separates "having the data" from "the harness".

Both answer in text. After every reply a fixed extractor model (`MentionReader`, the same for every arm, Phone
Finder's assistant included) lists the phones the reply recommends or offers as options, with the price it states;
the matcher places each name in the catalogue, the dataset or nowhere. The catalogue's phones become a `mentions`
event and count as recommended, like the phones of a card, table or comparison.
"""

from __future__ import annotations

import time

from pydantic import BaseModel, Field
from pydantic_ai import Agent
from pydantic_ai.messages import ModelMessage
from pydantic_ai.models import Model

from phonefinder.catalogue import Catalogue

from .dialogue import Step
from .names import Matcher
from .simuser import Usage, dump_messages, run_with_retry, usage_of

TODAY = "2026-11-23"
REPLY_MAX_TOKENS = 16000  # thinking models spend thousands on a 655-line catalogue before replying
EXTRACT_MAX_TOKENS = 2000
OUTPUT_RETRIES = 3  # smaller models sometimes get the structured output wrong the first time

BARE = f"""\
You are a helpful assistant. Today is {TODAY}. You are helping someone in Italy choose a smartphone to buy new \
now. Recommend specific phones, with their approximate price in euros, and ask questions when you need to. When \
you recommend phones, name each with its full brand and model name."""

CONTEXT = f"""\
You are a helpful assistant. Today is {TODAY}. You are helping someone in Italy choose a smartphone to buy new \
now, from the catalogue below and nothing else. Recommend specific phones from it, with their price, and ask \
questions when you need to. When you recommend phones, name each exactly as the catalogue does.

The catalogue: every phone on sale, one per line. price_eur is the lowest price on idealo.it today. Columns:
{{columns}}
{{rows}}"""

COLUMNS = [
    "name",
    "price_eur",
    "screen_in",
    "weight_g",
    "battery_mah",
    "refresh_hz",
    "charging_w",
    "ram_gb",
    "storage_gb",
    "5g",
    "nfc",
    "esim",
    "wireless_charging",
    "headphone_jack",
    "card_slot",
    "ip68",
]
FACTS = [
    "price",
    "screen",
    "weight",
    "battery",
    "refresh",
    "charging",
    "ram",
    "storage",
    "5g",
    "nfc",
    "esim",
    "wireless",
    "jack",
    "card",
    "ip68",
]


def _cell(v) -> str:
    if v is None:
        return ""
    if isinstance(v, bool):
        return "yes" if v else "no"
    if isinstance(v, float):
        return f"{v:g}"
    return str(v)


def catalogue_text(cat: Catalogue) -> str:
    rows = [" | ".join([ph.rec["name"], *(_cell(ph.facts.get(f)) for f in FACTS)]) for ph in cat.phones]
    return CONTEXT.format(columns=" | ".join(COLUMNS), rows="\n".join(rows))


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
    """Reads the phones a reply recommends, for every arm: an extractor model lists them, the matcher places them."""

    def __init__(self, matcher: Matcher, extractor: Model | str):
        self.matcher = matcher
        self.agent = Agent(extractor, output_type=Mentions, instructions=EXTRACT, retries=OUTPUT_RETRIES)
        self.usage = Usage()
        self.log: list[ModelMessage] = []  # one extraction per reply, each its own exchange

    async def read(self, reply: str) -> dict | None:
        """A `mentions` event (its catalogue phones as items), or None for an empty reply. A failed extraction is
        recorded in the event and loses only this reply's phones, not the dialogue."""
        if not reply.strip():
            return None
        t = time.monotonic()
        try:
            res = await run_with_retry(self.agent, reply, model_settings={"max_tokens": EXTRACT_MAX_TOKENS})
        except Exception as e:  # pylint: disable=broad-exception-caught  # recorded; the dialogue goes on
            return {"type": "mentions", "items": [], "named": [], "error": repr(e)}
        self.usage.add(usage_of(res, time.monotonic() - t))
        self.log += res.all_messages()
        named, items = [], []
        for m in res.output.phones:
            hit = self.matcher.match(m.name)
            named.append({"name": m.name, "price_eur": m.price_eur, "where": hit.where, "slugs": hit.slugs})
            items += [{"slug": s} for s in hit.slugs if s not in [i["slug"] for i in items]]
        return {"type": "mentions", "items": items, "named": named}


class LLMInterface:
    def __init__(self, kind: str, model: Model | str, model_name: str, cat: Catalogue, reader: MentionReader):
        self.name = f"{kind}:{model_name}"
        self.cat, self.reader = cat, reader
        instructions = BARE if kind == "bare" else catalogue_text(cat)
        self.agent = Agent(model, instructions=instructions)
        self.history: list[ModelMessage] = []

    @property
    def extractor_usage(self) -> Usage:
        return self.reader.usage

    async def step(self, text: str, answer: dict | None) -> Step:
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

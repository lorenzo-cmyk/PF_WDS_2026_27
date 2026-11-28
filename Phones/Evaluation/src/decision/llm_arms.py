"""The LLM without Phone Finder's harness, as an interface for the dialogue: a plain chat LLM with no tools and no
data, what people do today when they ask a chatbot. It answers from what it remembers.

It answers in text. After every reply a fixed extractor model (`MentionReader`, the same for every arm, Phone
Finder's assistant included) lists the phones the reply recommends or offers as options, with the price it states;
the matcher places each name in the catalogue, the dataset or nowhere. The catalogue's phones become a `mentions`
event and count as recommended, like the phones of a card, table or comparison.
"""

from __future__ import annotations

import asyncio
import datetime as dt
import time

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

BARE = """\
You are a helpful assistant. Today is {today}. You are helping someone in Italy choose a smartphone to buy new \
now. Recommend specific phones, with their approximate price in euros, and ask questions when you need to. When \
you recommend phones, name each with its full brand and model name."""


def bare_instructions(today: dt.date) -> str:
    """The plain LLM's instructions: the date (the same one Phone Finder's assistant is told), the buyer's country."""
    return BARE.format(today=today.isoformat())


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
    def __init__(self, model: Model | str, model_name: str, reader: MentionReader, today: dt.date):
        self.name = f"bare:{model_name}"
        self.reader = reader
        # the same sampling as Phone Finder's assistant: temperature 0 unless the model takes none
        self.agent = Agent(
            model,
            instructions=bare_instructions(today),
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

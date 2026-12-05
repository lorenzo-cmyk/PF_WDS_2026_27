"""The LLM without Phone Finder's harness, as an interface for the dialogue: a chat LLM with no tools and no data,
which answers from what it remembers. Two kinds of plain LLM, both on instructions that are Phone Finder's system
prompt without what needs the tools and the data (the same scope, ways of working and talking), so that what the
comparison measures is the tools and the data, not a better prompt:

- `bare`: nothing else (`prompts/bare.md`);
- `bare-curated-knowledge`: also the curated knowledge of phones Phone Finder's prompt holds (its `knowledge.md`, read
  from Phone Finder, not copied: the camera and chipset rankings, the particular features), which no tool returns.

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

from phonefinder import agent as phone_finder
from phonefinder.agent import sampling_settings
from pydantic import BaseModel, Field
from pydantic_ai import Agent, NativeOutput
from pydantic_ai.messages import ModelMessage
from pydantic_ai.models import Model

from .dialogue import Step
from .models import tool_choice_forced
from .names import Matcher
from .simuser import Usage, dump_messages, new_messages, run_with_retry, usage_of

# The assistant's own limits, so that no arm has more room than another: the output of a reply (thinking models spend
# part of it before replying), the history it is sent (`trim_history`: whole turns, as many as the assistant keeps) and,
# read when a turn runs, the seconds a turn may take (the app's, or `--turn-timeout`).
REPLY_MAX_TOKENS = phone_finder.MAX_OUTPUT_TOKENS
# A thinking model spends part of the cap on its thinking: with 2000, one reply in four was not read (deepseek flash);
# with 8000, 15 of 368 (4%), all "token limit exceeded before any response"; with 16000, 3 of those 15 still were, and
# with 32000, one of them (a short reply the model keeps thinking about). A reply that fails is lost to its arm.
EXTRACT_MAX_TOKENS = 32000
OUTPUT_RETRIES = 3  # smaller models sometimes get the structured output wrong the first time

KINDS = ("bare", "bare-curated-knowledge")
PROMPTS = Path(__file__).parent / "prompts"
BARE = (PROMPTS / "bare.md").read_text(encoding="utf-8")
CURATED_INTRO = (PROMPTS / "curated_intro.md").read_text(encoding="utf-8")
# The one line of Phone Finder's knowledge that names a tool (how to filter chipsets in SQL), and what the arm reads in
# its place. A knowledge file that no longer has it is an error, not a prompt that quietly mentions a tool.
KNOWLEDGE_TOOL_LINE = "When filtering in `run_sql`"
KNOWLEDGE_NO_TOOL = "Rank phones by their chipset using these tiers:"
# Bullets of Phone Finder's system prompt that the bare prompt holds word for word (the rest of what they share is
# reworded for an LLM with no tools, or is Phone Finder's `knowledge.md` itself): (where it starts, where it ends).
SHARED = (
    ("- When a question is ambiguous", "\n"),
    ("- Numbers with units and a space", "\n"),
    ("what they cannot do without:", " unless asked."),
    ('A wish for "small and light"', "\n"),
)


def curated_knowledge() -> str:
    """Phone Finder's curated knowledge of phones, as an LLM with no tools reads it."""
    lines = phone_finder.KNOWLEDGE_PROMPT.split("\n")
    at = [i for i, line in enumerate(lines) if line.startswith(KNOWLEDGE_TOOL_LINE)]
    if len(at) != 1:
        raise RuntimeError(
            f"Phone Finder's knowledge.md has no single line starting {KNOWLEDGE_TOOL_LINE!r}: update llm_arms"
        )
    lines[at[0]] = KNOWLEDGE_NO_TOOL
    return "\n".join(lines)


def instructions(kind: str, today: dt.date) -> str:
    """An arm's instructions: Phone Finder's system prompt without what needs its tools and data (the scope, how to work
    and talk), the curated knowledge for `bare-curated-knowledge`, and the date the assistant is told too."""
    text = BARE if kind == "bare" else BARE.rstrip("\n") + "\n\n" + CURATED_INTRO + curated_knowledge()
    return text.replace("{today}", today.isoformat())


def bare_instructions(today: dt.date) -> str:
    return instructions("bare", today)


def prompt_version(kind: str) -> str:
    """A hash of an arm's instructions (the date left as a placeholder): records of different versions are not
    comparable."""
    return hashlib.sha256(instructions(kind, dt.date.min).encode()).hexdigest()[:12]


def bare_version() -> str:
    return prompt_version("bare")


def curated_version() -> str:
    return prompt_version("bare-curated-knowledge")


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


def mentions_output(model: Model | str):
    """The reader's output type: a forced tool call, or a JSON schema for models that do not take `tool_choice` other
    than auto (see `tool_choice_forced`)."""
    return Mentions if tool_choice_forced(model) else NativeOutput(Mentions)


EXTRACT = "List the phones this shopping assistant's message recommends or offers as options to the buyer."


class MentionReader:
    """Reads the phones a reply recommends, for every arm: an extractor model lists them, the matcher places them.

    Further models (`checkers`) read the same reply: the first model's phones are the ones that count, and the event
    says whether any checker found other phones (`disagree`), so the share of replies that are in doubt is known."""

    def __init__(self, matcher: Matcher, extractor: Model | str, *checkers: Model | str):
        self.matcher = matcher
        self.agents = [
            Agent(m, output_type=mentions_output(m), instructions=EXTRACT, retries=OUTPUT_RETRIES)
            for m in (extractor, *checkers)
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
            if self.matcher.not_a_phone(m.name):
                continue  # a brand, a colour or a memory version: no phone is put forward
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
    def __init__(self, model: Model | str, model_name: str, reader: MentionReader, today: dt.date, kind: str = "bare"):
        self.name = f"{kind}:{model_name}"
        self.reader = reader
        # the same sampling as Phone Finder's assistant: temperature 0 unless the model takes none
        self.agent = Agent(
            model,
            instructions=instructions(kind, today),
            model_settings=sampling_settings(model) if not isinstance(model, str) else None,
        )
        self.history: list[ModelMessage] = []  # what is sent: trimmed as the assistant's is
        self.log: list[ModelMessage] = []  # every message of the conversation, kept whole

    @property
    def extractor_usage(self) -> Usage:
        return self.reader.usage

    async def step(self, text: str) -> Step:
        t = time.monotonic()
        try:
            res = await run_with_retry(
                self.agent,
                text,
                timeout=phone_finder.TURN_TIMEOUT_S,
                message_history=self.history,
                model_settings={"max_tokens": REPLY_MAX_TOKENS},
            )
        except Exception as e:  # pylint: disable=broad-exception-caught  # the dialogue records it and stops
            return Step("", [{"type": "error", "message": str(e)}], error=repr(e), seconds=time.monotonic() - t)
        self.log = new_messages(self.log, res.all_messages())
        self.history = phone_finder.trim_history(res.all_messages())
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
        return {"interface": dump_messages(self.log), "extractor": dump_messages(self.reader.log)}

"""The LLM without Laptop Finder's harness, as an interface for the dialogue: a chat LLM with no tools and no data,
which answers from what it remembers. Two kinds of plain LLM, both on instructions that are Laptop Finder's system
prompt without what needs the tools and the data (the same scope, ways of working and talking), so that what the
comparison measures is the tools and the data, not a better prompt:

- `bare`: nothing else (`prompts/bare.md`);
- `bare-curated-knowledge`: also the curated knowledge of laptops Laptop Finder's prompt holds (its `knowledge.md`, read
  from Laptop Finder, not copied: the rules for what to recommend, the classes and uses, the domain notes), which no
  tool returns.

It answers in text. After every reply a fixed extractor model (`MentionReader`, the same for every arm, Laptop
Finder's assistant included) lists the laptops the reply recommends or offers as options, with the price it states;
the matcher places each name in the catalogue, the dataset or nowhere. The catalogue's laptops become a `mentions`
event and count as recommended, like the laptops of a card, table or comparison.
"""

from __future__ import annotations

import asyncio
import datetime as dt
import hashlib
import re
import time
from pathlib import Path

from laptopfinder import agent as laptop_finder
from laptopfinder.agent import sampling_settings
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
REPLY_MAX_TOKENS = laptop_finder.MAX_OUTPUT_TOKENS
# A thinking model spends part of the cap on its thinking: with 2000, one reply in four was not read (deepseek flash);
# in the smartphone evaluation, with 8000, 15 of 368 (4%), all "token limit exceeded before any response"; with 16000,
# 3 of those 15 still were, and with 32000, one of them (a short reply the model keeps thinking about). A reply that
# fails is lost to its arm.
EXTRACT_MAX_TOKENS = 32000
OUTPUT_RETRIES = 3  # smaller models sometimes get the structured output wrong the first time

KINDS = ("bare", "bare-curated-knowledge")
PROMPTS = Path(__file__).parent / "prompts"
BARE = (PROMPTS / "bare.md").read_text(encoding="utf-8")
CURATED_INTRO = (PROMPTS / "curated_intro.md").read_text(encoding="utf-8")
# What of Laptop Finder's knowledge names a tool, a column of the data or the app's own filters, and what the arm
# reads in its place: (the text, its replacement). Each must be in `knowledge.md` exactly once: a knowledge file that
# changes one of them is an error, not a prompt that quietly names a tool. `curated_knowledge` also refuses any backtick
# that is left (a code name in the prompt of an arm with no tools).
KNOWLEDGE_NO_TOOL = (
    (
        "A laptop whose system is not listed is unknown: it can be offered, with the system said to be unlisted.",
        "A laptop whose system you do not know can be offered, with the system said to be unknown.",
    ),
    (
        "the data does not say whether the RAM is soldered, so do not say it either.",
        "do not say whether the RAM is soldered unless you know.",
    ),
    (
        "Capacity alone does not give battery life, and the dataset has no measured runtimes.",
        "Capacity alone does not give battery life, and you have no measured runtimes.",
    ),
    (
        "This part is general knowledge about laptops, not data. Use it to rank and explain; when a spec in the data "
        "contradicts it, the data wins. It does not replace",
        "This part is general knowledge about laptops. Use it to rank and explain. It does not replace",
    ),
    (
        "its power limit (watts) is not in the data, so do not state a speed.",
        "its power limit (watts) varies by laptop, so do not state a speed.",
    ),
    (
        "are not in the data: do not say a screen is bright or colour-accurate. A glossy touch screen reflects light; "
        "say so only if the data says it is glossy.",
        "vary by laptop: do not say a screen is bright or colour-accurate unless you know. A glossy touch screen "
        "reflects light; say so only if you know it is glossy.",
    ),
    (
        'Most Notebookcheck pages only say "M.2 PCIe", so the size is often missing: say it is not listed, '
        "never guess.",
        "A laptop is often sold in several sizes: say you are not sure of the size rather than guess.",
    ),
    (
        "These are floors for what you put forward with `show_picks`, `compare` or in words. Apply them in the SQL you "
        "write (`ram_gb`, `storage_gb`, `storage_kind`, `os_family`, `os` for the Windows version, `resolution` "
        '("1920 × 1200": the first number is the width, which a few laptops lack), `cpu_maker`) and check the picks '
        "again before you answer.",
        "These are floors for what you put forward. Check your picks against them before you answer.",
    ),
    (
        "**When the data does not say:** the datasheet's storage size is missing for most laptops (the page only says "
        '"M.2 PCIe"), and some have no operating system listed. Look at the products too: `skus.storage_gb`, '
        "`storage_kind`, `ram_gb` and `os` are what idealo states for each configuration on sale, and the floors apply "
        "to the configuration the user would buy: recommend a laptop through a product that passes "
        '("the 512 GB version, €X") and name that product, never the cheapest one if it falls below a floor. A laptop '
        'with no product that states its storage is kept, with "storage size not listed"; a stated value below the '
        "floor excludes that product. A dedicated card with no `vram_gb` has an unknown size: do not drop it for the "
        "VRAM floor, say the size is not listed.",
        "**When you are not sure:** a laptop is sold in several configurations, and the floors apply to the "
        'configuration the user would buy: recommend one that passes ("the 512 GB version, about €X") and name it, '
        "never a cheaper one that falls below a floor. When you do not know a laptop's storage, system or graphics "
        "memory, say so rather than guess.",
    ),
    (
        "These are the app's own definitions (the same as the filters), not benchmarks. Use them to rank and to "
        "explain trade-offs; quote the class names and the columns, never a score.",
        "These are one way to rank laptops, not benchmarks. Use them to rank and to explain trade-offs; quote the "
        "class names, never a score.",
    ),
    ("8 GB of VRAM or more (`vram_gb`);", "8 GB of VRAM or more;"),
    ("### Processor class (`cpu_class`)", "### Processor class"),
    ("### Graphics class (`gpu_class`, `gpu_type`)", "### Graphics class"),
    ("`vram_gb` is the card's own memory, listed for dedicated graphics.", "VRAM is the card's own memory."),
    ("### Uses (`use`)", "### Uses"),
    ("by these rules of the app:", "by these rules:"),
    ('say "suits" or "by the app\'s rules"', 'say "suits" or "by these rules"'),
    ("- `battery_wh` is the capacity.", "- The battery's Wh is its capacity."),
    (
        "- `weight_kg` is the laptop's, without the charger. `refresh_hz` is the screen's.",
        "- Weight is the laptop's, without the charger.",
    ),
    ("- `os_family`: Windows,", "- Operating system family: Windows,"),
    (
        "When filtering in `run_sql`, match families broadly with `ILIKE` (e.g. `'%Core Ultra 7%'`, `'%Ryzen AI 9%'`, "
        "`'%Snapdragon X%'`), then rank the returned laptops with these tiers. A suffix matters more than the number:",
        "Rank laptops by their processor using these tiers. A suffix matters more than the number:",
    ),
)
# Bullets of Laptop Finder's system prompt that the bare prompt holds word for word (the rest of what they share is
# reworded for an LLM with no tools, or is Laptop Finder's `knowledge.md` itself): (where it starts, where it ends).
SHARED = (
    ("- When a question is ambiguous", "\n"),
    ("- Numbers with units and a space", "\n"),
    ("what they cannot do without:", " unless asked."),
)


def curated_knowledge() -> str:
    """Laptop Finder's curated knowledge of laptops, as an LLM with no tools reads it."""
    text = laptop_finder.KNOWLEDGE_PROMPT
    for old, new in KNOWLEDGE_NO_TOOL:
        if text.count(old) != 1:
            raise RuntimeError(f"Laptop Finder's knowledge.md does not have exactly one {old[:60]!r}: update llm_arms")
        text = text.replace(old, new)
    stale = re.findall(r"\b(?:dataset|the data|our data)\b", text)
    if stale:
        raise RuntimeError(f"Laptop Finder's knowledge.md still speaks of its data for an arm with none: {stale}")
    if "`" in text:
        left = re.findall(r"`[^`]*`", text)
        raise RuntimeError(
            f"Laptop Finder's knowledge.md still names code for an arm with no tools: {left}: update llm_arms"
        )
    return text


def instructions(kind: str, today: dt.date) -> str:
    """An arm's instructions: Laptop Finder's system prompt without what needs its tools and data (the scope, how to
    work and talk), the curated knowledge for `bare-curated-knowledge`, and the date the assistant is told too."""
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
    """The shared sections that are not the same in Laptop Finder's system prompt and the bare prompt (by their first
    words): copy them over, or the bare arm runs on other instructions than the assistant."""
    return [start for start, end in SHARED if section(system_prompt, start, end) != section(bare, start, end)]


class Mention(BaseModel):
    name: str = Field(description="the laptop's full name as written, with the brand (add it if the text left it out)")
    price_eur: float | None = Field(None, description="the price the text gives for it, in euros; null if none")


class Mentions(BaseModel):
    laptops: list[Mention] = Field(
        default_factory=list,
        description="the laptops the message puts forward to the buyer as options or recommendations, in order; "
        "not laptops it only mentions to rule out",
    )


def mentions_output(model: Model | str):
    """The reader's output type: a forced tool call, or a JSON schema for models that do not take `tool_choice` other
    than auto (see `tool_choice_forced`)."""
    return Mentions if tool_choice_forced(model) else NativeOutput(Mentions)


EXTRACT = "List the laptops this shopping assistant's message recommends or offers as options to the buyer."


class MentionReader:
    """Reads the laptops a reply recommends, for every arm: an extractor model lists them, the matcher places them.

    Further models (`checkers`) read the same reply: the first model's laptops are the ones that count, and the event
    says whether any checker found other laptops (`disagree`), so the share of replies that are in doubt is known."""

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
        for m in res.output.laptops:
            if self.matcher.not_a_laptop(m.name):
                continue  # a brand, a series, a colour or a memory version: no laptop is put forward
            hit = self.matcher.match(m.name)
            named.append(
                {"name": m.name, "price_eur": m.price_eur, "where": hit.where, "slugs": hit.slugs, "brand": hit.brand}
            )
            slugs += [s for s in hit.slugs if s not in slugs]
        return named, slugs

    async def read(self, reply: str) -> dict | None:
        """A `mentions` event (its catalogue laptops as items), or None for an empty reply. A failed extraction by the
        first model is recorded in the event and loses only this reply's laptops, not the dialogue; a failed check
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
        # the same sampling as Laptop Finder's assistant: temperature 0 unless the model takes none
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
                timeout=laptop_finder.TURN_TIMEOUT_S,
                message_history=self.history,
                model_settings={"max_tokens": REPLY_MAX_TOKENS},
            )
        except Exception as e:  # pylint: disable=broad-exception-caught  # the dialogue records it and stops
            return Step("", [{"type": "error", "message": str(e)}], error=repr(e), seconds=time.monotonic() - t)
        self.log = new_messages(self.log, res.all_messages())
        self.history = laptop_finder.trim_history(res.all_messages())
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

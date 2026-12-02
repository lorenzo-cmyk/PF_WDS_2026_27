"""Laptop Finder's assistant as an interface for the dialogue: the same `Assistant` the web app runs (tools,
read-only store, components, limits), one `Conversation` per dialogue. Like the app, every turn sends the laptops
of its last cards as page context (`lastPicks`); it is told the run's date, the one the bare arm is told. Its text
is read by the same `MentionReader` as the bare LLM arm, so a laptop it recommends only in words counts as
recommended too."""

from __future__ import annotations

import asyncio
import datetime as dt

from laptopfinder.agent import Assistant, Conversation, RunResult
from laptopfinder.store import Store

from .dialogue import Step, busy
from .simuser import RETRIES, RETRY_WAIT_S, dump_messages, new_messages

STREAM_ONLY = ("typing", "text", "done")  # events that carry no content of their own
# What the chat's Skip button under a slider sends as the user's words: the slider's "any" label (the frontend's
# `anyLabel`, lib/filters.ts). Under a choice it sends "Skip", which the simulated user writes itself.
SKIP_RANGE = {"price": "Any price", "battery": "Any capacity", "screen": "Any size", "weight": "Any weight"}


def skipped(text: str, pending: dict | None) -> str:
    """The user's reply as the chat would send it: "Skip" to a slider is that slider's Skip button."""
    if pending and pending.get("kind") == "range" and text.strip().rstrip(".!").lower() == "skip":
        return SKIP_RANGE.get((pending.get("range") or {}).get("field", ""), "Any")
    return text


class AssistantInterface:
    def __init__(
        self, store: Store, model, model_name: str, reader=None, sleep=asyncio.sleep, today: dt.date | None = None
    ):
        # `today`: the date the assistant is told (the bare arm is told the same one); None is the day of each turn
        self.assistant = Assistant(store, model=model, model_name=model_name, today=today)
        self.reader = reader  # a MentionReader, or None to count components only
        self.last_picks: list[str] = []
        self.conv = Conversation()
        self.log: list = []  # every message of the conversation, kept whole (the assistant trims what it resends)
        self.name = f"assistant:{model_name}"
        self.sleep = sleep

    async def step(self, text: str) -> Step:
        """One turn. A turn the provider refused for credit or load is run again (the conversation is as it was: the
        assistant keeps a turn only when it ends well) after a wait, like the other arms; what a refused attempt
        spent is not reported back by the assistant, so it is not in the record (the key's spend has it)."""
        pending = self.conv.pending_question  # the assistant clears it at the start of a turn
        turn = {"text": skipped(text, pending), "context": {"lastPicks": self.last_picks}}
        for attempt in range(RETRIES + 1):
            self.conv.pending_question = pending
            sink = RunResult([], "", {}, [])
            events = [e async for e in self.assistant.run(self.conv, turn, sink)]
            if not busy(sink.error) or attempt == RETRIES:
                break
            await self.sleep(min(RETRY_WAIT_S, RETRY_WAIT_S * (attempt + 1) / 2))
        self.log = new_messages(self.log, self.conv.messages)
        ui = [e for e in events if e["type"] not in STREAM_ONLY]
        for e in events:  # the quick replies under the answer: a user sees them and may tap one
            if e["type"] == "done" and e.get("suggestions"):
                ui.append({"type": "followups", "items": list(e["suggestions"])})
        for e in ui:
            if e["type"] == "picks":
                self.last_picks = [i["slug"] for i in e["items"]]
        if self.reader is not None and not sink.error:
            mentions = await self.reader.read(sink.text)
            if mentions:
                ui.append(mentions)
        return Step(sink.text, ui, sink.usage, sink.tool_calls, sink.error, sink.seconds, sent=turn["text"])

    @property
    def extractor_usage(self):
        return self.reader.usage if self.reader is not None else None

    def messages(self) -> dict:
        out = {"interface": dump_messages(self.log)}
        if self.reader is not None:
            out["extractor"] = dump_messages(self.reader.log)
        return out

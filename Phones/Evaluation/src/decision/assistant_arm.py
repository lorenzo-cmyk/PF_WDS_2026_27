"""Phone Finder's assistant as an interface for the dialogue: the same `Assistant` the web app runs (tools,
read-only store, components, limits), one `Conversation` per dialogue. Like the app, every turn sends the phones
of its last cards as page context (`lastPicks`), and it is told the run's date, the one the bare arm is told. Its text is read by the same `MentionReader` as the bare LLM arm,
so a phone it recommends only in words counts as recommended too."""

from __future__ import annotations

import asyncio
import datetime as dt

from phonefinder.agent import Assistant, Conversation, RunResult
from phonefinder.store import Store

from .dialogue import Step
from .simuser import RETRIES, RETRY_WAIT_S, dump_messages, new_messages

STREAM_ONLY = ("typing", "text", "done")  # events that carry no content of their own
# The assistant turns a provider error into an error event; these mean "short of credit or busy for now", which the
# other arms retry (simuser.run_with_retry), so this one does too.
BUSY = ("ModelQuotaExceededError", "ModelRateLimitError", "status_code: 402", "status_code: 429")


def busy(error: str | None) -> bool:
    return bool(error) and any(b in error for b in BUSY)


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
        turn = {"text": text, "context": {"lastPicks": self.last_picks}}
        pending = self.conv.pending_question  # the assistant clears it at the start of a turn
        for attempt in range(RETRIES + 1):
            self.conv.pending_question = pending
            sink = RunResult([], "", {}, [])
            events = [e async for e in self.assistant.run(self.conv, turn, sink)]
            if not busy(sink.error) or attempt == RETRIES:
                break
            await self.sleep(min(RETRY_WAIT_S, RETRY_WAIT_S * (attempt + 1) / 2))
        self.log = new_messages(self.log, self.conv.messages)
        ui = [e for e in events if e["type"] not in STREAM_ONLY]
        for e in ui:
            if e["type"] == "picks":
                self.last_picks = [i["slug"] for i in e["items"]]
        if self.reader is not None and not sink.error:
            mentions = await self.reader.read(sink.text)
            if mentions:
                ui.append(mentions)
        return Step(sink.text, ui, sink.usage, sink.tool_calls, sink.error, sink.seconds)

    @property
    def extractor_usage(self):
        return self.reader.usage if self.reader is not None else None

    def messages(self) -> dict:
        out = {"interface": dump_messages(self.log)}
        if self.reader is not None:
            out["extractor"] = dump_messages(self.reader.log)
        return out

"""Phone Finder's assistant as an interface for the dialogue: the same `Assistant` the web app runs (tools,
read-only store, components, limits), one `Conversation` per dialogue. Like the app, every turn sends the phones
of its last cards as page context (`lastPicks`). Its text is read by the same `MentionReader` as the other LLM arms,
so a phone it recommends only in words counts as recommended too.

The ablation `noq` is the same assistant unable to ask: without its two question tools (`ask_range`, `ask_choice`)
and told it cannot ask the user anything, so it recommends from whatever the user said."""

from __future__ import annotations

import asyncio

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


NO_QUESTIONS = (
    "In this conversation you cannot ask the user anything: never ask a question, in text or with a control. "
    "Answer every message with your best recommendation from what the user has said, and state in a few words the "
    "assumptions you make."
)


class NoQuestions:
    """The assistant's agent with text as its only output (no question tools) and the instruction above."""

    def __init__(self, agent):
        self._agent = agent

    def run_stream_events(self, *args, **kwargs):
        return self._agent.run_stream_events(*args, output_type=str, instructions=NO_QUESTIONS, **kwargs)

    def __getattr__(self, name):
        return getattr(self._agent, name)


class AssistantInterface:
    def __init__(self, store: Store, model, model_name: str, reader=None, questions: bool = True, sleep=asyncio.sleep):
        self.assistant = Assistant(store, model=model, model_name=model_name)
        self.reader = reader  # a MentionReader, or None to count components only
        self.last_picks: list[str] = []
        self.conv = Conversation()
        self.log: list = []  # every message of the conversation, kept whole (the assistant trims what it resends)
        self.name = f"assistant:{model_name}"
        self.sleep = sleep
        if not questions:
            self.assistant.agent = NoQuestions(self.assistant.agent)
            self.name = f"noq:{model_name}"

    async def step(self, text: str, answer: dict | None) -> Step:
        """One turn. A turn the provider refused for credit or load is run again (the conversation is as it was: the
        assistant keeps a turn only when it ends well) after a wait, like the other arms; what a refused attempt
        spent is not reported back by the assistant, so it is not in the record (the key's spend has it)."""
        turn = {"text": text, "context": {"lastPicks": self.last_picks}, **({"answer": answer} if answer else {})}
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

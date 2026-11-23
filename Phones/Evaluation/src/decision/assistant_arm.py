"""Phone Finder's assistant as an interface for the dialogue: the same `Assistant` the web app runs (tools,
read-only store, components, limits), one `Conversation` per dialogue."""

from __future__ import annotations

from phonefinder.agent import Assistant, Conversation, RunResult
from phonefinder.store import Store

from .dialogue import Step

STREAM_ONLY = ("typing", "text", "done")  # events that carry no content of their own


class AssistantInterface:
    def __init__(self, store: Store, model, model_name: str):
        self.assistant = Assistant(store, model=model, model_name=model_name)
        self.conv = Conversation()
        self.name = f"assistant:{model_name}"

    async def step(self, text: str, answer: dict | None) -> Step:
        sink = RunResult([], "", {}, [])
        turn = {"text": text, **({"answer": answer} if answer else {})}
        events = [e async for e in self.assistant.run(self.conv, turn, sink)]
        ui = [e for e in events if e["type"] not in STREAM_ONLY]
        return Step(sink.text, ui, sink.usage, sink.tool_calls, sink.error, sink.seconds)

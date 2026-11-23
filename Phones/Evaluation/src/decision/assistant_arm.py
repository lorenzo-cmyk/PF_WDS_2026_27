"""Phone Finder's assistant as an interface for the dialogue: the same `Assistant` the web app runs (tools,
read-only store, components, limits), one `Conversation` per dialogue.

The ablation `noq` is the same assistant unable to ask: without its two question tools (`ask_range`, `ask_choice`)
and told it cannot ask the user anything, so it recommends from whatever the user said."""

from __future__ import annotations

from phonefinder.agent import Assistant, Conversation, RunResult
from phonefinder.store import Store

from .dialogue import Step
from .simuser import dump_messages, new_messages

STREAM_ONLY = ("typing", "text", "done")  # events that carry no content of their own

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
    def __init__(self, store: Store, model, model_name: str, questions: bool = True):
        self.assistant = Assistant(store, model=model, model_name=model_name)
        self.conv = Conversation()
        self.log: list = []  # every message of the conversation, kept whole (the assistant trims what it resends)
        self.name = f"assistant:{model_name}"
        if not questions:
            self.assistant.agent = NoQuestions(self.assistant.agent)
            self.name = f"noq:{model_name}"

    async def step(self, text: str, answer: dict | None) -> Step:
        sink = RunResult([], "", {}, [])
        turn = {"text": text, **({"answer": answer} if answer else {})}
        events = [e async for e in self.assistant.run(self.conv, turn, sink)]
        self.log = new_messages(self.log, self.conv.messages)
        ui = [e for e in events if e["type"] not in STREAM_ONLY]
        return Step(sink.text, ui, sink.usage, sink.tool_calls, sink.error, sink.seconds)

    def messages(self) -> dict:
        return {"interface": dump_messages(self.log)}

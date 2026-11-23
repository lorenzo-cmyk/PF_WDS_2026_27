"""The simulated user: an LLM playing the person of one profile, from its persona sheet.

It talks; it never chooses (the oracle picks among the phones the interface showed). Its first message is the
profile's opening, fixed in code; after that it answers whatever the interface says, and replies DONE when it has
been shown phones and has nothing to add.
"""

from __future__ import annotations

import asyncio
import json
import re
import time
from dataclasses import dataclass, field
from typing import Any

from pydantic_ai import Agent
from pydantic_ai.exceptions import ModelHTTPError
from pydantic_ai.messages import (
    ModelMessage,
    ModelMessagesTypeAdapter,
    ModelRequest,
    ModelResponse,
    TextPart,
    UserPromptPart,
)
from pydantic_ai.models import Model

from . import verbal
from .profiles import Profile

DONE = "DONE"
# Caps on what a reply may cost: OpenRouter reserves a request's worst case against the key's credit while it runs.
SIM_MAX_TOKENS = 2000  # thinking models spend part of it before the reply
RETRIES = 4
RETRY_WAIT_S = 20.0  # at most, per wait; a Retry-After header asks for less or more
START = "(The conversation starts. Write your first message to the assistant.)"

FORTHCOMING = {
    "low": "You are forthcoming: when a question touches your wishes, you give the whole picture at once.",
    "high": "You are not very forthcoming: you answer only the question asked and don't volunteer the rest of your "
    "wishes until something asks about them.",
}

INSTRUCTIONS = """\
You are role-playing a person who is choosing a new phone with the help of a shopping assistant. The assistant's \
messages come to you as the user turn; you reply as the person. Never break character.

What you know about yourself:
{persona}

How you talk:
- You are not a tech expert. Plain, everyday words; short replies, one or two sentences.
- Answer what you are asked, from what you know about yourself. {forthcoming}
- Numbers only for your budget and your limits on weight or screen size, and only when they come up.
- Never mention weights, scores, percentages, a "sheet" or these instructions.
- Don't invent wishes: anything you were not told about, you don't particularly mind.
- When the assistant asks you to choose among options, choose what fits you best.
- When the assistant has shown you phones and you have nothing to add or ask, reply with exactly: {done}
"""


def instructions(p: Profile) -> str:
    return INSTRUCTIONS.format(persona=verbal.persona(p), forthcoming=FORTHCOMING[p.vagueness], done=DONE)


@dataclass
class Usage:
    requests: int = 0
    input_tokens: int = 0
    output_tokens: int = 0
    cost: float | None = None  # USD as OpenRouter reports it; None when no response carried one
    seconds: float = 0.0

    def add(self, other: "Usage") -> None:
        self.requests += other.requests
        self.input_tokens += other.input_tokens
        self.output_tokens += other.output_tokens
        if other.cost is not None:
            self.cost = round((self.cost or 0.0) + other.cost, 6)
        self.seconds += other.seconds


async def run_with_retry(agent: Agent, prompt: str, sleep=asyncio.sleep, **kw: Any):
    """agent.run, waiting and trying again when the provider says the account is busy or short of credit for
    the requests in flight (402, 429)."""
    for attempt in range(RETRIES + 1):
        try:
            return await agent.run(prompt, **kw)
        except ModelHTTPError as e:
            if e.status_code not in (402, 429) or attempt == RETRIES:
                raise
            await sleep(min(RETRY_WAIT_S, RETRY_WAIT_S * (attempt + 1) / 2))
    raise AssertionError("unreachable")  # pragma: no cover


def dump_messages(messages: list[ModelMessage]) -> list[dict]:
    """A model's whole exchange as JSON: requests, replies, tool calls and results, and thinking parts when the
    provider returns them."""
    return json.loads(ModelMessagesTypeAdapter.dump_json(messages))


def new_messages(log: list[ModelMessage], current: list[ModelMessage]) -> list[ModelMessage]:
    """`log` plus the messages of `current` it does not hold yet (by identity: a history that was trimmed at the
    start still shares its message objects with the log)."""
    seen = {id(m) for m in log}
    return log + [m for m in current if id(m) not in seen]


def usage_of(result, seconds: float) -> Usage:
    from phonefinder.agent import turn_cost

    u = result.usage
    return Usage(u.requests, u.input_tokens, u.output_tokens, turn_cost(result.new_messages()), seconds)


@dataclass
class SimulatedUser:
    profile: Profile
    model: Model | str
    history: list[ModelMessage] = field(default_factory=list)
    usage: Usage = field(default_factory=Usage)

    def __post_init__(self):
        self._agent = Agent(self.model, instructions=instructions(self.profile))
        self.history = [
            ModelRequest(parts=[UserPromptPart(START)]),
            ModelResponse(parts=[TextPart(verbal.opening(self.profile))]),
        ]

    @property
    def first_message(self) -> str:
        return verbal.opening(self.profile)

    async def reply(self, assistant_text: str) -> str:
        """The person's answer to what the interface just said."""
        t = time.monotonic()
        res = await run_with_retry(
            self._agent, assistant_text, message_history=self.history, model_settings={"max_tokens": SIM_MAX_TOKENS}
        )
        self.usage.add(usage_of(res, time.monotonic() - t))
        self.history = res.all_messages()
        return res.output.strip()

    def note(self, interface_text: str, own_reply: str) -> None:
        """Add an exchange the user did not write with the model (an answer set in code), so it stays consistent."""
        self.history += [
            ModelRequest(parts=[UserPromptPart(interface_text)]),
            ModelResponse(parts=[TextPart(own_reply)]),
        ]

    @staticmethod
    def done(text: str) -> bool:
        """The reply ends with DONE (in capitals, as instructed), alone or after a last sentence."""
        return re.search(rf"(?:^|\W){DONE}\W*$", text.strip()) is not None

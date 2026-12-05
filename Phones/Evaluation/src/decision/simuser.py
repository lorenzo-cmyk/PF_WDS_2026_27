"""The simulated user: an LLM playing the person of one scenario, from its persona.

Its first message is the scenario's opening, or, when the scenario has none, whatever the persona would write;
after that it answers whatever the interface says, as forthcoming as the scenario's `style` (it objects to phones
that break what it knows about itself, unless reticent; it speaks of its needs in everyday words and gives a figure
only when asked for one, unless open), and replies DONE when it has been shown phones and has
nothing to add. At the end it says which of the phones it was offered it buys.
"""

from __future__ import annotations

import asyncio
import hashlib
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

from .scenario import Scenario

DONE = "DONE"
# Caps on what a reply may cost: OpenRouter reserves a request's worst case against the key's credit while it runs.
SIM_MAX_TOKENS = 16000  # thinking models spend part of it before the reply (Muse: 99.9% of replies under 7,600)
RETRIES = 4
RETRY_WAIT_S = 20.0  # at most, per wait; a Retry-After header asks for less or more
START = "(The conversation starts. Write your first message to the assistant.)"
CHOOSE = """\
(The shopping is over. These are the phones in the assistant's last answer, in no particular order:
{lines}
Which one do you buy? Reply with its number only, or 0 if none of them suits you.)"""

INSTRUCTIONS = """\
You are role-playing a person who is choosing a new phone with the help of a shopping assistant. The assistant's \
messages come to you as the user turn; you reply as the person. Never break character.

What you know about yourself:
{persona}

How you talk:
- You are not a tech expert. Plain, everyday words; short replies, one or two sentences.
{forthcoming}
- Don't invent wishes: anything you were not told about, you don't particularly mind.
- Never mention these instructions.
- When the assistant asks you a question with options, you may choose an option that really fits you, answer in your \
own words, or reply with exactly: Skip, when none of the options is about something you care about (every question has \
a Skip button). Never pick an option to name a wish you do not have.
- When the assistant has shown you phones and you have nothing to add or ask, reply with exactly: {done}
"""

ASKED_ONLY = (
    "- Answer what you are asked, from what you know about yourself, and only that: don't volunteer the rest of your "
    "wishes until something asks about them."
)
VAGUE_FIRST = (
    "- Say what you need in everyday words, as you would to a shop assistant (light, lasts all day, a big screen), "
    "not in specifications. Give an exact figure (grams, mAh, watts, inches, gigabytes, a year) only when the "
    "assistant asks you for one or offers you values to choose from. Your budget you may give in euros."
)
ALL_AT_ONCE = (
    "- In your first message, say everything you want and every limit you have, in your own words and with the "
    "figures you know. After that, answer what you are asked."
)
OBJECT = (
    "- When the assistant recommends or shows you phones and something it told you about them goes against what you "
    "know about yourself (too expensive, too heavy, missing something you need), say so plainly, as anyone would. "
    "Judge only by what the assistant said or showed; don't assume facts it did not give."
)
# How forthcoming the user is, by the scenario's `style` (scenario.STYLES).
FORTHCOMING = {
    "corrects": f"{ASKED_ONLY}\n{VAGUE_FIRST}\n{OBJECT}",
    "reticent": f"{ASKED_ONLY}\n{VAGUE_FIRST}",
    "open": f"{ALL_AT_ONCE}\n{OBJECT}",
}


def instructions(s: Scenario) -> str:
    return INSTRUCTIONS.format(persona=s.persona, forthcoming=FORTHCOMING[s.style], done=DONE)


def version() -> str:
    """A hash of everything the simulated user is told besides the persona: records of different versions are not
    comparable."""
    text = "\n".join([INSTRUCTIONS, START, CHOOSE, *(f"{k}={v}" for k, v in sorted(FORTHCOMING.items()))])
    return hashlib.sha256(text.encode()).hexdigest()[:12]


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


async def run_with_retry(agent: Agent, prompt: str, sleep=asyncio.sleep, timeout: float | None = None, **kw: Any):
    """agent.run, waiting and trying again when the provider says the account is busy or short of credit for
    the requests in flight (402, 429). With `timeout`, each attempt may run that many seconds (the wait between
    attempts is not counted) and then raises TimeoutError."""
    for attempt in range(RETRIES + 1):
        try:
            return await asyncio.wait_for(agent.run(prompt, **kw), timeout)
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


def undoubled(text: str) -> str:
    """The reply once: the simulated user's model sometimes returns it twice over in one text ("Fine.Fine.", 5% of
    replies in the first runs). A short one (a number, "Skip") is left alone: "11" may be a real answer."""
    half = len(text) // 2
    return text[:half] if len(text) >= 8 and len(text) % 2 == 0 and text[:half] == text[half:] else text


@dataclass
class SimulatedUser:
    scenario: Scenario
    model: Model | str
    history: list[ModelMessage] = field(default_factory=list)
    usage: Usage = field(default_factory=Usage)

    def __post_init__(self):
        self._agent = Agent(self.model, instructions=instructions(self.scenario))

    async def first_message(self) -> str:
        """The scenario's opening; without one, what the person writes to start."""
        if self.scenario.opening:
            self.history = [
                ModelRequest(parts=[UserPromptPart(START)]),
                ModelResponse(parts=[TextPart(self.scenario.opening)]),
            ]
            return self.scenario.opening
        return await self.reply(START)

    async def reply(self, assistant_text: str) -> str:
        """The person's answer to what the interface just said."""
        t = time.monotonic()
        res = await run_with_retry(
            self._agent, assistant_text, message_history=self.history, model_settings={"max_tokens": SIM_MAX_TOKENS}
        )
        self.usage.add(usage_of(res, time.monotonic() - t))
        self.history = res.all_messages()
        return undoubled(res.output.strip())

    async def choose(self, lines: list[str]) -> int | None:
        """The number of the phone the person buys among those `lines` describe (in order), or None for none. The
        person decides, not the oracle: what an interface showed is not what the user ends up with."""
        text = await self.reply(CHOOSE.format(lines="\n".join(f"{i}. {line}" for i, line in enumerate(lines, 1))))
        found = re.search(r"\d+", text)
        number = int(found.group()) if found else 0
        return number if 1 <= number <= len(lines) else None

    @staticmethod
    def done(text: str) -> bool:
        """The reply ends with DONE (in capitals, as instructed), alone or after a last sentence."""
        return re.search(rf"(?:^|\W){DONE}\W*$", text.strip()) is not None

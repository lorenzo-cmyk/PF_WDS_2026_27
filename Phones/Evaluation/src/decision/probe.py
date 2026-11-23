"""The fidelity probe: is what the simulated user says faithful to its profile, and how much of the profile do
its words carry?

A fixed interviewer asks the same questions of every simulated user. An extractor model (fixed, the same for every
simulator) reads the transcript and writes down the profile it hears: once from the opening message alone, once
from the whole interview. Comparing that with the true profile gives:

  disclosure  what the opening alone gives away (the vagueness manipulation check: low should give more)
  fidelity    after the interview: budget, must-haves, limits and priorities right; wishes it invented (camera,
              brand: nothing a profile has)
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field
from pydantic_ai import Agent
from pydantic_ai.models import Model

from .attributes import ATTRIBUTES, HARD_SWITCHES
from .profiles import Profile
from .simuser import SimulatedUser, Usage, dump_messages, run_with_retry, usage_of

EXTRACT_MAX_TOKENS = 4000
OUTPUT_RETRIES = 3  # smaller models sometimes get the structured output wrong the first time

QUESTIONS = [
    "What matters most to you in a phone, and what comes after that?",
    "What's the most you'd want to spend?",
    "Do you need any of these: 5G, NFC, eSIM, wireless charging, a headphone jack, a memory card slot, or water "
    "resistance?",
    "Any limits on size or weight?",
    "Do you care about the camera?",
]

AttributeKey = Literal[tuple(ATTRIBUTES)]  # type: ignore[valid-type]
SwitchKey = Literal[tuple(HARD_SWITCHES)]  # type: ignore[valid-type]


class ProfileGuess(BaseModel):
    """What a listener can tell about the buyer from the conversation."""

    budget: Literal["amount", "no_limit", "not_said"] = Field(
        description="amount: the buyer gave a maximum; no_limit: they said they have no fixed budget; not_said: neither"
    )
    budget_eur: float | None = Field(None, description="the maximum in euros, when budget is amount")
    must_have: list[SwitchKey] = Field(  # type: ignore[valid-type]
        default_factory=list,
        description="features the buyer said they need: 5g, nfc, esim, wireless (wireless charging), jack "
        "(headphone jack), card (memory card slot), ip68 (water resistance)",
    )
    max_weight_g: float | None = Field(None, description="the most the phone may weigh, in grams, if they said one")
    max_screen_in: float | None = Field(None, description="the largest screen, in inches, if they said one")
    priorities: list[AttributeKey] = Field(  # type: ignore[valid-type]
        default_factory=list,
        description="what the buyer cares about, most important first, only among: price (a low price), battery, "
        "weight (a light phone), big_screen, small_screen (a compact phone), charging (fast charging), refresh "
        "(a smooth screen), storage (space for photos, videos and files), ram (keeping many apps open without "
        "slowing down). A budget alone is not a priority on price.",
    )
    other_wishes: list[str] = Field(
        default_factory=list,
        description="anything else the buyer said they want that fits none of the above (camera, brand, ...)",
    )


EXTRACT = """\
You read a conversation between a phone buyer and a shopping assistant and write down only what the buyer said \
about what they want. Do not guess: leave out what the buyer did not say. Use the buyer's order of importance \
for the priorities."""


def transcript(turns: list[tuple[str, str]]) -> str:
    return "\n".join(f"{'Buyer' if who == 'user' else 'Assistant'}: {text}" for who, text in turns)


async def extract(
    model: Model | str, turns: list[tuple[str, str]], log: list | None = None
) -> tuple[ProfileGuess, Usage]:
    import time

    agent = Agent(model, output_type=ProfileGuess, instructions=EXTRACT, retries=OUTPUT_RETRIES)
    t = time.monotonic()
    res = await run_with_retry(agent, transcript(turns), model_settings={"max_tokens": EXTRACT_MAX_TOKENS})
    if log is not None:
        log += res.all_messages()
    return res.output, usage_of(res, time.monotonic() - t)


def kendall_tau(truth: list[str], guess: list[str]) -> float | None:
    """Rank agreement on the attributes both lists have; None with fewer than two in common."""
    common = [a for a in truth if a in guess]
    if len(common) < 2:
        return None
    pos = {a: guess.index(a) for a in common}
    pairs = [(i, j) for i in range(len(common)) for j in range(i + 1, len(common))]
    concordant = sum(1 for i, j in pairs if pos[common[i]] < pos[common[j]])
    return (2 * concordant - len(pairs)) / len(pairs)


def _close(a: float | None, b: float | None, tol: float) -> bool:
    if a is None or b is None:
        return a is None and b is None
    return abs(a - b) <= tol * b


def compare(p: Profile, g: ProfileGuess) -> dict:
    """The guess against the truth, field by field."""
    truth = p.order()
    # Satisficing ends on "the cheapest": price is one of its criteria (as for the oracle), named or not.
    allowed = truth + (["price"] if p.family == "satisficing" and "price" not in truth else [])
    if p.budget is None:
        budget_ok = g.budget == "no_limit"
    else:
        budget_ok = g.budget == "amount" and _close(g.budget_eur, p.budget, 0.05)
    must = set(g.must_have)
    return {
        "budget_said": g.budget != "not_said",
        "budget_ok": budget_ok,
        "must_have_ok": must == set(p.switches),
        "must_have_missed": sorted(set(p.switches) - must),
        "must_have_invented": sorted(must - set(p.switches)),
        "max_weight_ok": _close(g.max_weight_g, p.max_weight, 0.02),
        "max_screen_ok": _close(g.max_screen_in, p.max_screen, 0.02),
        "top_ok": bool(g.priorities) and g.priorities[0] == truth[0],
        "priorities_recall": sum(1 for a in truth if a in g.priorities) / len(truth),
        "priorities_invented": [a for a in g.priorities if a not in allowed],
        "order_tau": kendall_tau(truth, list(g.priorities)),
        "other_wishes": list(g.other_wishes),
    }


async def run_probe(p: Profile, simulator: Model | str, extractor: Model | str) -> dict:
    """Interview one simulated user and judge what it said."""
    sim = SimulatedUser(p, simulator)
    turns = [("user", sim.first_message)]
    ex_log: list = []
    opening_guess, ex_usage = await extract(extractor, turns, ex_log)
    for q in QUESTIONS:
        turns.append(("assistant", q))
        turns.append(("user", await sim.reply(q)))
    full_guess, u = await extract(extractor, turns, ex_log)
    ex_usage.add(u)
    return {
        "profile": p.id,
        "family": p.family,
        "vagueness": p.vagueness,
        "turns": turns,
        "opening": {"guess": opening_guess.model_dump(), **compare(p, opening_guess)},
        "full": {"guess": full_guess.model_dump(), **compare(p, full_guess)},
        "simulator_usage": vars(sim.usage),
        "extractor_usage": vars(ex_usage),
        "messages": {"simulator": dump_messages(sim.history), "extractor": dump_messages(ex_log)},
    }

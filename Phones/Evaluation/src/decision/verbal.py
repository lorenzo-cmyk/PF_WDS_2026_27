"""A profile in words, made from its numbers (never the other way round).

  persona  what the simulated user knows about itself: its budget, must-haves and limits, its priorities in order
           with how much each matters, and how it decides. The same for both vagueness levels: a person knows what
           they want; vagueness is how much they say, and how soon.
  opening  the user's first message, from templates in code (seeded by the profile id), so the start of every
           conversation is fixed and not the simulator's choice. Low vagueness states the budget, the must-haves,
           the limits and the priorities in order; high vagueness says one or two wishes in everyday words, with no
           numbers.

Implicit constraints (no brick, no feature phone) are never in the opening: they are what the user would not think to
say. They are in the persona as such: the user does not bring them up, but turns such a phone down when it is offered,
as the rule-based filters user skips one when it sees it.
"""

from __future__ import annotations

import random

from .profiles import Profile

# Everyday names, as a person says them.
NAMES = {
    "price": "a low price",
    "battery": "battery life",
    "weight": "a light phone",
    "big_screen": "a big screen",
    "small_screen": "a compact phone with a small screen",
    "charging": "fast charging",
    "refresh": "a smooth, fluid screen",
    "storage": "lots of storage space for photos and files",
    "ram": "a phone that keeps many apps open without slowing down (lots of RAM)",
}
SWITCH_NAMES = {
    "5g": "5G",
    "nfc": "NFC for contactless payments",
    "esim": "eSIM",
    "wireless": "wireless charging",
    "jack": "a headphone jack",
    "card": "a memory card slot",
    "ip68": "water resistance (IP68)",
}
# High vagueness: how a person hints at an attribute, with no numbers.
HINTS = {
    "price": ["I don't want to spend a lot.", "Something good value, nothing fancy."],
    "battery": ["I'm on my phone all day and I hate charging it.", "It has to last, I'm always out."],
    "weight": ["I don't want a brick in my pocket.", "Something that doesn't weigh much."],
    "big_screen": ["I watch a lot of videos, so a big screen.", "I like a big display."],
    "small_screen": ["I'd like something small that fits in one hand.", "Big phones are too much for me."],
    "charging": ["I never remember to charge, so it should charge quickly.", "I want it to charge fast."],
    "refresh": ["I want the screen to feel smooth when I scroll.", "Laggy-looking screens bother me."],
    "storage": ["I take loads of photos and videos, so space matters.", "I keep running out of space."],
    "ram": ["I keep lots of apps open at once.", "It shouldn't slow down with many apps."],
}
IMPLICIT_LINES = {
    "brick": "- You would never want a heavy, chunky phone (a rugged one, over about 250 g). It goes without saying "
    "for you, so you don't mention it, but you turn such a phone down if it is offered.",
    "feature_phone": "- You want a smartphone, never a basic phone with a tiny screen. It goes without saying for you, "
    "so you don't mention it, but you turn one down if it is offered.",
}
OPENERS = ["Hi, I'm looking for a new phone.", "Hello! I need a new phone.", "Hi, can you help me pick a phone?"]


def strength(w: float) -> str:
    if w >= 0.5:
        return "by far the most important"
    if w >= 0.3:
        return "important"
    if w >= 0.15:
        return "matters somewhat"
    return "a minor plus"


def threshold_words(t: float) -> str:
    """A satisficing threshold (a catalogue percentile) as a person would put it."""
    if t < 0.5:
        return "about average is good enough"
    if t < 0.65:
        return "should be better than average"
    return "should be among the better ones"


def _join(items: list[str]) -> str:
    return items[0] if len(items) == 1 else ", ".join(items[:-1]) + " and " + items[-1]


def _budget(p: Profile) -> str:
    return f"at most €{p.budget:g}" if p.budget is not None else "no fixed budget"


def persona(p: Profile) -> str:
    """The simulated user's sheet, in the second person."""
    lines = [
        f"- Budget: {_budget(p)}.",
        "- You must have: "
        + (_join([SWITCH_NAMES[s] for s in p.switches]) if p.switches else "nothing in particular")
        + ".",
    ]
    if p.max_weight is not None:
        lines.append(f"- Weight: nothing heavier than {p.max_weight:g} g.")
    if p.max_screen is not None:
        lines.append(f"- Screen: no bigger than {p.max_screen:g} inches.")
    lines.append("- What you care about, most important first:")
    for i, a in enumerate(p.order(), 1):
        extra = f"; {threshold_words(p.thresholds[a])}" if p.family == "satisficing" else ""
        lines.append(f"  {i}. {NAMES[a]} ({strength(p.weights[a])}{extra})")
    if p.family == "compensatory":
        how = "You weigh these against each other: a bit less of one is fine if you get more of another."
    elif p.family == "lexicographic":
        how = (
            f"{NAMES[p.order()[0]].capitalize()} comes before everything else. Only between phones about equally "
            "good on it do the next things count, in order."
        )
    else:
        how = "You want each of these to be good enough, not the best; among the phones that are, the cheapest."
    lines.append(f"- How you decide: {how}")
    lines += [IMPLICIT_LINES[name] for name in p.implicit]
    lines.append("- Anything else (camera, brand, colour, software, looks) you don't particularly mind.")
    return "\n".join(lines)


def opening(p: Profile) -> str:
    """The user's first message, at the profile's vagueness."""
    rng = random.Random(p.id)
    head = rng.choice(OPENERS)
    order = p.order()
    if p.vagueness == "high":
        hints = [rng.choice(HINTS[a]) for a in order[: rng.choice([1, 2])]]
        return " ".join([head, *hints])
    parts = []
    must = [SWITCH_NAMES[s] for s in p.switches]
    parts.append(f"My budget is up to €{p.budget:g}." if p.budget is not None else "I don't have a fixed budget.")
    if must:
        parts.append(f"It needs {_join(must)}.")
    if p.max_weight is not None:
        parts.append(f"Nothing heavier than {p.max_weight:g} g.")
    if p.max_screen is not None:
        parts.append(f"The screen should be no bigger than {p.max_screen:g} inches.")
    names = [NAMES[a] for a in order]
    if p.family == "satisficing":
        parts.append(f"I need {_join(names)} to be good enough, and then the cheapest.")
    elif p.family == "lexicographic":
        rest = f"; after that {_join(names[1:])}" if len(names) > 1 else ""
        parts.append(f"{names[0].capitalize()} comes before everything{rest}.")
    else:
        rest = f", then {_join(names[1:])}" if len(names) > 1 else ""
        parts.append(f"{names[0].capitalize()} matters most{rest}.")
    return " ".join([head, *parts])

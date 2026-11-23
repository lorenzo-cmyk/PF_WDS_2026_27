"""A conversation between a simulated user and an interface, until the user is done, and what it showed.

An interface takes the user's turn and answers with text and UI events (Phone Finder's own events: picks, compare,
table, meter, question, ...). The simulated user cannot see a screen, so it reads the events rendered as text, with
the key specs a card, table or comparison shows. The phones an interface recommends count as shown, the same rule
for every arm: the phones of cards, tables and comparisons, and the phones a reply recommends in its text (read by
the `MentionReader`). A meter, a chart or combos recommend nothing. The profile's choice is the oracle's pick among
the phones shown; the dialogue records how many there were, to report beside the choice.

A turn that fails (the interface, the simulated user or the reader raises) ends the dialogue as an error, and keeps
what was shown until then.

The assistant's questions are answered like this:

  range question  on a field the profile has a hard number for (budget, maximum weight or screen): in code, the
                  slider set from the lowest stop to that number, the way the UI sends it. Otherwise the simulated
                  user answers in words.
  choice question the options are the model's own words, so the simulated user picks, in words.

A coded answer is not one of the simulated user's turns: `max_turns` counts only the turns it writes.
"""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from typing import Any, Protocol

from phonefinder.catalogue import SCALES, Catalogue

from .profiles import Profile
from .simuser import SimulatedUser, Usage, dump_messages

MAX_TURNS = 8  # user turns, the opening included


@dataclass
class Step:
    """What an interface answered to one user turn."""

    text: str
    events: list[dict]
    usage: dict = field(default_factory=dict)
    tool_calls: list[dict] = field(default_factory=list)
    error: str | None = None
    seconds: float = 0.0


class Interface(Protocol):
    name: str

    async def step(self, text: str, answer: dict | None) -> Step: ...


def shown_slugs(ev: dict) -> list[str]:
    """The phones one event puts in front of the user."""
    kind = ev.get("type")
    if kind in ("picks", "table", "mentions"):  # mentions: catalogue phones a reply recommends in its text
        return [i["slug"] for i in ev.get("items", [])]
    if kind == "compare":
        return [p["slug"] for p in ev.get("phones", [])]
    return []  # a meter places a phone the user asked about; a chart or combos recommend nothing


def _specs(f: dict) -> str:
    """The key facts a card, table row or comparison column shows, in words."""
    bits = [
        f'{f["screen"]:g}"' if f.get("screen") else None,
        f"{f['weight']:g} g" if f.get("weight") else None,
        f"{f['battery']:,} mAh" if f.get("battery") else None,
        f"{f['charging']:g} W" if f.get("charging") else None,
        f"{f['refresh']} Hz" if f.get("refresh") else None,
        f"{f['ram']:g}/{f['storage']:g} GB" if f.get("ram") and f.get("storage") else None,
        "5G" if f.get("5g") else None,
        "NFC" if f.get("nfc") else None,
    ]
    return ", ".join(b for b in bits if b)


def _phone_line(cat: Catalogue, slug: str, note: str | None = None) -> str:
    ph = cat.by_slug.get(slug)
    if ph is None:
        return f"- {slug}"
    price = ph.facts.get("price")
    head = f"- {ph.rec['name']}" + (f", from €{price:.0f}" if price is not None else "")
    specs = _specs(ph.facts)
    return head + (f" ({specs})" if specs else "") + (f": {note}" if note else "")


def render(cat: Catalogue, step: Step) -> str:
    """The interface's answer as the simulated user reads it: the text, then each component in words."""
    out = [step.text.strip()] if step.text.strip() else []
    for ev in step.events:
        kind = ev.get("type")
        if kind == "picks":
            more = ev.get("more") or {}
            tail = f"\n(a link shows all {more['count']} matching phones)" if more.get("count") else ""
            lines = "\n".join(_phone_line(cat, i["slug"], i.get("note")) for i in ev["items"])
            out.append(f"[Phone cards]\n{lines}{tail}")
        elif kind == "table":
            out.append("[Table of phones]\n" + "\n".join(_phone_line(cat, i["slug"]) for i in ev["items"]))
        elif kind == "compare":
            out.append("[Comparison table]\n" + "\n".join(_phone_line(cat, p["slug"]) for p in ev["phones"]))
        elif kind == "meter":
            what = f"[Meter: where it sits on {ev.get('label', '').lower()}]"
            sentence = f" {ev['sentence']}" if ev.get("sentence") else ""
            out.append(f"{what}{sentence}\n" + _phone_line(cat, ev["slug"]))
        elif kind == "chart":
            bars = ", ".join(f"{b['label']} {b.get('display', b['value'])}" for b in ev.get("bars", []))
            out.append(f"[Chart: {ev.get('title', '')}] {bars}")
        elif kind == "question":
            q = f"[Question] {ev.get('question', '')}"
            if ev.get("kind") == "choice":
                pick = "choose one or more" if ev.get("multiple") else "choose one"
                q += f" ({pick}: " + "; ".join(o["label"] for o in ev.get("options", [])) + ")"
            else:
                q += f" (a slider for {(ev.get('range') or {}).get('field', '')})"
            out.append(q)
        elif kind == "error":
            out.append(f"[Error] {ev.get('message', '')}")
    return "\n\n".join(out) or "(no answer)"


def coded_answer(p: Profile, question: dict) -> dict | None:
    """A range question answered from the profile's hard numbers, as the UI would send it; None when the profile has
    no number for that field (then the simulated user answers in words)."""
    if question.get("kind") != "range":
        return None
    fld = (question.get("range") or {}).get("field")
    limit = {"price": p.budget, "weight": p.max_weight, "screen": p.max_screen}.get(fld)
    if limit is None:
        return None
    return {"questionId": question.get("id", ""), "value": [SCALES[fld][0], limit]}


@dataclass
class Dialogue:
    profile: str
    interface: str
    turns: list[dict] = field(default_factory=list)  # {"role": "user"|"interface", ...}
    shown: list[str] = field(default_factory=list)
    end: str = "max_turns"  # done | max_turns | error
    questions: int = 0
    coded_answers: int = 0
    interface_usage: dict = field(default_factory=dict)
    simulator_usage: dict = field(default_factory=dict)
    seconds: float = 0.0
    messages: dict = field(default_factory=dict)  # every model's whole exchange, thinking included (see simuser)


def _add(total: dict, usage: dict) -> None:
    for k, v in usage.items():
        if isinstance(v, (int, float)):  # a cost of None (not reported) adds nothing
            total[k] = round(total.get(k, 0) + v, 6)


async def converse(cat: Catalogue, iface: Interface, sim: SimulatedUser, max_turns: int = MAX_TURNS) -> Dialogue:
    """Run the conversation: the user's opening, then turn after turn until DONE, an error or `max_turns` turns
    written by the simulated user."""
    t0 = time.monotonic()
    d = Dialogue(sim.profile.id, iface.name)
    text, answer, written = sim.first_message, None, 1
    try:
        for _ in range(2 * max_turns):  # coded answers do not count as turns; this bounds a loop of questions
            d.turns.append({"role": "user", "text": text, **({"answer": answer} if answer else {})})
            step = await iface.step(text, answer)
            _add(d.interface_usage, {**step.usage, "seconds": step.seconds})
            d.turns.append(
                {"role": "interface", "text": step.text, "events": step.events, "tool_calls": step.tool_calls}
                | ({"error": step.error} if step.error else {})
            )
            for ev in step.events:
                d.shown += [s for s in shown_slugs(ev) if s not in d.shown]
            if step.error:
                d.end = "error"
                break
            seen = render(cat, step)
            question = next((e for e in step.events if e.get("type") == "question"), None)
            answer = None
            if question:
                d.questions += 1
                answer = coded_answer(sim.profile, question)
            if answer is not None:
                d.coded_answers += 1
                text = _answer_words(question, answer)
                sim.note(seen, text)
                continue
            if written >= max_turns:
                break
            text = await sim.reply(seen)
            written += 1
            if sim.done(text):
                d.turns.append({"role": "user", "text": text})
                d.end = "done"
                break
    except Exception as e:  # pylint: disable=broad-exception-caught  # what was shown so far is still judged
        d.end = "error"
        d.turns.append({"role": "error", "text": f"{type(e).__name__}: {e}"})
    d.simulator_usage = vars(sim.usage) if isinstance(sim.usage, Usage) else dict(sim.usage)
    d.messages = {**(iface.messages() if hasattr(iface, "messages") else {}), "simulator": dump_messages(sim.history)}
    d.seconds = time.monotonic() - t0
    return d


def _answer_words(question: dict, answer: dict) -> str:
    from phonefinder.agent import answer_text

    return answer_text(answer, question)


def as_record(d: Dialogue, extra: dict[str, Any]) -> dict:
    return {**extra, **vars(d)}

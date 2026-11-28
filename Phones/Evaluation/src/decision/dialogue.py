"""A conversation between a simulated user and an interface, until the user is done, and what it showed.

An interface takes the user's turn and answers with text and UI events (Phone Finder's own events: picks, compare,
table, meter, question, ...). The simulated user cannot see a screen, so it reads the events rendered as text, with
the key specs a card, table or comparison shows, and answers in words, a question's controls included. The phones an
interface recommends count as shown, the same rule for every arm: the phones of cards, tables and comparisons, and
the phones a reply recommends in its text (read by the `MentionReader`). A meter, a chart or combos recommend
nothing. When the conversation ends, the user is asked which of the phones it was offered it buys: that is its choice,
which the oracle judges. It is offered every phone an interface recommended, by name only (what the interface said
and showed is in the conversation it remembers), the ones the catalogue does not hold too: a phone nobody sells here
is a phone the user could not buy, and counts as a wrong choice, not as one never made.

Everything an interface recommended is also kept as a flat list (`recommended`): every time a phone is put forward,
with the turn, where (a card, a table, a comparison, or the text of the reply), its position there, its brand and its
price, so that what an LLM recommends (its brands, its order) can be analysed without reading the conversation.

A turn that fails (the interface, the simulated user or the reader raises) ends the dialogue as an error, and keeps
what was shown until then.
"""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from typing import Any, Protocol

from phonefinder.catalogue import Catalogue

from .simuser import SimulatedUser, dump_messages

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

    async def step(self, text: str) -> Step: ...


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


@dataclass
class Dialogue:
    scenario: str
    interface: str
    turns: list[dict] = field(default_factory=list)  # {"role": "user"|"interface", ...}
    shown: list[str] = field(default_factory=list)
    end: str = "max_turns"  # done | max_turns | error
    questions: int = 0
    unavailable: list[str] = field(default_factory=list)  # phones recommended that the catalogue does not hold
    offered: list[dict] = field(default_factory=list)  # what the user chose among: {"name", "slug", "brand"}, in order
    recommended: list[dict] = field(default_factory=list)  # every phone put forward, see `offer`
    pick: str | None = None  # the catalogue phone the user buys, by slug; None for none
    pick_brand: str | None = None  # its brand (or, for a phone the catalogue does not hold, the one named, if known)
    pick_unavailable: str | None = None  # the name of the phone it buys when it is not in the catalogue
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
    d = Dialogue(sim.scenario.id, iface.name)
    try:
        text = await sim.first_message()
        for written in range(1, max_turns + 1):
            d.turns.append({"role": "user", "text": text})
            step = await iface.step(text)
            _add(d.interface_usage, {**step.usage, "seconds": step.seconds})
            d.turns.append(
                {"role": "interface", "text": step.text, "events": step.events, "tool_calls": step.tool_calls}
                | ({"error": step.error} if step.error else {})
            )
            for ev in step.events:
                offer(cat, d, ev, written - 1)
            if step.error:
                d.end = "error"
                break
            d.questions += sum(1 for e in step.events if e.get("type") == "question")
            if written == max_turns:
                break
            text = await sim.reply(render(cat, step))
            if sim.done(text):
                d.turns.append({"role": "user", "text": text})
                d.end = "done"
                break
        if d.end != "error" and d.offered:
            await pick(sim, d)
    except Exception as e:  # pylint: disable=broad-exception-caught  # what was shown so far is still judged
        d.end = "error"
        d.turns.append({"role": "error", "text": f"{type(e).__name__}: {e}"})
    d.simulator_usage = vars(sim.usage)
    d.messages = {**(iface.messages() if hasattr(iface, "messages") else {}), "simulator": dump_messages(sim.history)}
    d.seconds = time.monotonic() - t0
    return d


def offer(cat: Catalogue, d: Dialogue, ev: dict, turn: int = 0) -> None:
    """Note what one event offers the user, in the order it is written: the catalogue's phones it shows (`shown`),
    and the phones a reply names that the catalogue does not hold (`unavailable`: older, misnamed, or not sold on
    idealo). Every phone put forward is also a line of `recommended`: {turn, source, position, name, slug, brand,
    price, where, first}; `source` is the kind of event (`picks`, `table`, `compare`) or `mentions` for the text of
    the reply; `price` is the catalogue's (the one the reply states, for a phone it does not hold); `first` marks the
    first time the dialogue recommends that phone."""
    seen = {r["slug"] or r["name"] for r in d.recommended}

    def note(source: str, position: int, name: str, slug: str | None, brand: str | None, price, where: str) -> None:
        key = slug or name
        d.recommended.append(
            {"turn": turn, "source": source, "position": position, "name": name, "slug": slug, "brand": brand}
            | {"price": price, "where": where, "first": key not in seen}
        )
        seen.add(key)

    def catalogue_phone(slug: str, source: str, position: int) -> None:
        ph = cat.by_slug.get(slug)
        name, brand = (ph.rec["name"], ph.facts.get("brand")) if ph else (slug, None)
        note(source, position, name, slug, brand, ph.facts.get("price") if ph else None, "catalogue")
        if slug not in d.shown:
            d.shown.append(slug)
            d.offered.append({"name": name, "slug": slug, "brand": brand})

    if ev.get("type") != "mentions":
        for position, slug in enumerate(shown_slugs(ev)):
            catalogue_phone(slug, ev["type"], position)
        return
    for position, named in enumerate(ev["named"]):
        if named["where"] == "catalogue":
            for slug in named["slugs"]:
                catalogue_phone(slug, "mentions", position)
            continue
        note("mentions", position, named["name"], None, named.get("brand"), named.get("price_eur"), named["where"])
        if named["name"] not in d.unavailable:
            d.unavailable.append(named["name"])
            d.offered.append({"name": named["name"], "slug": None, "brand": named.get("brand")})


async def pick(sim: SimulatedUser, d: Dialogue) -> None:
    """Ask the user which of the phones it was offered it buys, and note it."""
    chosen = await sim.choose([o["name"] for o in d.offered])
    entry = d.offered[chosen - 1] if chosen else None
    d.pick = entry["slug"] if entry else None
    d.pick_brand = entry.get("brand") if entry else None
    d.pick_unavailable = entry["name"] if entry and entry["slug"] is None else None
    d.turns.append({"role": "user", "text": f"(buys: {entry['name'] if entry else 'none'})", "pick": True})


def as_record(d: Dialogue, extra: dict[str, Any]) -> dict:
    return {**extra, **vars(d)}

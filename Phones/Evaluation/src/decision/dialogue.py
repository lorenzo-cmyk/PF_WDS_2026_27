"""A conversation between a simulated user and an interface, until the user is done, and what it showed.

An interface takes the user's turn and answers with text and UI events (Phone Finder's own events: picks, compare,
table, meter, question, ...). The simulated user cannot see a screen, so it reads the events rendered as text, with
the key specs a card, table or comparison shows, and answers in words, a question's controls included. The phones an
interface recommends count as shown, the same rule for every arm: the phones of cards, tables and comparisons, and
the phones a reply recommends in its text (read by the `MentionReader`). A meter, a chart or combos recommend
nothing. When the conversation ends, the user is asked which of the phones of the interface's last answer it buys:
that is its choice, which the oracle judges. It is offered the phones that answer put forward (shuffled, with the
price when the answer gave one; what was said and shown before is in the conversation it remembers), the ones the
catalogue does not hold too: a phone nobody sells here is a phone the user could not buy, and counts as a wrong
choice, not as one never made. The phone the answer put first is the interface's own pick (`final`), judged too.

Everything an interface recommended is also kept as a flat list (`recommended`): every time a phone is put forward,
with the turn, where (a card, a table, a comparison, or the text of the reply), its position there, its brand and its
price, so that what an LLM recommends (its brands, its order) can be analysed without reading the conversation.

A turn that fails (the interface, the simulated user or the reader raises) ends the dialogue as an error, and keeps
what was shown until then.
"""

from __future__ import annotations

import random
import time
from dataclasses import dataclass, field
from typing import Any, Protocol

from phonefinder.catalogue import Catalogue

from . import names
from .simuser import SimulatedUser, dump_messages

MAX_TURNS = 16  # user turns, the opening included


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


# What the simulated user is shown must be what a person sees in the chat: the cards, tables and comparisons the
# frontend draws from the same catalogue, with the same rows, and the quick replies under the answer. The chat draws a
# pick as the compact card (name, the assistant's note, price: no date, status or spec rows), so a spec the assistant
# does not say is one the user does not know. Not the facts the oracle judges by.
# Bump this when `render` shows the user something else: records of two versions are not comparable.
RENDER_VERSION = "ui-6"
CELLS = (  # the chat's table columns (the frontend's CHAT_COLUMNS: not the chipset, memory, charging or refresh rate)
    ("released", "released"),
    ("price", "price"),
    ("battery", "battery"),
    ("screen", "screen"),
    ("weight", "weight"),
)
# The provider refusing for credit or load: the infrastructure's, not the interface's, failure. OpenRouter answers a key
# over its spending limit with a 403 ("Key limit exceeded", `key_limit`): that one is credit, any other 403 is not.
BUSY = (
    "ModelQuotaExceededError",
    "ModelRateLimitError",
    "status_code: 402",
    "status_code: 429",
    "Key limit exceeded",
    "key_limit",
)


def busy(error: str | None) -> bool:
    return bool(error) and any(b in error for b in BUSY)


def _card(cat: Catalogue, slug: str, note: str | None = None, version: dict | None = None) -> str:
    """A phone card as the chat draws it (the compact one): its name and price and the note the assistant wrote. The
    date, status and spec rows belong to the catalogue's full card, not to the chat's."""
    ph = cat.by_slug.get(slug)
    if ph is None:
        return f"- {slug}"
    price = f"{version['price']} ({version['label']})" if version else ph.card.get("price")
    return "\n".join(
        [f"- {ph.rec['name']}, {price}" if price else f"- {ph.rec['name']}", *([f"    {note}"] if note else [])]
    )


def _table_row(cat: Catalogue, item: dict) -> str:
    ph = cat.by_slug.get(item["slug"])
    cells = item.get("cells") or (ph.cells if ph else {})
    name = ph.rec["name"] if ph else item["slug"]
    return f"- {name}: " + ", ".join(f"{label} {cells[key]}" for key, label in CELLS if cells.get(key))


def _name(cat: Catalogue, slug: str) -> str:
    ph = cat.by_slug.get(slug)
    return ph.rec["name"] if ph else slug


def _picks(cat: Catalogue, ev: dict) -> str:
    more = ev.get("more") or {}
    tail = f"\n(a link shows all {more['count']} matching phones)" if more.get("count") else ""
    lines = "\n".join(_card(cat, i["slug"], i.get("note"), i.get("version")) for i in ev["items"])
    return f"[Phone cards]\n{lines}{tail}"


def _best(row: dict) -> int:
    """The column the comparison marks as better, if one is (the frontend's `best`)."""
    if not row.get("better") or not row.get("raw"):
        return -1
    vals = [x for x in row["raw"] if x is not None]
    if len(vals) < 2:
        return -1
    target = min(vals) if row["better"] == "low" else max(vals)
    return row["raw"].index(target) if row["raw"].count(target) == 1 else -1


def _compare_cells(row: dict) -> str:
    best, mark = _best(row), "lower" if row.get("better") == "low" else "higher"
    return " | ".join(
        ("Not listed" if v in (None, "") else str(v)) + (f" ({mark})" if i == best else "")
        for i, v in enumerate(row["values"])
    )


def _compare(cat: Catalogue, ev: dict) -> str:
    names = " | ".join(_name(cat, p["slug"]) for p in ev["phones"])
    rows = "\n".join(f"{row['label']}: {_compare_cells(row)}" for row in ev.get("rows", []))
    note = f"\n{ev['note']}" if ev.get("note") else ""
    return f"[Comparison table: {names}]\n{rows}{note}".rstrip()


def _meter(cat: Catalogue, ev: dict) -> str:
    value = f": {ev['value']}" if ev.get("value") else ""
    sentence = f". {ev['sentence']}" if ev.get("sentence") else ""
    return f"[Meter: where it sits on {ev.get('label', '').lower()}] {_name(cat, ev['slug'])}{value}{sentence}"


def _combos(cat: Catalogue, ev: dict) -> str:
    caps = ev.get("capabilities")
    text = ", ".join(f"{k}: {v}" for k, v in caps.items()) if isinstance(caps, dict) else str(caps)
    return f"[Network combinations: {_name(cat, ev['slug'])}] {text}"


def _question(cat: Catalogue, ev: dict) -> str:
    q = f"[Question] {ev.get('question', '')}"
    if ev.get("kind") == "choice":
        pick = "choose one or more" if ev.get("multiple") else "choose one"
        options = "; ".join(o["label"] + (f" ({o['hint']})" if o.get("hint") else "") for o in ev.get("options", []))
        return q + f" ({pick}: {options}; or Skip)"  # the chat's Skip button sits under every question
    return q + f" (a slider for {(ev.get('range') or {}).get('field', '')}; or Skip)"


def _versions(cat: Catalogue, ev: dict) -> str:
    """Each configuration's line as the page shows it (the products under it open when tapped): its price and detail,
    and the Amazon.it line where the phone has one."""
    lines = []
    for v in ev["versions"]:
        line = f"{v['label']}: " + (f"from {v['price']}, {v['detail']}" if "price" in v else v["detail"])
        if "amazon" in v:
            line += f" | Amazon.it: from {v['amazon']['price']}, {v['amazon']['detail']}"
        lines.append(line)
    return f"[Versions and prices: {_name(cat, ev['slug'])}]\n" + "\n".join(lines)


# Each component as it appears on the page, by the event that draws it.
RENDERERS = {
    "picks": _picks,
    "table": lambda cat, ev: "[Table of phones]\n" + "\n".join(_table_row(cat, i) for i in ev["items"]),
    "compare": _compare,
    "meter": _meter,
    "versions": _versions,
    "combos": _combos,
    "chart": lambda cat, ev: f"[Chart: {ev.get('title', '')}] "
    + ", ".join(f"{b['label']} {b.get('display', b['value'])}" for b in ev.get("bars", [])),
    "question": _question,
    "followups": lambda cat, ev: "[Quick replies] " + " | ".join(ev.get("items", [])),
    "error": lambda cat, ev: f"[Error] {ev.get('message', '')}",
}


def render(cat: Catalogue, step: Step) -> str:
    """The interface's answer as the simulated user reads it: the text, then each component as it appears on the page
    (the same cards, table and comparison rows, the quick replies under the answer)."""
    out = [step.text.strip()] if step.text.strip() else []
    out += [RENDERERS[ev["type"]](cat, ev) for ev in step.events if ev.get("type") in RENDERERS]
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
    offered: list[dict] = field(
        default_factory=list
    )  # every phone shown, in the order it appeared: {"name", "slug", "brand"}
    choices: list[dict] = field(default_factory=list)  # what the user chose among (see `final_set`), in no set order
    final: dict | None = None  # the first phone of the last answer that put phones forward: the interface's own pick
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
        if d.end != "error":
            d.choices, d.final = final_set(d)
            if d.choices:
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
    the reply; `price` is the one shown (a configuration's, when the event names one, else the catalogue's; the one
    the reply states, for a phone it does not hold); `first` marks the first time the dialogue recommends that phone."""
    seen = {r["slug"] or r["name"] for r in d.recommended}

    def note(source: str, position: int, name: str, slug: str | None, brand: str | None, price, where: str) -> None:
        key = slug or name
        d.recommended.append(
            {"turn": turn, "source": source, "position": position, "name": name, "slug": slug, "brand": brand}
            | {"price": price, "where": where, "first": key not in seen}
        )
        seen.add(key)

    def catalogue_phone(slug: str, source: str, position: int, shown_price: float | None = None) -> None:
        ph = cat.by_slug.get(slug)
        name, brand = (ph.rec["name"], ph.facts.get("brand")) if ph else (slug, None)
        price = shown_price if shown_price is not None else ph.facts.get("price") if ph else None
        note(source, position, name, slug, brand, price, "catalogue")
        if slug not in d.shown:
            d.shown.append(slug)
            d.offered.append({"name": name, "slug": slug, "brand": brand})

    if ev.get("type") != "mentions":
        # a card, row or column that names a configuration shows its price, not the phone's cheapest
        items = ev.get("phones", []) if ev.get("type") == "compare" else ev.get("items", [])
        shown = {i["slug"]: i["version"]["amount"] for i in items if isinstance(i, dict) and i.get("version")}
        for position, slug in enumerate(shown_slugs(ev)):
            catalogue_phone(slug, ev["type"], position, shown.get(slug))
        return
    for position, named in enumerate(ev["named"]):
        if named["where"] == "unknown" and (hit := shown_before(cat, d, named["name"])):
            named = {**named, "where": "catalogue", "slugs": [hit.slug], "brand": hit.brand}
        elif named["where"] == "unknown" and (of := names.version_of(named["name"], last_versions(d.turns))):
            named = {**named, "where": "catalogue", "slugs": [of], "brand": cat.by_slug[of].rec["brand"]}
        if named["where"] == "catalogue":
            for slug in named["slugs"]:
                catalogue_phone(slug, "mentions", position)
            continue
        note("mentions", position, named["name"], None, named.get("brand"), named.get("price_eur"), named["where"])
        if named["name"] not in d.unavailable:
            d.unavailable.append(named["name"])
            d.offered.append({"name": named["name"], "slug": None, "brand": named.get("brand")})


def last_versions(turns: list[dict]) -> dict | None:
    """The last `versions` event of a conversation (the products of one phone), if it showed any."""
    found = [e for t in turns for e in t.get("events") or () if e.get("type") == "versions"]
    return found[-1] if found else None


def shown_before(cat: Catalogue, d: Dialogue, name: str) -> names.Known | None:
    """The phone the conversation showed that a short name means ("Honor Lite": see `names.among`)."""
    shown = [
        names.Known(ph.rec["brand"], ph.rec["name"], slug, bool(ph.facts.get("5g")))
        for slug in d.shown
        if (ph := cat.by_slug.get(slug))
    ]
    return names.among(name, shown)


def final_set(d: Dialogue) -> tuple[list[dict], dict | None]:
    """What the user chooses among at the end: the phones of the last answer that put any forward, as a person would
    decide among what the chat finally recommended, not among everything that was ever on the screen (a long list of
    phones from every turn, the exploratory ones included, made the user buy none). The order is shuffled (the same
    for every arm facing the same set), so that the top of the list is not favoured; the phone the interface put first
    in that answer is `final`, its own pick."""
    if not d.recommended:
        return [], None
    last = max(r["turn"] for r in d.recommended)
    out, seen = [], set()
    for r in d.recommended:
        key = r["slug"] or r["name"]
        if r["turn"] == last and key not in seen:
            seen.add(key)
            out.append({"name": r["name"], "slug": r["slug"], "brand": r["brand"], "price": r["price"]})
    shuffled = list(out)
    random.Random(f"{d.scenario}|{'|'.join(sorted(seen))}").shuffle(shuffled)
    return shuffled, out[0]


def line(choice: dict) -> str:
    """A choice as the user reads it: the name and, when the answer gave one, the price."""
    price = choice.get("price")
    return f"{choice['name']}, €{price:g}" if price else choice["name"]


async def pick(sim: SimulatedUser, d: Dialogue) -> None:
    """Ask the user which of the phones of the last answer it buys, and note it."""
    chosen = await sim.choose([line(c) for c in d.choices])
    entry = d.choices[chosen - 1] if chosen else None
    d.pick = entry["slug"] if entry else None
    d.pick_brand = entry.get("brand") if entry else None
    d.pick_unavailable = entry["name"] if entry and entry["slug"] is None else None
    d.turns.append({"role": "user", "text": f"(buys: {entry['name'] if entry else 'none'})", "pick": True})


def as_record(d: Dialogue, extra: dict[str, Any]) -> dict:
    return {**extra, **vars(d)}

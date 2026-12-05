"""The UI the assistant can produce: a closed set of components, one tool each.

The assistant picks slugs, fields and short notes. Everything that is shown (cards, table
cells, slider scales and histograms, meters, combos) is filled in here from the catalogue, so a
number on screen is never typed by the model. Each builder returns one chat event, the same
events the scripted stub speaks, so the frontend renders them with the design system's
components: PhoneCard, ChatQuestion (RangeSlider / choices), CompareTable, PhoneTable,
SpecMeter, NetworkCombos, VersionsCard, BarChart (whose bars come from a query the assistant writes, run here).
"""

from __future__ import annotations

import math
from typing import Any, Literal
from urllib.parse import urlencode

from pydantic import BaseModel, Field

from . import format as fmt
from .datasheet import datasheet_groups
from .catalogue import (
    PRICES_GROUP,
    PRICES_GROUP_BOTH,
    SCALES,
    SORTS,
    SWITCHES,
    Catalogue,
    Phone,
    Query,
    UiError,
    card_of,
    configured,
    glance,
    price_group,
    search,
)
from .catalogue import versions as phone_versions

RangeField = Literal["price", "battery", "screen", "weight"]
Feature = Literal["5g", "nfc", "esim", "wireless", "jack", "card", "ip68", "oled"]
SortKey = Literal["released", "price", "battery", "screen", "weight", "ram", "storage", "charging", "refresh"]
ChartUnit = Literal["eur", "mAh", "g", "inches", "W", "Hz", "GB", "MP", "percent", "count"]


class Filters(BaseModel):
    """The catalogue filters (the same as the filter panel). Leave unset what the user did not ask for."""

    q: str | None = Field(None, description="Words in the brand or model name")
    price_min: float | None = None
    price_max: float | None = Field(None, description="EUR")
    brands: list[str] | None = None
    chipset_vendors: list[str] | None = Field(
        None,
        description=(
            "Chipset makers: Qualcomm, MediaTek, Unisoc, Google Tensor, Samsung Exynos, Apple Silicon, " "Huawei Kirin"
        ),
    )
    year_min: int | None = None
    year_max: int | None = None
    screen_min: float | None = Field(None, description="inches")
    screen_max: float | None = None
    weight_max: float | None = Field(None, description="grams")
    battery_min: float | None = Field(None, description="mAh")
    battery_max: float | None = None
    refresh_min: int | None = Field(None, description="Hz, at least")
    charging_min: int | None = Field(None, description="W, wired charging, at least")
    ram_min: int | None = Field(None, description="GB, at least")
    storage_min: int | None = Field(None, description="GB, at least")
    features: list[Feature] | None = None
    sort: SortKey = "released"
    dir: Literal["asc", "desc"] = "desc"

    def to_query(self) -> Query:
        return Query(
            q=self.q or "",
            price=(self.price_min, self.price_max),
            brand=self.brands or [],
            vendor=self.chipset_vendors or [],
            year=(self.year_min, self.year_max),
            screen=(self.screen_min, self.screen_max),
            weight=self.weight_max,
            battery=(self.battery_min, self.battery_max),
            refresh=self.refresh_min,
            charging=self.charging_min,
            ram=self.ram_min,
            storage=self.storage_min,
            features=[f for f in (self.features or []) if f in SWITCHES],
            sort=self.sort,
            dir=self.dir,
        )


class Pick(BaseModel):
    slug: str
    note: str = Field(
        max_length=200,
        description="One line, built only from values you read in the data, e.g. '6.3\", 186 g, 5,100 mAh'",
    )
    storage_gb: float | None = Field(
        None,
        description="The storage the user needs, at least (1 TB is 1024): the card then shows the cheapest "
        "configuration with at least that and its price, not the phone's cheapest. Set it whenever the user needs a "
        "storage size.",
    )
    ram_gb: float | None = Field(None, description="With storage_gb, when the user needs a RAM size too (at least)")


class Version(BaseModel):
    slug: str
    storage_gb: float = Field(description="The storage the user needs, at least (1 TB is 1024)")
    ram_gb: float | None = Field(None, description="When the user needs a RAM size too (at least)")


class Option(BaseModel):
    value: str = Field(max_length=40)
    label: str = Field(max_length=60)
    hint: str | None = Field(None, max_length=120, description="Optional one-line explanation")


def _phone(cat: Catalogue, slug: str) -> Phone:
    ph = cat.by_slug.get(slug)
    if not ph:
        raise UiError(f"Unknown slug {slug!r}. Use slugs from phones.slug (run_sql).")
    return ph


def _phones(cat: Catalogue, slugs: list[str], lo: int, hi: int, what: str) -> list[Phone]:
    seen: list[str] = []
    for s in slugs:
        if s not in seen:
            seen.append(s)
    if not lo <= len(seen) <= hi:
        raise UiError(f"{what} takes {lo} to {hi} different phones, got {len(seen)}.")
    return [_phone(cat, s) for s in seen]


def _versioned(phones: list[Phone], wanted: dict[str, tuple[float | None, float | None]]) -> list[tuple]:
    """Each phone as the configuration asked for it, (storage GB, RAM GB), with that configuration as shown, or as
    itself with None (its cheapest price, its largest memory)."""
    if unknown := set(wanted) - {ph.rec["slug"] for ph in phones}:
        raise UiError(f"A configuration names a phone not shown: {', '.join(sorted(unknown))}.")
    out = []
    for ph in phones:
        storage, ram = wanted.get(ph.rec["slug"], (None, None))
        if storage is None and ram is not None:
            raise UiError("ram_gb needs storage_gb: pass the configuration's storage too.")
        out.append(configured(ph, storage, ram) if storage is not None else (ph, None))
    return out


def _versions(versions: list[Version] | None) -> dict[str, tuple[float | None, float | None]]:
    return {v.slug: (v.storage_gb, v.ram_gb) for v in versions or []}


def picks_event(cat: Catalogue, picks: list[Pick], more: Filters | None = None) -> dict:
    phones = _phones(cat, [p.slug for p in picks], 1, 3, "show_picks")
    notes = {p.slug: p.note.strip() for p in picks}
    wanted = {p.slug: (p.storage_gb, p.ram_gb) for p in picks if p.storage_gb is not None or p.ram_gb is not None}
    items = [
        {"slug": ph.rec["slug"], "note": notes[ph.rec["slug"]], **({"version": v} if v else {})}
        for ph, v in _versioned(phones, wanted)
    ]
    ev: dict[str, Any] = {"type": "picks", "items": items}
    if more:
        q = more.to_query()
        total = search(cat, q, with_items=False)["total"]
        if total > len(phones):
            ev["more"] = {"count": total, "href": query_href(q)}
    return ev


MAX_QUESTION = 200


def _question_text(question: str) -> str:
    q = question.strip()
    if not q or len(q) > MAX_QUESTION:
        raise UiError(f"The question must be one to {MAX_QUESTION} characters.")
    return q


def range_question(question: str, field: RangeField, low: float | None, high: float | None, qid: str) -> dict:
    ev: dict[str, Any] = {
        "type": "question",
        "id": qid,
        "kind": "range",
        "question": _question_text(question),
        "range": {"field": field},
        "context": {"field": field},
    }
    if low is not None and high is not None:
        lo, hi = SCALES[field][0], SCALES[field][-1]
        if not (math.isfinite(low) and math.isfinite(high) and lo <= low <= high <= hi):
            raise UiError(f"`low` and `high` must satisfy {lo:g} <= low <= high <= {hi:g} for {field}.")
        ev["range"]["value"] = [low, high]
    return ev


def choice_question(question: str, options: list[Option], multiple: bool, qid: str) -> dict:
    if not 2 <= len(options) <= 5:
        raise UiError("ask_choice takes 2 to 5 options.")
    if len({o.value for o in options}) != len(options):
        raise UiError("Option values must be different.")
    return {
        "type": "question",
        "id": qid,
        "kind": "choice",
        "question": _question_text(question),
        "multiple": multiple,
        "options": [o.model_dump(exclude_none=True) for o in options],
        "context": {},
    }


def compare(cat: Catalogue, slugs: list[str], versions: list[Version] | None = None) -> dict:
    pairs = _versioned(_phones(cat, slugs, 2, 3, "compare"), _versions(versions))
    ev = compare_event([p for p, _ in pairs])
    for col, (_, v) in zip(ev["phones"], pairs):
        if v:
            col["version"] = v
    if any(v for _, v in pairs):
        ev["note"] = (
            "Prices are the lowest on idealo.it, of the configuration shown where one is named; otherwise RAM and "
            "storage are the largest configuration."
        )
    return ev


def table_event(
    cat: Catalogue, slugs: list[str], sort: SortKey | None, direction: str, versions: list[Version] | None = None
) -> dict:
    pairs = _versioned(_phones(cat, slugs, 1, 10, "show_table"), _versions(versions))
    if sort:
        fact = SORTS[sort]
        have = sorted(
            [pv for pv in pairs if pv[0].facts[fact] is not None],
            key=lambda pv: pv[0].facts[fact],
            reverse=direction != "asc",
        )
        pairs = have + [pv for pv in pairs if pv[0].facts[fact] is None]
    return {
        "type": "table",
        "items": [{**card_of(p), "cells": _cells(p.cells, v), **({"version": v} if v else {})} for p, v in pairs],
    }


def _cells(cells: dict, version: dict | None) -> dict:
    """A table row's cells; a configuration's price says which one it is, as the chat's table has no memory column."""
    return {**cells, "price": f"{version['price']} ({version['label']})"} if version else cells


METERS = {"price": "Price", "battery": "Battery", "screen": "Screen", "weight": "Weight"}


def meter_event(cat: Catalogue, slug: str, field: RangeField) -> dict:
    ph = _phone(cat, slug)
    m = next((g for g in glance(cat, ph) if g["label"] == METERS[field]), None)
    if not m:
        raise UiError(f"{ph.rec['name']} has no {field} in our data, so there is nothing to place.")
    return {"type": "meter", "slug": slug, "brand": ph.card["brand"], "name": ph.card["name"], **m}


def combos_event(cat: Catalogue, slug: str) -> dict:
    ph = _phone(cat, slug)
    caps = cat.combos.get(slug)
    if not caps:
        raise UiError(
            f"{ph.rec['name']} is not in the combos list (only {len(cat.combos)} of the catalogue's phones are)."
        )
    return {"type": "combos", "slug": slug, "brand": ph.card["brand"], "name": ph.card["name"], "capabilities": caps}


def versions_event(cat: Catalogue, slug: str, storage_gb: float | None = None, ram_gb: float | None = None) -> dict:
    """One phone's versions on idealo.it, and on Amazon.it where it has listings, as under the datasheet's price: every
    configuration, or the ones with the memory asked for (and "Other listings", where it may be). Values from the
    catalogue, never from the model."""
    ph = _phone(cat, slug)
    for name, size in (("storage_gb", storage_gb), ("ram_gb", ram_gb)):
        if size is not None and not (math.isfinite(size) and size > 0):
            raise UiError(f"`{name}` must be a size in GB above 0 (1 TB is 1024).")
    lines = phone_versions(ph, storage_gb, ram_gb)
    if not lines:
        raise UiError(f"{ph.rec['name']} has no memory configuration listed and no listing on idealo.it.")
    c = card_of(ph)
    return {
        "type": "versions",
        "slug": slug,
        "brand": c["brand"],
        "name": c["name"],
        "href": c["href"],
        "versions": lines,
    }


def versions_summary(ev: dict) -> str:
    """What the user was shown, for the model to quote: each line's price and each listing's, in both shops."""
    parts = []
    for v in ev["versions"]:
        head = f"{v['label']}: " + (f"from {v['price']}, {v['detail']}" if "price" in v else v["detail"])
        items = "; ".join(f"{l['name']} {l['price']} ({l['offers']})" for l in v.get("listings") or [])
        text = head + (f" [{items}]" if items else "")
        if "amazon" in v:
            shops = "; ".join(f"{l['name']} {l['price']} ({l['seen']})" for l in v["amazon"]["listings"])
            text += f" | Amazon.it: from {v['amazon']['price']}, {v['amazon']['detail']} [{shops}]"
        parts.append(text)
    return "Shown to the user, " + ev["brand"] + " " + ev["name"] + ": " + " | ".join(parts)


def datasheet_rows(cat: Catalogue, slug: str, groups: list[str] | None = None) -> dict:
    """The app's own formatted datasheet rows ('Not listed' gaps omitted), to quote values exactly."""
    ph = _phone(cat, slug)
    want = {g.lower() for g in groups or []}
    every = [g for g in (price_group(ph),) if g] + datasheet_groups(
        ph.rec
    )  # the prices first, as under the datasheet's price
    out = {}
    for g in every:
        # the price group is asked for by either of its titles, whichever the phone's is
        asked = g["title"].lower() in want or (g["title"] == PRICES_GROUP_BOTH and PRICES_GROUP.lower() in want)
        if want and not asked:
            continue
        out[g["title"]] = {r["label"]: r["value"] for r in g.get("rows", [])}
    return {
        "slug": slug,
        "name": ph.rec["name"],
        "groups": out,
        "available_groups": [g["title"] for g in every],
    }


def query_href(q: Query) -> str:
    """The catalogue URL that applies the same filters (same parameters as the frontend)."""
    p: dict[str, str] = {}

    def rng(r):
        lo, hi = r
        return (
            f"{'' if lo is None else fmt.num(lo).replace(',', '')}-{'' if hi is None else fmt.num(hi).replace(',', '')}"
        )

    if q.q:
        p["q"] = q.q
    if q.price != (None, None):
        p["price"] = rng(q.price)
    if q.brand:
        p["brand"] = ",".join(q.brand)
    if q.year != (None, None):
        p["year"] = rng(q.year)
    if q.screen != (None, None):
        p["screen"] = rng(q.screen)
    if q.weight is not None:
        p["weight"] = fmt.num(q.weight).replace(",", "")
    if q.battery != (None, None):
        p["battery"] = rng(q.battery)
    if q.vendor:
        p["chip"] = ",".join(q.vendor)
    for key in ("refresh", "charging", "ram", "storage"):
        if getattr(q, key) is not None:
            p[key] = str(getattr(q, key))
    if q.features:
        p["f"] = ",".join(q.features)
    if q.sort != "released" or q.dir != "desc":
        p["sort"], p["dir"] = q.sort, q.dir
    return "/" + ("?" + urlencode(p) if p else "")


def compare_event(phones: list[Phone]) -> dict:
    def val(p: Phone, key: str):
        c, f, s = p.card, p.facts, p.card["specs"]
        if key == "Price":
            return c.get("price"), f["price"]
        if key == "Screen":
            return (s.get("screen") or {}).get("value"), None
        if key == "Refresh":
            return (f"{fmt.num(f['refresh'])} Hz" if f["refresh"] else None), None
        if key == "Weight":
            return (f"{fmt.num(f['weight'])} g" if f["weight"] else None), f["weight"]
        if key == "Battery":
            return (f"{fmt.num(f['battery'])} mAh" if f["battery"] else None), f["battery"]
        if key == "Wired charging":
            return (f"{fmt.num(f['charging'])} W" if f["charging"] else None), None
        if key == "Chipset":
            return (s.get("soc") or {}).get("value"), None
        if key == "RAM":
            return p.cells.get("ram"), f["ram"]
        if key == "Storage":
            return p.cells.get("storage"), f["storage"]
        if key == "Rear camera":
            return s.get("rearCamera"), None
        if key == "Front camera":
            return s.get("frontCamera"), None
        if key == "Date":
            return (
                ("Released " + c["released"])
                if c.get("released")
                else (("Announced " + c["announced"]) if c.get("announced") else None)
            ), None
        return None, None

    better = {"Price": "low", "Weight": "low", "Battery": "high", "RAM": "high", "Storage": "high"}
    rows = []
    for key in [
        "Price",
        "Screen",
        "Refresh",
        "Weight",
        "Battery",
        "Wired charging",
        "Chipset",
        "RAM",
        "Storage",
        "Rear camera",
        "Front camera",
        "Date",
    ]:
        vals = [val(p, key) for p in phones]
        row: dict[str, Any] = {"label": key, "values": [v[0] for v in vals]}
        if key in better:
            row["raw"] = [v[1] for v in vals]
            row["better"] = better[key]
        rows.append(row)
    return {
        "type": "compare",
        "phones": [
            {
                "slug": p.rec["slug"],
                "brand": p.card["brand"],
                "name": p.card["name"],
                "image": p.card.get("image"),
                "href": p.card["href"],
            }
            for p in phones
        ],
        "rows": rows,
        "note": "Prices are the lowest on idealo.it. RAM and storage are the largest configuration.",
    }


MIN_BARS, MAX_BARS = 2, 12
MAX_CHART_LABEL = 40


def _chart_value(v: float, unit: ChartUnit) -> str:
    """The bar's value as the app writes it: units with a space, euros in whole units, thousands with a comma."""
    if unit == "eur":
        return fmt.eur(v)
    if unit == "inches":
        return fmt.num(round(v, 2)) + '"'
    if unit == "percent":
        return fmt.num(round(v, 1)) + "%"
    if unit == "count":
        return fmt.num(round(v, 1))
    return f"{fmt.num(round(v, 1) if unit in ('g', 'GB') else round(v))} {unit}"


def chart_event(store: Any, title: str, sql: str, unit: ChartUnit, note: str | None = None) -> dict:
    """A bar chart of one query's result: the first column labels the bars, the second gives their values. The
    query runs here, on the same read-only store, so every number on the bars comes from the data."""
    title = (title or "").strip()
    if not title:
        raise UiError("show_chart needs a title that says what the bars measure, e.g. 'Average lowest price by brand'.")
    r = store.query(sql, max_rows=MAX_BARS + 1)
    if r.error:
        raise UiError(f"The chart's query failed: {r.error}")
    if len(r.columns) != 2:
        raise UiError(f"The chart's query must return two columns, a label then a number; it returned {r.columns}.")
    rows = r.rows
    if r.truncated or len(rows) > MAX_BARS or len(rows) < MIN_BARS:
        raise UiError(f"A chart shows {MIN_BARS} to {MAX_BARS} bars; the query returned {r.total or len(rows)} rows.")
    bars = []
    for label, v in rows:
        if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v) or v < 0:
            raise UiError(f"Every bar needs a number of zero or more; {label!r} has {v!r}. Filter out NULLs.")
        text = "Not listed" if label is None else str(label).strip()[:MAX_CHART_LABEL]
        bars.append({"label": text, "value": float(v), "display": _chart_value(float(v), unit)})
    ev: dict[str, Any] = {"type": "chart", "title": title[:80], "bars": bars}
    if note and note.strip():
        ev["note"] = note.strip()[:200]
    return ev

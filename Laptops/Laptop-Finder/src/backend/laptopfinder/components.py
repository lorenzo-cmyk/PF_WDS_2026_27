"""The UI the assistant can produce: a closed set of components, one tool each.

The assistant picks slugs, fields and short notes. Everything that is shown (cards, table
cells, slider scales and histograms, meters) is filled in here from the catalogue, so a
number on screen is never typed by the model. Each builder returns one chat event, the same
events the scripted stub speaks, so the frontend renders them with the design system's
components: the laptop card, ChatQuestion (RangeSlider / choices), CompareTable, the laptop table,
SpecMeter, VersionsCard, BarChart (whose bars come from a query the assistant writes, run here).
"""

from __future__ import annotations

import math
from dataclasses import replace
from typing import Any, Literal
from urllib.parse import urlencode

from pydantic import BaseModel, Field

from . import format as fmt
from .catalogue import (
    DEFAULT_DIR,
    DEFAULT_SORT,
    SCALES,
    SORTS,
    SWITCHES,
    Catalogue,
    Laptop,
    Query,
    UiError,
    glance,
    price_group,
    versions,
    search,
    sku_config_parts,
)
from .datasheet import datasheet_groups

RangeField = Literal["price", "battery", "screen", "weight"]
Feature = Literal["dgpu", "oled", "usb4", "hdmi", "card", "wifi7"]
Use = Literal["gaming", "creator", "ultraportable", "office", "2in1", "chromebook"]
SortKey = Literal["price", "perf", "battery", "screen", "weight", "ram", "storage", "refresh", "offers"]
ChartUnit = Literal["eur", "Wh", "kg", "inches", "Hz", "GB", "percent", "count"]


class Filters(BaseModel):
    """The catalogue filters (the same as the filter panel). Leave unset what the user did not ask for."""

    q: str | None = Field(None, description="Words in the brand, model, processor or graphics name")
    price_min: float | None = None
    price_max: float | None = Field(None, description="EUR")
    brands: list[str] | None = None
    cpu_makers: list[str] | None = Field(None, description="Processor makers: Intel, AMD, Apple, Qualcomm, MediaTek")
    uses: list[Use] | None = Field(None, description="Any of these uses (the filter panel's Use)")
    systems: list[str] | None = Field(None, description="System families: Windows, macOS, ChromeOS, Linux, None")
    screen_min: float | None = Field(None, description="inches")
    screen_max: float | None = None
    weight_max: float | None = Field(None, description="kg")
    battery_min: float | None = Field(None, description="Wh")
    battery_max: float | None = None
    refresh_min: int | None = Field(None, description="Hz, at least")
    ram_min: int | None = Field(None, description="GB, at least")
    storage_min: int | None = Field(None, description="GB, at least (1 TB is 1000)")
    cpu_class_min: int | None = Field(None, ge=1, le=4, description="Processor class, at least (1 Basic to 4 Top)")
    gpu_class_min: int | None = Field(None, ge=1, le=4, description="Graphics class, at least (1 Integrated to 4)")
    features: list[Feature] | None = None
    sort: SortKey = DEFAULT_SORT  # type: ignore[assignment]
    dir: Literal["asc", "desc"] = DEFAULT_DIR  # type: ignore[assignment]

    def to_query(self) -> Query:
        return Query(
            q=self.q or "",
            price=(self.price_min, self.price_max),
            brand=self.brands or [],
            vendor=self.cpu_makers or [],
            use=list(self.uses or []),
            os=self.systems or [],
            screen=(self.screen_min, self.screen_max),
            weight=self.weight_max,
            battery=(self.battery_min, self.battery_max),
            refresh=self.refresh_min,
            ram=self.ram_min,
            storage=self.storage_min,
            cpu=self.cpu_class_min,
            gpu=self.gpu_class_min,
            features=[f for f in (self.features or []) if f in SWITCHES],
            sort=self.sort,
            dir=self.dir,
        )


class Pick(BaseModel):
    slug: str
    note: str = Field(
        max_length=200,
        description="One line, built only from values you read in the data, e.g. '14\", 1.2 kg, 70 Wh'",
    )
    idealo_id: int | None = Field(
        None,
        description="The product you recommend (skus.idealo_id): the card then shows its configuration and price, "
        "not the laptop's cheapest. Set it whenever you recommend the laptop through one of its products.",
    )


class Version(BaseModel):
    slug: str
    idealo_id: int = Field(description="The product (skus.idealo_id)")


class Option(BaseModel):
    value: str = Field(max_length=40)
    label: str = Field(max_length=60)
    hint: str | None = Field(None, max_length=120, description="Optional one-line explanation")


def _laptop(cat: Catalogue, slug: str) -> Laptop:
    ph = cat.by_slug.get(slug)
    if not ph:
        raise UiError(f"Unknown slug {slug!r}. Use slugs from laptops.slug (run_sql).")
    return ph


def _laptops(cat: Catalogue, slugs: list[str], lo: int, hi: int, what: str) -> list[Laptop]:
    seen: list[str] = []
    for s in slugs:
        if s not in seen:
            seen.append(s)
    if not lo <= len(seen) <= hi:
        raise UiError(f"{what} takes {lo} to {hi} different laptops, got {len(seen)}.")
    return [_laptop(cat, s) for s in seen]


def picks_event(cat: Catalogue, picks: list[Pick], more: Filters | None = None) -> dict:
    laptops = _laptops(cat, [p.slug for p in picks], 1, 3, "show_picks")
    notes = {p.slug: p.note.strip() for p in picks}
    wanted = {p.slug: p.idealo_id for p in picks if p.idealo_id is not None}
    items = [
        {"slug": lp.rec["slug"], "note": notes[lp.rec["slug"]], **({"version": v} if v else {})}
        for lp, v in _versioned(laptops, wanted)
    ]
    ev: dict[str, Any] = {"type": "picks", "items": items}
    if more:
        q = more.to_query()
        total = search(cat, q, with_items=False)["total"]
        if total > len(laptops):
            ev["more"] = {"count": total, "href": query_href(q)}
    return ev


def configured(lp: Laptop, idealo_id: int) -> tuple[Laptop, dict]:
    """The laptop as one of its products: a copy whose price is that product's and whose RAM and storage are what
    idealo states for it (the laptop's own where it states none; an HDD alone is shown as one, and is no storage to
    sort or compare by, as in the catalogue), for a card, a comparison or a table row that recommends it; and the
    product as they show it, {label, price, amount}, the label being what idealo states of its configuration, or its
    name when it states neither RAM nor storage. The laptop's own card shows its cheapest product otherwise."""
    k = next((k for k in lp.rec["skus"] if k["id"] == idealo_id), None)
    if k is None:
        have = ", ".join(str(k["id"]) for k in lp.rec["skus"])
        raise UiError(f"{lp.rec['name']} has no product {idealo_id}. Its products (skus.idealo_id): {have}.")
    c = k.get("config") or {}
    facts = {**lp.facts, "price": k["price"], **{f: c[f + "_gb"] for f in ("ram", "storage") if c.get(f + "_gb")}}
    version = {
        "label": " · ".join(sku_config_parts(k)) if c.get("ram_gb") or c.get("storage_gb") else k["name"],
        "price": fmt.eur(k["price"]),
        "amount": k["price"],
    }
    card = {**lp.card, "price": version["price"]}
    hdd = c.get("storage_kind") == "HDD" and c.get("storage_gb")
    if hdd:
        facts["storage"] = None
    cells = fmt.table_cells(lp.rec, facts) | ({"storage": f"{fmt.gb_text(hdd)} HDD"} if hdd else {})
    return replace(lp, facts=facts, card=card, cells=cells), version


def _versioned(laptops: list[Laptop], wanted: dict[str, int]) -> list[tuple]:
    """Each laptop as the product asked for it, with that product as shown, or as itself with None."""
    if unknown := set(wanted) - {lp.rec["slug"] for lp in laptops}:
        raise UiError(f"A product names a laptop not shown: {', '.join(sorted(unknown))}.")
    return [configured(lp, wanted[lp.rec["slug"]]) if lp.rec["slug"] in wanted else (lp, None) for lp in laptops]


def _versions(versions: list[Version] | None) -> dict[str, int]:
    return {v.slug: v.idealo_id for v in versions or []}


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
    pairs = _versioned(_laptops(cat, slugs, 2, 3, "compare"), _versions(versions))
    ev = compare_event([p for p, _ in pairs])
    for col, (_, v) in zip(ev["laptops"], pairs):
        if v:
            col["version"] = v
    if any(v for _, v in pairs):
        ev["note"] = (
            "Prices are the lowest on idealo.it; where a product is named, its price, RAM and storage are that "
            "product's. Other specs are the datasheet's (Notebookcheck's); battery is in Wh, and a blank is a value "
            "the page does not give."
        )
    return ev


def table_event(
    cat: Catalogue, slugs: list[str], sort: SortKey | None, direction: str, versions: list[Version] | None = None
) -> dict:
    pairs = _versioned(_laptops(cat, slugs, 1, 10, "show_table"), _versions(versions))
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
        "items": [{**p.card, "cells": _cells(p.cells, v), **({"version": v} if v else {})} for p, v in pairs],
    }


def _cells(cells: dict, version: dict | None) -> dict:
    """A table row's cells; a configuration's price says which one it is, as the chat's table has no memory column."""
    return {**cells, "price": f"{version['price']} ({version['label']})"} if version else cells


METERS = {"price": "Price", "battery": "Battery", "screen": "Screen", "weight": "Weight"}


def meter_event(cat: Catalogue, slug: str, field: RangeField) -> dict:
    lp = _laptop(cat, slug)
    m = next((g for g in glance(cat, lp) if g["label"] == METERS[field]), None)
    if not m:
        raise UiError(f"{lp.rec['name']} has no {field} in our data, so there is nothing to place.")
    return {"type": "meter", "slug": slug, "brand": lp.card["brand"], "name": lp.card["name"], **m}


def versions_event(cat: Catalogue, slug: str) -> dict:
    """One laptop's configurations on idealo.it, as under the datasheet's price, with their products. Values from the
    catalogue, never from the model."""
    lp = _laptop(cat, slug)
    c = lp.card
    return {
        "type": "versions",
        "slug": slug,
        "brand": c["brand"],
        "name": c["name"],
        "href": c["href"],
        "versions": versions(lp.rec),
    }


def versions_summary(ev: dict) -> str:
    """What the user was shown, for the model to quote: each line's price and each product's."""
    parts = []
    for v in ev["versions"]:
        items = "; ".join(
            f"{k['name']} {k['price']} ({k['offers']}{', ' + k['note'] if k.get('note') else ''})"
            for k in v["listings"]
        )
        parts.append(f"{v['label']}: from {v['price']}, {v['detail']} [{items}]")
    return "Shown to the user, " + ev["brand"] + " " + ev["name"] + ": " + " | ".join(parts)


def datasheet_rows(cat: Catalogue, slug: str, groups: list[str] | None = None) -> dict:
    """The app's own formatted datasheet rows ('Not listed' gaps omitted), to quote values exactly."""
    lp = _laptop(cat, slug)
    want = {g.lower() for g in groups or []}
    every = [price_group(lp.rec), *datasheet_groups(lp.rec)]  # the versions first, as under the datasheet's price
    out = {
        g["title"]: {r["label"]: r["value"] for r in g["rows"]} for g in every if not want or g["title"].lower() in want
    }
    return {
        "slug": slug,
        "name": lp.rec["full_name"],
        "price": lp.card["price"],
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
    if q.screen != (None, None):
        p["screen"] = rng(q.screen)
    if q.weight is not None:
        p["weight"] = fmt.num(q.weight).replace(",", "")
    if q.battery != (None, None):
        p["battery"] = rng(q.battery)
    if q.vendor:
        p["chip"] = ",".join(q.vendor)
    if q.use:
        p["use"] = ",".join(q.use)
    if q.os:
        p["os"] = ",".join(q.os)
    for key in ("refresh", "ram", "storage", "cpu", "gpu"):
        if getattr(q, key) is not None and not (key in ("cpu", "gpu") and getattr(q, key) <= 1):
            p[key] = str(getattr(q, key))  # class 1 is every laptop: the panel has no such option, so no filter
    if q.features:
        p["f"] = ",".join(q.features)
    if q.sort != DEFAULT_SORT or q.dir != DEFAULT_DIR:
        p["sort"], p["dir"] = q.sort, q.dir
    return "/" + ("?" + urlencode(p) if p else "")


COMPARE_ROWS = (
    "Price",
    "Processor",
    "Graphics",
    "RAM",
    "Storage",
    "Screen",
    "Refresh",
    "Weight",
    "Battery",
    "Use",
)


def compare_event(laptops: list[Laptop]) -> dict:
    def val(p: Laptop, key: str):
        c, f, s = p.card, p.facts, p.card["specs"]
        if key == "Price":
            return c["price"], f["price"]
        if key == "Processor":
            return (s.get("cpu") or {}).get("value"), None
        if key == "Graphics":
            return (s.get("gpu") or {}).get("value"), None
        if key == "RAM":
            return p.cells.get("ram"), f["ram"]
        if key == "Storage":
            return p.cells.get("storage"), f["storage"]
        if key == "Screen":
            sc = s.get("screen") or {}
            return " · ".join(x for x in (sc.get("value"), sc.get("detail")) if x) or None, None
        if key == "Refresh":
            return p.cells.get("refresh"), None
        if key == "Weight":
            return p.cells.get("weight"), f["weight"]
        if key == "Battery":
            return p.cells.get("battery"), f["battery"]
        if key == "Use":
            return (fmt.use_labels(c["use"]) if c["use"] else None), None
        return None, None

    better = {"Price": "low", "Weight": "low", "Battery": "high", "RAM": "high", "Storage": "high"}
    rows = []
    for key in COMPARE_ROWS:
        vals = [val(p, key) for p in laptops]
        row: dict[str, Any] = {"label": key, "values": [v[0] for v in vals]}
        if key in better:
            row["raw"] = [v[1] for v in vals]
            row["better"] = better[key]
        rows.append(row)
    return {
        "type": "compare",
        "laptops": [
            {
                "slug": p.rec["slug"],
                "brand": p.card["brand"],
                "name": p.card["name"],
                "image": p.card.get("image"),
                "href": p.card["href"],
            }
            for p in laptops
        ],
        "rows": rows,
        "note": "Prices are the lowest on idealo.it. Specs are the datasheet's (Notebookcheck's); battery is in Wh, "
        "and a blank is a value the page does not give.",
    }


MIN_BARS, MAX_BARS = 2, 12
MAX_CHART_LABEL = 40


def _chart_value(v: float, unit: ChartUnit) -> str:
    """The bar's value as the app writes it: units with a space, euros in whole units, thousands with a comma."""
    if unit == "eur":
        return fmt.eur(v)
    if unit == "kg":
        return fmt.num(round(v, 2)) + " kg"
    if unit == "inches":
        return fmt.num(round(v, 2)) + '"'
    if unit == "percent":
        return fmt.num(round(v, 1)) + "%"
    if unit == "count":
        return fmt.num(round(v, 1))
    return f"{fmt.num(round(v, 1) if unit in ('Wh', 'GB') else round(v))} {unit}"


def chart_event(store: Any, title: str, sql: str, unit: ChartUnit, note: str | None = None) -> dict:
    """A bar chart of one query's result: the first column labels the bars, the second gives their values. The
    query runs here, on the same read-only store, so every number on the bars comes from the data.
    """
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

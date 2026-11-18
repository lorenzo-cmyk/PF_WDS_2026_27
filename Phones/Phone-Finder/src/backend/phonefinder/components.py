"""The UI the assistant can produce: a closed set of components, one tool each.

The assistant picks slugs, fields and short notes. Everything that is shown (cards, table
cells, slider scales and histograms, meters, combos) is filled in here from the catalogue, so a
number on screen is never typed by the model. Each builder returns one chat event, the same
events the scripted stub speaks, so the frontend renders them with the design system's
components: PhoneCard, ChatQuestion (RangeSlider / choices), CompareTable, PhoneTable,
SpecMeter, NetworkCombos.
"""
from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field, field_validator

from . import format as fmt
from .catalogue import SORTS, SWITCHES, Catalogue, Phone, Query, glance, search
from .stub import compare_event, query_href

RangeField = Literal["price", "battery", "screen", "weight"]
Feature = Literal["5g", "nfc", "esim", "wireless", "jack", "card", "ip68"]
SortKey = Literal["released", "price", "battery", "screen", "weight", "ram", "storage", "charging", "refresh"]


class UiError(ValueError):
    """Bad arguments from the model; the message goes back to it so it can correct itself."""


class Filters(BaseModel):
    """The catalogue filters (the same as the filter panel). Leave unset what the user did not ask for."""
    q: str | None = Field(None, description="Words in the brand or model name")
    price_min: float | None = None
    price_max: float | None = Field(None, description="EUR")
    brands: list[str] | None = None
    year_min: int | None = None
    year_max: int | None = None
    screen_min: float | None = Field(None, description="inches")
    screen_max: float | None = None
    weight_max: float | None = Field(None, description="grams")
    battery_min: float | None = Field(None, description="mAh")
    battery_max: float | None = None
    refresh_min: int | None = Field(None, description="Hz, at least")
    ram_min: int | None = Field(None, description="GB, at least")
    storage_min: int | None = Field(None, description="GB, at least")
    features: list[Feature] | None = None
    sort: SortKey = "released"
    dir: Literal["asc", "desc"] = "desc"

    def to_query(self) -> Query:
        return Query(
            q=self.q or "", price=(self.price_min, self.price_max), brand=self.brands or [],
            year=(self.year_min, self.year_max), screen=(self.screen_min, self.screen_max), weight=self.weight_max,
            battery=(self.battery_min, self.battery_max), refresh=self.refresh_min, ram=self.ram_min,
            storage=self.storage_min, features=[f for f in (self.features or []) if f in SWITCHES],
            sort=self.sort, dir=self.dir,
        )


class Pick(BaseModel):
    slug: str
    note: str = Field(description="One line, built only from values you read in the data, e.g. '6.3\", 186 g, 5,100 mAh'")


class Option(BaseModel):
    value: str
    label: str
    hint: str | None = Field(None, description="Optional one-line explanation")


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


def picks_event(cat: Catalogue, picks: list[Pick], more: Filters | None = None) -> dict:
    phones = _phones(cat, [p.slug for p in picks], 1, 3, "show_picks")
    by = {p.slug: p.note.strip() for p in picks}
    ev: dict[str, Any] = {"type": "picks", "items": [{"slug": p.rec["slug"], "note": by[p.rec["slug"]]} for p in phones]}
    if more:
        q = more.to_query()
        total = search(cat, q, with_items=False)["total"]
        if total > len(phones):
            ev["more"] = {"count": total, "href": query_href(q)}
    return ev


def range_question(question: str, field: RangeField, low: float | None, high: float | None, qid: str) -> dict:
    ev: dict[str, Any] = {"type": "question", "id": qid, "kind": "range", "question": question.strip(),
                          "range": {"field": field}, "context": {"field": field}}
    if low is not None and high is not None:
        ev["range"]["value"] = [low, high]
    return ev


def choice_question(question: str, options: list[Option], multiple: bool, qid: str) -> dict:
    if not 2 <= len(options) <= 5:
        raise UiError("ask_choice takes 2 to 5 options.")
    if len({o.value for o in options}) != len(options):
        raise UiError("Option values must be different.")
    return {"type": "question", "id": qid, "kind": "choice", "question": question.strip(), "multiple": multiple,
            "options": [o.model_dump(exclude_none=True) for o in options], "context": {}}


def compare(cat: Catalogue, slugs: list[str]) -> dict:
    return compare_event(_phones(cat, slugs, 2, 3, "compare"))


def table_event(cat: Catalogue, slugs: list[str], sort: SortKey | None, direction: str) -> dict:
    phones = _phones(cat, slugs, 1, 10, "show_table")
    if sort:
        fact = SORTS[sort]
        have = sorted([p for p in phones if p.facts[fact] is not None], key=lambda p: p.facts[fact], reverse=direction != "asc")
        phones = have + [p for p in phones if p.facts[fact] is None]
    return {"type": "table", "items": [{**p.card, "cells": p.cells} for p in phones]}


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
        raise UiError(f"{ph.rec['name']} is not in the combos list (only about 300 phones are).")
    return {"type": "combos", "slug": slug, "brand": ph.card["brand"], "name": ph.card["name"], "capabilities": caps}


def datasheet_rows(cat: Catalogue, slug: str, groups: list[str] | None = None) -> dict:
    """The app's own formatted datasheet rows ('Not listed' gaps omitted), to quote values exactly."""
    ph = _phone(cat, slug)
    want = {g.lower() for g in groups or []}
    out = {}
    for g in fmt.datasheet_groups(ph.rec):
        if want and g["title"].lower() not in want:
            continue
        out[g["title"]] = {r["label"]: r["value"] for r in g.get("rows", [])}
    return {"slug": slug, "name": ph.rec["name"], "groups": out, "available_groups": [g["title"] for g in fmt.datasheet_groups(ph.rec)]}

"""The catalogue in memory: loading, filters, facets, histograms, sort.

Facets are computed on the filtered set as faceted search does it: each control's counts
and histogram apply every other filter in force, but not its own, so every number is what
the user would get by moving that control.

The unit is the laptop: a Notebookcheck page (its datasheet) with the idealo products matched to it as its versions
(`build.py`). Every laptop has a price, the cheapest of its products' that the matching is sure of; every technical
fact is the datasheet's. A spec the datasheet lacks is None in the facts, and a filter on that spec leaves the
laptop out (the panel says how many, `facets.missing`).
"""

from __future__ import annotations

import difflib
import json
import logging
import math
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable

from . import classes
from . import format as fmt
from .config import PER_PAGE, SCALES_FILE
from .datasheet import datasheet_groups

logger = logging.getLogger(__name__)

_S = json.loads(SCALES_FILE.read_text(encoding="utf-8"))
# Non-linear slider scales: values at equal distances along the track (RangeSlider README).
SCALES: dict[str, list[float]] = {k: _S[k]["stops"] for k in ("price", "battery", "screen", "weight")}
BINS_PER_SEGMENT = _S["binsPerSegment"]
THRESHOLDS: dict[str, list[int]] = _S["thresholds"]
FILTER_FACT = {
    "storage": "storage_any",
    "ram": "ram_any",
}  # the fact a threshold filter reads, when it is not the one of the same name
UNKNOWN_PASSES = ("cpu", "gpu")  # the thresholds a laptop with no value still passes
# Switches, by key: a laptop has it when its datasheet says so (a datasheet that does not list the ports has none).
SWITCHES = ["dgpu", "oled", "usb4", "hdmi", "card", "wifi7"]
SORTS = {  # key -> fact; every sort puts laptops without the value last
    "price": "price",
    "perf": "perf",
    "battery": "battery",
    "screen": "screen",
    "weight": "weight",
    "ram": "ram",
    "storage": "storage",
    "refresh": "refresh",
    "offers": "offers",
}
DEFAULT_SORT, DEFAULT_DIR = "offers", "desc"


@dataclass
class Laptop:
    rec: dict
    facts: dict
    card: dict
    cells: dict
    search: str  # "asus rog strix g16 intel core i9 geforce rtx 5070": brand, name, processor and graphics, lowercase
    compact: str  # the same without spaces and punctuation


@dataclass
class Catalogue:
    laptops: list[Laptop] = field(default_factory=list)
    by_slug: dict[str, Laptop] = field(default_factory=dict)
    brands: list[str] = field(default_factory=list)
    vendors: list[str] = field(default_factory=list)  # processor makers
    systems: list[str] = field(default_factory=list)  # system families
    vocabulary: list[str] = field(default_factory=list)  # every word of the search texts
    snapshot: str = ""  # the day of the idealo prices


def compact(s: str) -> str:
    """Lowercase, letters and digits only: "Zenbook S 14" -> "zenbooks14"."""
    return re.sub(r"[^a-z0-9+]", "", s.lower())


def matches(lp: "Laptop", words: list[str]) -> bool:
    """Search matches brand, model, processor and graphics: every word, spaces and punctuation aside
    ("rtx5070", "zenbook s 14", "core-ultra-7" all match)."""
    return (
        all(w in lp.search or (c := compact(w)) and c in lp.compact for w in words)
        or compact("".join(words)) in lp.compact
    )


def _ports(rec: dict) -> str:
    return " ".join(r["text"] for r in g_rows(rec) if r["label"] in ("Connections", "Networking")).lower()


def g_rows(rec: dict) -> list[dict]:
    return fmt.g(rec, "notebookcheck", "rows") or []


def _perf(cpu: int | None, gpu: int | None) -> int | None:
    """Performance, one number to sort by: the processor's class plus the graphics' (1 to 4 each, 1 when unknown)."""
    return None if cpu is None else cpu + (gpu or 1)


def _most(rec: dict, datasheet: float | None, key: str, skip_kind: str | None = None) -> float | None:
    """The most of a configuration value (`ram_gb`, `storage_gb`) a laptop is known to come with: the datasheet's, or
    an idealo product's. The filters match on this, because some datasheets give no value and the products do."""
    sizes = [datasheet] if datasheet else []
    sizes += [
        k["config"][key]
        for k in rec["skus"]
        if (k.get("config") or {}).get(key) and (skip_kind is None or k["config"].get("storage_kind") != skip_kind)
    ]
    return max(sizes) if sizes else None


def storage_any(rec: dict) -> float | None:
    """The most storage known: the datasheet's or a product's (an SSD, never an HDD alone)."""
    return _most(rec, fmt.g(rec, "specs", "storage", "gb"), "storage_gb", skip_kind="HDD")


def ram_any(rec: dict) -> float | None:
    return _most(rec, fmt.g(rec, "specs", "ram", "gb"), "ram_gb")


def os_any(rec: dict) -> set[str]:
    """The system families to filter on: the datasheet's, or when it names none, those of the products."""
    if rec.get("os_family"):
        return {rec["os_family"]}
    return {k["config"]["os_family"] for k in rec["skus"] if (k.get("config") or {}).get("os_family")}


def _facts(rec: dict) -> dict:
    g = fmt.g
    s = rec["specs"]
    ports = _ports(rec)
    cpu, gpu = g(s, "cpu", "class"), g(s, "gpu", "class")
    return {
        "brand": rec["brand"],
        "vendor": g(s, "cpu", "vendor"),
        "price": rec["idealo"]["price"],
        "offers": rec["idealo"]["offers"],
        "screen": g(s, "display", "inches"),
        "weight": s.get("weight_kg"),
        "battery": g(s, "battery", "wh"),
        "refresh": g(s, "display", "refresh_hz"),
        "ram": g(s, "ram", "gb"),
        "storage": g(s, "storage", "gb"),
        "storage_any": storage_any(rec),
        "ram_any": ram_any(rec),
        "os_any": os_any(rec),
        "cpu": cpu,
        "gpu": gpu,
        "perf": _perf(cpu, gpu),
        "use": set(rec.get("use", [])),
        "os": rec.get("os_family"),
        "dgpu": g(s, "gpu", "kind") == "dedicated",
        "oled": "OLED" in (g(s, "display", "panel") or "").upper(),
        "usb4": "usb4" in ports or "thunderbolt" in ports,
        "hdmi": "hdmi" in ports,
        "card": "card reader" in ports,
        "wifi7": "wi-fi 7" in ports or "802.11be" in ports,
    }


def laptop_of(rec: dict) -> Laptop:
    facts = _facts(rec)
    s = rec["specs"]
    text = " ".join(x for x in (rec["brand"], rec["name"], fmt.g(s, "cpu", "name"), fmt.g(s, "gpu", "name")) if x)
    return Laptop(
        rec=rec, facts=facts, card=fmt.card(rec), cells=fmt.table_cells(rec, facts),
        search=text.lower(), compact=compact(text),
    )  # fmt: skip


def load(data_dir: Path) -> Catalogue:
    """The catalogue: every laptop of `laptops.jsonl` (built by `build.py`: a datasheet with idealo products)."""
    cat = Catalogue()
    with open(data_dir / "laptops.jsonl", encoding="utf-8") as f:
        for line in f:
            if not line.strip():
                continue
            lp = laptop_of(json.loads(line))
            cat.laptops.append(lp)
            cat.by_slug[lp.rec["slug"]] = lp
    cat.brands = sorted({p.facts["brand"] for p in cat.laptops}, key=str.lower)
    cat.vendors = sorted({p.facts["vendor"] for p in cat.laptops if p.facts["vendor"]}, key=str.lower)
    cat.systems = sorted({o for p in cat.laptops for o in p.facts["os_any"]}, key=str.lower)
    cat.vocabulary = sorted({w for p in cat.laptops for w in re.findall(r"[a-z0-9+]+", p.search)})
    cat.snapshot = max((p.rec["idealo"]["snapshot"] for p in cat.laptops), default="")
    logger.info(
        "catalogue loaded from %s: %d laptops, %d idealo products, %d brands, prices of %s",
        data_dir, len(cat.laptops), sum(len(p.rec["skus"]) for p in cat.laptops), len(cat.brands), cat.snapshot,
    )  # fmt: skip
    return cat


# ---------------------------------------------------------------- query


@dataclass
class Query:
    q: str = ""
    price: tuple[float | None, float | None] = (None, None)
    brand: list[str] = field(default_factory=list)
    vendor: list[str] = field(default_factory=list)  # processor maker
    use: list[str] = field(default_factory=list)  # any of these uses
    os: list[str] = field(default_factory=list)  # any of these system families
    screen: tuple[float | None, float | None] = (None, None)
    weight: float | None = None  # kg, at most
    battery: tuple[float | None, float | None] = (None, None)  # Wh
    refresh: int | None = None
    ram: int | None = None
    storage: int | None = None
    cpu: int | None = None  # processor class, at least
    gpu: int | None = None  # graphics class, at least
    features: list[str] = field(default_factory=list)
    sort: str = DEFAULT_SORT
    dir: str = DEFAULT_DIR
    page: int = 1


def parse_range(s: str | None) -> tuple[float | None, float | None]:
    """'200-400', '200-', '-400' -> (lo, hi); missing ends mean no limit."""
    if not s or "-" not in s:
        return (None, None)
    lo, hi = s.split("-", 1)
    try:
        bounds = (float(lo) if lo else None, float(hi) if hi else None)
    except ValueError:
        return (None, None)
    if any(b is not None and not math.isfinite(b) for b in bounds):  # 'nan' and 'inf' parse as floats
        return (None, None)
    return bounds


def _in(v: float | None, r: tuple[float | None, float | None]) -> bool:
    if v is None:
        return False
    lo, hi = r
    return (lo is None or v >= lo) and (hi is None or v <= hi)


def predicates(q: Query) -> dict[str, Callable[[dict], bool]]:
    """One predicate per filter in force on the facts, keyed by the control it belongs to.
    The search words are not here: they match on the name, see `_fails`."""
    p: dict[str, Callable[[dict], bool]] = {}
    if q.price != (None, None):
        p["price"] = lambda f, r=q.price: _in(f["price"], r)
    if q.brand:
        bs = set(q.brand)
        p["brand"] = lambda f: f["brand"] in bs
    if q.vendor:  # keyed "chip", the frontend's name for the control (the `relax` keys are the frontend's)
        vs = set(q.vendor)
        p["chip"] = lambda f: f["vendor"] in vs
    if q.use:
        us = set(q.use)
        p["use"] = lambda f: bool(f["use"] & us)
    if q.os:
        oss = set(q.os)
        p["os"] = lambda f: bool(f["os_any"] & oss)
    if q.screen != (None, None):
        p["screen"] = lambda f, r=q.screen: _in(f["screen"], r)
    if q.weight is not None:
        p["weight"] = lambda f, w=q.weight: f["weight"] is not None and f["weight"] <= w
    if q.battery != (None, None):
        p["battery"] = lambda f, r=q.battery: _in(f["battery"], r)
    for key in ("refresh", "ram", "storage", "cpu", "gpu"):
        if threshold := getattr(q, key):
            # A laptop whose processor or graphics class is unknown stays: the class is read off a name, and a page
            # with no name must not drop out of "at least Performance".
            keep, fact = key in UNKNOWN_PASSES, FILTER_FACT.get(key, key)
            p[key] = lambda f, k=fact, t=threshold, keep=keep: (f[k] is None and keep) or (f[k] or 0) >= t
    for k in q.features:
        if k in SWITCHES:
            p[k] = lambda f, k=k: bool(f[k])
    return p


def _fails(lp: Laptop, words: list[str], preds: dict[str, Callable[[dict], bool]]) -> list[str]:
    """The controls whose filter this laptop fails (the search box is "q")."""
    out = []
    if words and not matches(lp, words):
        out.append("q")
    for k, fn in preds.items():
        if not fn(lp.facts):
            out.append(k)
    return out


def _pos(v: float, stops: list[float]) -> float:
    """Value -> track position in segments (0..len(stops)-1), as the RangeSlider's scale."""
    n = len(stops) - 1
    if v <= stops[0]:
        return 0.0
    if v >= stops[n]:
        return float(n)
    for i in range(n):
        if v <= stops[i + 1]:
            return i + (v - stops[i]) / (stops[i + 1] - stops[i])
    return float(n)


def histogram(values: list[float], stops: list[float]) -> list[int]:
    nb = (len(stops) - 1) * BINS_PER_SEGMENT
    bins = [0] * nb
    for v in values:
        bins[min(nb - 1, int(_pos(v, stops) * BINS_PER_SEGMENT))] += 1
    return bins


def did_you_mean(cat: Catalogue, q: Query) -> dict | None:
    """For a search that finds nothing: the same search with misspelt words replaced by the
    closest words in the catalogue's names, if that finds laptops (with the other filters too)."""
    words = q.q.lower().split()
    fixed = []
    for w in words:
        if w in cat.vocabulary or any(compact(w) in p.compact for p in cat.laptops):
            fixed.append(w)
            continue
        close = difflib.get_close_matches(w, cat.vocabulary, n=1, cutoff=0.75)
        fixed.append(close[0] if close else w)
    text = " ".join(fixed)
    if text == " ".join(words):
        return None
    n = search(cat, Query(**{**q.__dict__, "q": text, "page": 1}), with_items=False, suggest=False)["total"]
    return {"q": text, "count": n} if n else None


def _options(values: dict[str, int], labels: dict[str, str] | None = None) -> list[dict]:
    return sorted(
        ({"value": v, "label": (labels or {}).get(v, v), "count": c} for v, c in values.items()),
        key=lambda o: (-o["count"], o["label"].lower()),
    )


def search(cat: Catalogue, q: Query, with_items: bool = True, suggest: bool = True) -> dict:
    preds = predicates(q)
    words = q.q.lower().split()
    # Laptops by the filters they fail: none -> results; only one control's -> that control's facet base.
    results: list[Laptop] = []
    near: dict[str, list[Laptop]] = {}
    for lp in cat.laptops:
        f = _fails(lp, words, preds)
        if not f:
            results.append(lp)
        elif len(f) == 1:
            near.setdefault(f[0], []).append(lp)

    def base(key: str) -> list[Laptop]:
        return results + near.get(key, [])

    facets: dict[str, Any] = {}
    for key in ("price", "battery", "screen", "weight"):
        vals = [p.facts[key] for p in base(key) if p.facts[key] is not None]
        facets[key] = {"stops": SCALES[key], "bins": histogram(vals, SCALES[key])}
    # Laptops that match every other filter but have no value for a control's spec: a filter set on
    # that spec leaves them out (except the processor and graphics classes, which keep them), and the panel says
    # how many.
    facets["missing"] = {
        key: sum(1 for p in base(key) if p.facts[FILTER_FACT.get(key, key)] is None)
        for key in ("price", "battery", "screen", "weight", *THRESHOLDS)
    }

    def counts(key: str, fact: str, universe: list[str], many: bool = False) -> dict[str, int]:
        out = {v: 0 for v in universe}
        for p in base(key):
            for v in (p.facts[fact] if many else [p.facts[fact]]):
                if v in out:
                    out[v] += 1
        return out

    facets["brand"] = _options(counts("brand", "brand", cat.brands))
    facets["vendor"] = _options(counts("chip", "vendor", cat.vendors))
    facets["os"] = _options(counts("os", "os_any", cat.systems, many=True), {"None": "No system (FreeDOS)"})
    facets["use"] = _options(counts("use", "use", list(classes.USE_CASES), many=True), classes.USE_CASES)
    for key, steps in THRESHOLDS.items():
        b = base(key)
        keep, fact = key in UNKNOWN_PASSES, FILTER_FACT.get(key, key)
        facets[key] = {
            str(t): sum(1 for p in b if (p.facts[fact] is None and keep) or (p.facts[fact] or 0) >= t) for t in steps
        }
    facets["features"] = {k: sum(1 for p in base(k) if p.facts[k]) for k in SWITCHES}

    # For the empty state: how many laptops each filter would bring back if removed alone.
    relax = {k: len(results) + len(v) for k, v in near.items()}

    fact = SORTS.get(q.sort, SORTS[DEFAULT_SORT])
    desc = q.dir == "desc"
    have = [p for p in results if p.facts[fact] is not None]
    unsorted = [p for p in results if p.facts[fact] is None]
    have.sort(key=lambda p: p.facts[fact], reverse=desc)
    ordered = have + unsorted

    total = len(ordered)
    page_count = max(1, math.ceil(total / PER_PAGE))
    page = min(max(1, q.page), page_count)
    out: dict[str, Any] = {
        "total": total,
        "page": page,
        "pageCount": page_count,
        "perPage": PER_PAGE,
        "catalogueSize": len(cat.laptops),
        "facets": facets,
        "relax": relax,
        "didYouMean": did_you_mean(cat, q) if suggest and total == 0 and q.q.strip() else None,
    }
    if with_items:
        out["items"] = [{**p.card, "cells": p.cells} for p in ordered[(page - 1) * PER_PAGE : page * PER_PAGE]]
    return out


# ---------------------------------------------------------------- datasheet


def _share(values: list[float], v: float, below: bool) -> int:
    n = sum(1 for x in values if (x < v if below else x > v))
    return round(100 * n / len(values)) if values else 0


# Track ends of the meters whose spec has no slider scale of its own.
METER_RANGES = {"ram": (0, 64), "storage": (0, 2000)}
# At a glance, in order: three meters, or six when the laptop has the values for them, never a row of four or five.
GLANCE = (
    # fact, label, words for "below, above", what a laptop needs to be counted
    ("price", "Price", ("Cheaper than", "More expensive than"), "a price"),
    ("weight", "Weight", ("Lighter than", "Heavier than"), "a listed weight"),
    ("screen", "Screen", ("Smaller screen than", "Bigger screen than"), "a listed screen"),
    ("battery", "Battery", ("Smaller battery than", "Bigger battery than"), "a listed battery"),
    ("ram", "RAM", ("Less RAM than", "More RAM than"), "listed RAM"),
    ("storage", "Storage", ("Less storage than", "More storage than"), "listed storage"),
)
METER_TEXT = {"price": lambda lp: fmt.eur(lp.facts["price"])}


def glance(cat: Catalogue, lp: Laptop) -> list[dict]:
    """At a glance: the laptop's price, weight, screen, battery, RAM and storage placed against the whole
    catalogue. Three meters, or six when it has all six values (the page lays them out three to a row);
    with fewer than three values there is no glance."""
    out = []
    for key, label, words, need in GLANCE:
        v = lp.facts[key]
        if not v:
            continue
        vals = [p.facts[key] for p in cat.laptops if p.facts[key] is not None]
        lo, hi = METER_RANGES.get(key) or (SCALES[key][0], SCALES[key][-1])
        nb = 24
        bins = [0] * nb
        for x in vals:
            bins[min(nb - 1, max(0, int((min(max(x, lo), hi) - lo) / (hi - lo) * nb)))] += 1
        less, more = _share(vals, v, True), _share(vals, v, False)
        population = "laptops" if len(vals) == len(cat.laptops) else f"the {len(vals):,} laptops with {need}"
        # State the larger share, in the direction that reads as a fact.
        sentence = f"{words[0]} {more}% of {population}" if more >= less else f"{words[1]} {less}% of {population}"
        text = fmt.eur(v) if key == "price" else lp.cells[key]
        out.append({"label": label, "value": text, "at": v, "min": lo, "max": hi, "bins": bins, "sentence": sentence})
    return out[:6] if len(out) >= 6 else out[:3] if len(out) >= 3 else []


PRICE_NOTE_MONTHS = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")


def price_note(rec: dict) -> str:
    """Under the price: where it comes from, the day it was seen (prices change daily) and how many offers the
    cheapest version has."""
    i = rec["idealo"]
    y, m, d = (int(x) for x in i["snapshot"].split("-"))
    return (
        f"Lowest price on idealo.it, {d} {PRICE_NOTE_MONTHS[m - 1]} {y} · {i['offers']} offer{'s' * (i['offers'] != 1)}"
    )


def _listing(k: dict) -> dict:
    """One idealo product: its name as idealo writes it, its lowest price, how many offers idealo lists for it and its
    page on idealo.it, where those offers are (the shops themselves are not in our data)."""
    return {
        "name": k["name"],
        "price": fmt.eur(k["price"]),
        "offers": f"{k['offers']} offer{'s' * (k['offers'] != 1)}",
        **({"href": k["url"]} if k.get("url") else {}),
        **({"note": "Medium-confidence match to this datasheet"} if k.get("confidence") == "medium" else {}),
    }


def sku_config_parts(k: dict) -> list[str]:
    """ "16 GB RAM", "512 GB SSD", "Windows 11 Home": what idealo states of the product's configuration."""
    c = k.get("config") or {}
    return [
        x
        for x in (
            f"{fmt.gb_text(c['ram_gb'])} RAM" if c.get("ram_gb") else None,
            f"{fmt.gb_text(c['storage_gb'])} {c.get('storage_kind', 'SSD')}" if c.get("storage_gb") else None,
            (
                c.get("os")
                if c.get("os") and c.get("os_family") != "None"
                else "No operating system" if c.get("os") else None
            ),
        )
        if x
    ]


def versions(rec: dict) -> list[dict]:
    """The datasheet's list under the price: one line per idealo product matched to the laptop, cheapest first, each
    with its name as idealo writes it, its lowest price and its offers, and its page on idealo.it. Notebookcheck's
    datasheet is the laptop; idealo adds only the product's configuration (RAM, storage, system) to its line, when it
    states them. The line holding the laptop's cheapest product is marked `source`: the price above comes from it."""
    return [
        {
            "label": k["name"],
            "price": fmt.eur(k["price"]),
            "detail": " · ".join(
                x for x in (*sku_config_parts(k), f"{k['offers']} offer{'s' * (k['offers'] != 1)} on idealo.it") if x
            ),
            **({"source": True} if k["id"] == rec["idealo"]["id"] else {}),
            "listings": [_listing(k)],
        }
        for k in rec["skus"]
    ]


def price_group(rec: dict) -> dict:
    """The same lines as rows, for the assistant's get_datasheet."""
    return {
        "title": VERSIONS_GROUP,
        "rows": [{"label": v["label"], "value": f"from {v['price']}, {v['detail']}"} for v in versions(rec)],
    }


VERSIONS_GROUP = "Versions on idealo.it"


def datasheet(cat: Catalogue, lp: Laptop) -> dict:
    rec = lp.rec
    c = lp.card
    return {
        **{k: c[k] for k in ("slug", "brand", "name", "image", "price") if k in c},
        "fullName": rec["full_name"],
        "priceNote": price_note(rec),
        **({"priceUrl": rec["idealo"]["url"]} if rec["idealo"].get("url") else {}),
        "reviewUrl": rec["notebookcheck"]["url"],
        "use": rec.get("use", []),
        "versions": versions(rec),
        "glance": glance(cat, lp),
        "catalogueSize": f"{len(cat.laptops):,}",
        "groups": datasheet_groups(rec),
    }


class UiError(ValueError):
    """Bad arguments from the assistant: the message goes back to it so it can correct the call (components.py,
    agent.py)."""

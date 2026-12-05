"""The catalogue in memory: loading, filters, facets, histograms, sort.

Facets are computed on the filtered set as faceted search does it: each control's counts
and histogram apply every other filter in force, but not its own, so every number is what
the user would get by moving that control.
"""

from __future__ import annotations

import datetime as dt
import difflib
import json
import logging
import math
import re
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any, Callable

from . import format as fmt
from .datasheet import datasheet_groups
from .config import PER_PAGE, SCALES_FILE
from .amazon import AmazonSku, load as load_amazon
from .prices import Price, load as load_prices

logger = logging.getLogger(__name__)

_S = json.loads(SCALES_FILE.read_text(encoding="utf-8"))
# Non-linear slider scales: values at equal distances along the track (RangeSlider README).
SCALES: dict[str, list[float]] = {k: _S[k]["stops"] for k in ("price", "battery", "screen", "weight")}
BINS_PER_SEGMENT = _S["binsPerSegment"]
THRESHOLDS: dict[str, list[int]] = _S["thresholds"]
SWITCHES = ["5g", "nfc", "esim", "wireless", "jack", "card", "ip68", "oled"]
# The chipset filter's names for the datasheets' chipset vendors (the others, Qualcomm, MediaTek, Unisoc, stay).
CHIP_MAKERS = {"Google": "Google Tensor", "Exynos": "Samsung Exynos", "Apple": "Apple Silicon", "Kirin": "Huawei Kirin"}
NEW_DAYS = 90  # a phone is "new" for 90 days after its release


def is_new(ph: Phone, today: dt.date | None = None) -> bool:
    """Released within the last 90 days (NEW_DAYS). Worked out per request, so it stays true to the date."""
    if ph.released is None:
        return False
    return 0 <= ((today or dt.date.today()) - ph.released).days <= NEW_DAYS


def card_of(ph: Phone, today: dt.date | None = None) -> dict:
    """The phone's card props, with `new` when it is new."""
    return {**ph.card, "new": True} if is_new(ph, today) else ph.card


SORTS = {  # key -> fact; every sort puts phones without the value last
    "released": "date",
    "price": "price",
    "battery": "battery",
    "screen": "screen",
    "weight": "weight",
    "ram": "ram",
    "storage": "storage",
    "charging": "charging",
    "refresh": "refresh",
}


@dataclass
class Phone:
    rec: dict
    facts: dict
    card: dict
    cells: dict
    search: str  # "apple iphone 17": brand and name, lowercase
    compact: str  # "appleiphone17": the same without spaces and punctuation
    released: dt.date | None = None  # launch.status.released, when the dataset has it
    price: Price | None = None  # the lowest idealo price: every phone of the catalogue has one
    amazon: tuple[AmazonSku, ...] = ()  # its Amazon.it listings, cheapest first: an extra, most phones have none


@dataclass
class Catalogue:
    phones: list[Phone] = field(default_factory=list)
    by_slug: dict[str, Phone] = field(default_factory=dict)
    combos: dict[str, dict] = field(default_factory=dict)
    brands: list[str] = field(default_factory=list)
    vendors: list[str] = field(default_factory=list)  # chipset vendors
    vocabulary: list[str] = field(default_factory=list)  # every word of brand and model names


def compact(s: str) -> str:
    """Lowercase, letters and digits only: "Phone (3a) Pro" -> "phone3apro"."""
    return re.sub(r"[^a-z0-9+]", "", s.lower())


def matches(ph: "Phone", words: list[str]) -> bool:
    """Search matches brand and model name: every word, spaces and punctuation aside
    ("iphone17", "phone 3a pro", "galaxy-s25" all match)."""
    return (
        all(w in ph.search or (c := compact(w)) and c in ph.compact for w in words)
        or compact("".join(words)) in ph.compact
    )


def _chip_maker(rec: dict) -> str | None:
    """The chipset filter's name for the phone's chipset vendor: "Qualcomm", "Samsung Exynos", "Apple Silicon"..."""
    v = fmt.g(rec, "platform", "chipset", 0, "vendor")
    v = fmt.VENDOR.get(v, v)
    return CHIP_MAKERS.get(v, v) if v else None


def _facts(rec: dict, price: Price | None) -> dict:
    g = fmt.g
    internal = g(rec, "memory", "internal") or []
    rams = [fmt.size_gb(m.get("ram")) for m in internal if m.get("ram")]
    stos = [fmt.size_gb(m.get("storage")) for m in internal if m.get("storage")]
    rel = fmt.date_key(g(rec, "launch", "status", "released"))
    ratings = [r for i in g(rec, "body", "ingress") or [] for r in i["ratings"]]
    return {
        "brand": rec["brand"],
        "vendor": _chip_maker(rec),
        "price": price.amount if price else None,
        "year": g(rec, "launch", "announced", "date", "year"),
        "screen": g(rec, "display", "size", "inches"),
        "weight": g(rec, "body", "weight", 0, "grams"),
        "battery": g(rec, "battery", "type", 0, "mah"),
        "refresh": fmt.max_refresh(rec),
        "charging": fmt.wired_watts(rec),
        "ram": max(rams) if rams else None,
        "storage": max(stos) if stos else None,
        "date": rel or fmt.date_key(g(rec, "launch", "announced", "date")),
        "5g": "5G" in (g(rec, "network", "technologies") or []),
        "nfc": g(rec, "comms", "nfc", "present") is True,
        "esim": any("eSIM" in s["slots"] for s in g(rec, "body", "sim") or []),
        "wireless": any(c["method"] == "wireless" for c in g(rec, "battery", "charging") or []),
        "jack": g(rec, "sound", "jack_3_5mm") == "yes",
        "card": any(c.get("present") is True for c in g(rec, "memory", "card_slot") or []),
        # IP68 or better: dust tight (6) and immersion (8 or 9).
        "ip68": any(len(r) >= 4 and r[2] == "6" and r[3] in "89" for r in ratings),
        # OLED of any kind: AMOLED, Super AMOLED, LTPO OLED...
        "oled": "OLED" in (g(rec, "display", "type", "technology") or "").upper(),
    }


def load(data_dir: Path, prices_dir: Path, amazon_dir: Path | None = None) -> Catalogue:
    """The catalogue: the phones that have a price on idealo, with GSMArena's datasheets and the lowest idealo price.
    A phone with no valid idealo offer is left out altogether. The datasheets are the only source of technical
    facts; idealo gives the price and the offers and nothing else. `amazon_dir` (Prices' extra) adds each phone's
    Amazon.it listings, which are shown beside idealo's and are never its price nor what puts it in the catalogue."""
    cat = Catalogue()
    prices = load_prices(prices_dir)
    amazon = load_amazon(amazon_dir)
    with open(data_dir / "parsed" / "datasheets.jsonl", encoding="utf-8") as f:
        for line in f:
            if not line.strip():
                continue
            rec = json.loads(line)
            price = prices.get(rec["slug"])
            if price is None:
                continue
            facts = _facts(rec, price)
            ph = Phone(
                rec=rec,
                facts=facts,
                card=fmt.card(rec, facts["price"]),
                cells=fmt.table_cells(rec, facts),
                search=f"{rec['brand']} {rec['name']}".lower(),
                compact=compact(f"{rec['brand']} {rec['name']}"),
                released=fmt.as_date(fmt.g(rec, "launch", "status", "released")),
                price=price,
                amazon=amazon.get(rec["slug"], ()),
            )
            cat.phones.append(ph)
            cat.by_slug[rec["slug"]] = ph
    combos_file = data_dir / "parsed" / "combos.jsonl"
    if combos_file.exists():
        with open(combos_file, encoding="utf-8") as f:
            for line in f:
                if not line.strip():
                    continue
                row = json.loads(line)
                slug, caps = row.get("gsmarena_slug"), row.get("capabilities")
                # Only the generic capabilities block is read; operators are ignored.
                if slug in cat.by_slug and caps and slug not in cat.combos:
                    cat.combos[slug] = caps
    cat.brands = sorted({p.facts["brand"] for p in cat.phones}, key=str.lower)
    cat.vendors = sorted({p.facts["vendor"] for p in cat.phones if p.facts["vendor"]}, key=str.lower)
    cat.vocabulary = sorted({w for p in cat.phones for w in re.findall(r"[a-z0-9+]+", p.search)})
    logger.info(
        "catalogue loaded from %s: %d phones with a price (of %d priced), %d brands, %d with network combos, "
        "%d with Amazon.it listings",
        data_dir,
        len(cat.phones),
        len(prices),
        len(cat.brands),
        len(cat.combos),
        sum(1 for p in cat.phones if p.amazon),
    )
    return cat


# ---------------------------------------------------------------- query


@dataclass
class Query:
    q: str = ""
    price: tuple[float | None, float | None] = (None, None)
    brand: list[str] = field(default_factory=list)
    vendor: list[str] = field(default_factory=list)  # chipset vendor
    year: tuple[float | None, float | None] = (None, None)
    screen: tuple[float | None, float | None] = (None, None)
    weight: float | None = None  # at most
    battery: tuple[float | None, float | None] = (None, None)
    refresh: int | None = None
    charging: int | None = None  # W, wired, at least
    ram: int | None = None
    storage: int | None = None
    features: list[str] = field(default_factory=list)
    sort: str = "released"
    dir: str = "desc"
    page: int = 1


def parse_range(s: str | None) -> tuple[float | None, float | None]:
    """'200-400', '200-', '-400' -> (lo, hi); missing ends mean no limit."""
    if not s or "-" not in s:
        return (None, None)
    lo, hi = s.split("-", 1)
    try:
        return (float(lo) if lo else None, float(hi) if hi else None)
    except ValueError:
        return (None, None)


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
    if q.year != (None, None):
        p["year"] = lambda f, r=q.year: _in(f["year"], r)
    if q.screen != (None, None):
        p["screen"] = lambda f, r=q.screen: _in(f["screen"], r)
    if q.weight is not None:
        p["weight"] = lambda f, w=q.weight: f["weight"] is not None and f["weight"] <= w
    if q.battery != (None, None):
        p["battery"] = lambda f, r=q.battery: _in(f["battery"], r)
    if q.refresh:
        p["refresh"] = lambda f, t=q.refresh: (f["refresh"] or 0) >= t
    if q.charging:
        p["charging"] = lambda f, t=q.charging: (f["charging"] or 0) >= t
    if q.ram:
        p["ram"] = lambda f, t=q.ram: (f["ram"] or 0) >= t
    if q.storage:
        p["storage"] = lambda f, t=q.storage: (f["storage"] or 0) >= t
    for k in q.features:
        if k in SWITCHES:
            p[k] = lambda f, k=k: bool(f[k])
    if q.sort == "price":
        # A price sort leaves phones without a € price out (Phone Finder's brand book).
        p["sortprice"] = lambda f: f["price"] is not None
    return p


def _fails(ph: Phone, words: list[str], preds: dict[str, Callable[[dict], bool]]) -> list[str]:
    """The controls whose filter this phone fails (the search box is "q")."""
    out = []
    if words and not matches(ph, words):
        out.append("q")
    for k, fn in preds.items():
        if not fn(ph.facts):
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
    closest words in the catalogue's names, if that finds phones (with the other filters too)."""
    words = q.q.lower().split()
    fixed = []
    for w in words:
        if w in cat.vocabulary or any(compact(w) in p.compact for p in cat.phones):
            fixed.append(w)
            continue
        close = difflib.get_close_matches(w, cat.vocabulary, n=1, cutoff=0.75)
        fixed.append(close[0] if close else w)
    text = " ".join(fixed)
    if text == " ".join(words):
        return None
    n = search(cat, Query(**{**q.__dict__, "q": text, "page": 1}), with_items=False, suggest=False)["total"]
    return {"q": text, "count": n} if n else None


def search(cat: Catalogue, q: Query, with_items: bool = True, suggest: bool = True) -> dict:
    preds = predicates(q)
    words = q.q.lower().split()
    # Phones by the filters they fail: none -> results; only filters of one control -> that
    # control's facet base. A price sort counts with the price control (both need a € price).
    results: list[Phone] = []
    near: dict[str, list[Phone]] = {}
    for ph in cat.phones:
        f = set(_fails(ph, words, preds))
        if not f:
            results.append(ph)
        elif f <= {"price", "sortprice"}:
            key = "price+sort" if len(f) == 2 else next(iter(f))
            near.setdefault(key, []).append(ph)
        elif len(f) == 1:
            near.setdefault(next(iter(f)), []).append(ph)

    def base(*keys: str) -> list[Phone]:
        out = list(results)
        for k in keys:
            out += near.get(k, [])
        if "price" in keys and "sortprice" in keys:
            out += near.get("price+sort", [])
        return out

    facets: dict[str, Any] = {}
    for key in ("price", "battery", "screen", "weight"):
        b = base(key) if key != "price" else base("price", "sortprice")
        vals = [p.facts[key] for p in b if p.facts[key] is not None]
        facets[key] = {"stops": SCALES[key], "bins": histogram(vals, SCALES[key])}
    # Phones that match every other filter but have no value for a control's spec: a filter set on
    # that spec leaves them out, and the panel says how many.
    missing = {}
    for key in ("price", "battery", "screen", "weight", "year", *THRESHOLDS):
        b = base("price", "sortprice") if key == "price" else base(key)
        missing[key] = sum(1 for p in b if p.facts[key] is None)
    facets["missing"] = missing
    facets["price"]["unpriced"] = missing["price"]

    bb = base("brand")
    counts: dict[str, int] = {b: 0 for b in cat.brands}
    for p in bb:
        counts[p.facts["brand"]] += 1
    facets["brand"] = sorted(
        ({"value": b, "label": b, "count": c} for b, c in counts.items()),
        key=lambda o: (-o["count"], o["label"].lower()),
    )
    counts_v: dict[str, int] = {v: 0 for v in cat.vendors}
    for p in base("chip"):
        if p.facts["vendor"]:
            counts_v[p.facts["vendor"]] += 1
    facets["vendor"] = sorted(
        ({"value": v, "label": v, "count": c} for v, c in counts_v.items()),
        key=lambda o: (-o["count"], o["label"].lower()),
    )
    for key, steps in THRESHOLDS.items():
        b = base(key)
        facets[key] = {str(t): sum(1 for p in b if (p.facts[key] or 0) >= t) for t in steps}
    facets["features"] = {k: sum(1 for p in base(k) if p.facts[k]) for k in SWITCHES}

    # For the empty state: how many phones each filter would bring back if removed alone.
    relax = {k: len(results) + len(v) for k, v in near.items() if k not in ("sortprice", "price+sort")}

    fact = SORTS.get(q.sort, "date")
    desc = q.dir != "asc"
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
        "catalogueSize": len(cat.phones),
        "facets": facets,
        "relax": relax,
        # Phones hidden by a price sort because they have no € price.
        "hiddenBySort": len(near.get("sortprice", [])) if q.sort == "price" else 0,
        "didYouMean": did_you_mean(cat, q) if suggest and total == 0 and q.q.strip() else None,
    }
    if with_items:
        out["items"] = [{**card_of(p), "cells": p.cells} for p in ordered[(page - 1) * PER_PAGE : page * PER_PAGE]]
    return out


# ---------------------------------------------------------------- datasheet


def _share(values: list[float], v: float, below: bool) -> int:
    n = sum(1 for x in values if (x < v if below else x > v))
    return round(100 * n / len(values)) if values else 0


# Track ends of the meters whose spec has no slider scale of its own.
METER_RANGES = {"charging": (0, 120), "ram": (0, 16)}
# At a glance, in order: three meters, or six when the phone has the values for them, never a row of four or five.
GLANCE = (
    # fact, label, words for "below, above", what a phone needs to be counted
    ("price", "Price", ("Cheaper than", "More expensive than"), "a € price"),
    ("battery", "Battery", ("Smaller battery than", "Bigger battery than"), "a listed battery"),
    ("screen", "Screen", ("Smaller screen than", "Bigger screen than"), "a listed screen"),
    ("weight", "Weight", ("Lighter than", "Heavier than"), "a listed weight"),
    ("charging", "Charging", ("Slower wired charging than", "Faster wired charging than"), "a listed charging speed"),
    ("ram", "RAM", ("Less RAM than", "More RAM than"), "listed RAM"),
)


def glance(cat: Catalogue, ph: Phone) -> list[dict]:
    """At a glance: the phone's price, battery, screen, weight, wired charging and RAM placed against the whole
    catalogue. Three meters, or six when the phone has all six values (the page lays them out three to a row);
    with fewer than three values there is no glance."""
    out = []
    for key, label, words, need in GLANCE:
        v = ph.facts[key]
        if not v:
            continue
        vals = [p.facts[key] for p in cat.phones if p.facts[key] is not None]
        lo, hi = METER_RANGES.get(key) or (SCALES[key][0], SCALES[key][-1])
        nb = 24
        bins = [0] * nb
        for x in vals:
            bins[min(nb - 1, max(0, int((min(max(x, lo), hi) - lo) / (hi - lo) * nb)))] += 1
        less, more = _share(vals, v, True), _share(vals, v, False)
        population = (
            "phones" if len(vals) == len(cat.phones) and key != "price" else f"the {len(vals):,} phones with {need}"
        )
        # State the larger share, in the direction that reads as a fact.
        sentence = f"{words[0]} {more}% of {population}" if more >= less else f"{words[1]} {less}% of {population}"
        text = fmt.eur(v) if key == "price" else ph.cells[key]
        out.append({"label": label, "value": text, "at": v, "min": lo, "max": hi, "bins": bins, "sentence": sentence})
    return out[:6] if len(out) >= 6 else out[:3] if len(out) >= 3 else []


def price_note(ph: Phone) -> str | None:
    """Under the price: where it comes from and the day it was seen (prices change daily), how many offers the
    cheapest version has."""
    pr = ph.price
    if pr is None:
        return None
    return (
        f"Lowest price on idealo.it, {pr.snapshot.day} {pr.snapshot:%b %Y} · {pr.offers} offer{'s' * (pr.offers != 1)}"
    )


PRICES_GROUP = "Versions on idealo.it"  # as the datasheet heads the list
PRICES_GROUP_BOTH = "Versions on idealo.it and Amazon.it"  # ... when the phone has listings on Amazon.it too
OTHER_LISTINGS = "Other listings"
CONFIGURATION_UNKNOWN = "Configuration unknown"


def _mb(gb: float | None) -> int | None:
    """A size as Prices compares it: whole MB (its size_mb), so that both sides build the same key."""
    return None if gb is None else round(gb * 1024)


def _key(ram_gb: float | None, storage_gb: float | None) -> tuple[int | None, int | None]:
    """(RAM MB, storage MB). A RAM of 0 MB (under 512 KB) is none: Prices writes no ram_gb for it."""
    ram = _mb(ram_gb)
    return (ram or None, _mb(storage_gb))


def _configurations(ph: Phone) -> list[tuple[str, tuple]]:
    """The phone's memory configurations on GSMArena, in its order: (label, key), "256 GB · 8 GB RAM"."""
    out: dict[tuple, str] = {}
    for m in fmt.g(ph.rec, "memory", "internal") or []:
        if not m.get("storage"):
            continue
        label = fmt.size_text(m["storage"]) + (" · " + fmt.size_text(m["ram"]) + " RAM" if m.get("ram") else "")
        out.setdefault(_key(fmt.size_gb(m.get("ram")), fmt.size_gb(m["storage"])), label)
    return [(label, key) for key, label in out.items()]


def _listings(n: int) -> str:
    return f"{n} listing{'s' * (n != 1)}"


def _key_of(memory: tuple[float | None, float] | None) -> tuple[int | None, int | None] | None:
    return _key(*memory) if memory else None


def versions(ph: Phone, storage_gb: float | None = None, ram_gb: float | None = None) -> list[dict]:
    """The datasheet's list under the price: one line per memory configuration GSMArena lists, with the lowest price
    of the idealo products the matching found to be it (each colour, each edition), how many they are and the products
    themselves (`listings`: price, offers, page on idealo.it). A configuration with none has no price: "Not on
    idealo.it", or "No listing matched" when some products' configuration is unknown (it may be among them). Those
    close the list as one line, "Other listings" (idealo's listing of the model as a whole, mostly). A configuration
    the matching found that this datasheet lacks (Prices read another parse of it) gets its own line before them. The
    line holding the phone's cheapest product is marked `source`: the price above comes from it. The datasheet's only,
    not the catalogue's: a card shows the cheapest alone.

    The phone's Amazon.it listings, an extra beside idealo's, go on the same lines (`amazon`: its lowest price, how
    many and the listings themselves, with the day each was scraped): the line of the configuration the matching found
    them to be, and "Other listings" for the ones whose configuration is unknown. A configuration with none says
    nothing about Amazon.it: its listings cover few phones, so their absence is not news. They never decide the
    `source` line, nor which lines there are, but for a configuration only Amazon.it sells.

    `storage_gb` (and `ram_gb`) keep the configurations with that storage (and RAM), and "Other listings" only when one
    of them has no listing of its own, as it may be among those (the assistant's show_versions). `UiError` lists the
    phone's configurations when none fits.
    """
    skus = ph.price.skus if ph.price else ()
    cheapest = ph.price.idealo_id if ph.price else None
    groups: dict[tuple | None, list] = {}
    for k in skus:  # cheapest first: a group's first product is its cheapest
        groups.setdefault(_key_of(k.memory), []).append(k)
    shops: dict[tuple | None, list] = {}
    for a in ph.amazon:  # cheapest first too
        shops.setdefault(_key_of(a.memory), []).append(a)
    unknown, unknown_shops = groups.pop(None, []), shops.pop(None, [])
    placed = [(label, key, groups.pop(key, []), shops.pop(key, [])) for label, key in _configurations(ph)]
    # known, but not on this datasheet
    placed += [(_pair_label(*key), key, groups.get(key, []), shops.get(key, [])) for key in {**groups, **shops}]
    if storage_gb is not None or ram_gb is not None:
        kept = [p for p in placed if _fits(p[1], storage_gb, ram_gb)]
        if not kept:
            have = ", ".join(label for label, *_ in placed) or "none listed"
            raise UiError(f"{ph.rec['name']} has no configuration with that memory. Its configurations: {have}.")
        placed = kept
        if all(found for _, _, found, _ in placed):
            unknown = []  # what was asked for has its own listings: the unplaced ones are another matter
        if all(shop for _, _, _, shop in placed):
            unknown_shops = []
    # With listings of unknown configuration, an empty configuration may be among them: unmatched, not unsold.
    empty = NO_LISTING_MATCHED if unknown else NOT_ON_IDEALO
    out = [_version(label, found, empty, cheapest, amazon=shop) for label, _, found, shop in placed]
    if unknown or unknown_shops:
        detail = _listings(len(unknown)) + ", configuration unknown" if unknown else CONFIGURATION_UNKNOWN
        out.append(_version(OTHER_LISTINGS, unknown, empty, cheapest, detail, unknown_shops))
    return out


def configured(ph: Phone, storage_gb: float, ram_gb: float | None = None) -> tuple[Phone, dict]:
    """The phone as the cheapest of its configurations with at least that storage (and RAM), as the user needs it (a
    larger one may cost less): a copy whose price is that configuration's cheapest idealo product and whose RAM and
    storage are its own, for a card, a comparison or a table row that recommends it; and that configuration as they
    show it, {label, price, amount}. The phone's own card shows its cheapest product otherwise, which may be a smaller
    one, beside its largest RAM and storage. `UiError` lists the configurations on sale when none has enough memory."""

    def enough(memory: tuple) -> bool:
        ram, storage = _key_of(memory)
        return storage >= _mb(storage_gb) and (ram_gb is None or (ram is not None and ram >= _mb(ram_gb)))

    fit = [k for k in (ph.price.skus if ph.price else ()) if k.memory and enough(k.memory)]
    if not fit:
        sold = ", ".join(v["label"] for v in versions(ph) if "price" in v and v["label"] != OTHER_LISTINGS)
        raise UiError(f"idealo.it sells no {ph.rec['name']} with at least that memory. On sale: {sold or 'none'}.")
    k = fit[0]  # cheapest first
    ram, storage = k.memory
    facts = {**ph.facts, "price": k.amount, "storage": storage, "ram": ram}  # ram None: not known for this one
    version = {"label": _pair_label(*_key_of(k.memory)), "price": fmt.eur(k.amount), "amount": k.amount}
    card = {**ph.card, "price": version["price"]}
    return replace(ph, facts=facts, card=card, cells=fmt.table_cells(ph.rec, facts)), version


class UiError(ValueError):
    """Bad arguments from the assistant: the message goes back to it so it can correct the call (components.py,
    agent.py). Defined here, as versions() raises it too."""


def _fits(key: tuple, storage_gb: float | None, ram_gb: float | None) -> bool:
    """Whether a configuration (RAM MB, storage MB) has the storage and RAM asked for (in GB); what is not asked
    fits."""

    def same(have: int | None, want: float | None) -> bool:
        return want is None or (have is not None and have == _mb(want))

    ram, storage = key
    return same(storage, storage_gb) and same(ram, ram_gb)


def _size(mb: int) -> str:
    """1048576 -> '1 TB', 262144 -> '256 GB', 512 -> '512 MB', 4 -> '4 MB', as GSMArena writes sizes."""
    if mb >= 1024 * 1024:
        return f"{fmt.num(mb / 1024 / 1024)} TB"
    return f"{fmt.num(mb / 1024)} GB" if mb >= 1024 else f"{fmt.num(mb)} MB"


def _pair_label(ram_mb: int | None, storage_mb: int) -> str:
    """The label of a key (RAM MB, storage MB): its sizes are whole MB, so '4 MB', never '4.096 MB'."""
    return _size(storage_mb) + (f" · {_size(ram_mb)} RAM" if ram_mb is not None else "")


NOT_ON_IDEALO = "Not on idealo.it"
NO_LISTING_MATCHED = "No listing matched"  # idealo may sell it: among the Other listings, unrecognised


def _version(
    label: str, found: list, empty: str, cheapest: int | None, detail: str | None = None, amazon: list | tuple = ()
) -> dict:
    row: dict = {"label": label, "detail": detail or empty}
    if found:
        row = {
            "label": label,
            "price": fmt.eur(found[0].amount),
            "detail": detail or _listings(len(found)) + " on idealo.it",
            **({"source": True} if any(k.idealo_id == cheapest for k in found) else {}),
            "listings": [_listing(k) for k in found],
        }
    if amazon:
        row["amazon"] = {
            "price": fmt.eur(amazon[0].amount),
            "detail": _listings(len(amazon)) + " on Amazon.it",
            "listings": [_amazon_listing(a) for a in amazon],
        }
    return row


def _amazon_listing(a: AmazonSku) -> dict:
    """One Amazon.it listing: the seller's title, its price, the day it was scraped, and its page."""
    return {"name": a.title, "price": fmt.eur(a.amount), "seen": f"{a.seen.day} {a.seen:%b %Y}", "href": a.url}


def _listing(k) -> dict:
    """One idealo product of a configuration (a colour, an edition): its lowest price, how many offers idealo lists
    for it and its page on idealo.it, where those offers are (the shops themselves are not in our data)."""
    return {
        "name": k.name,
        "price": fmt.eur(k.amount),
        "offers": f"{k.offers} offer{'s' * (k.offers != 1)}",
        **({"href": k.url} if k.url else {}),
    }


def _price_value(v: dict) -> str:
    value = f"from {v['price']}, {v['detail']}" if "price" in v else v["detail"]
    return value + (f" · from {v['amazon']['price']}, {v['amazon']['detail']}" if "amazon" in v else "")


def price_group(ph: Phone) -> dict | None:
    """The same lines as rows, for the assistant's get_datasheet; the title says which shops they are from."""
    rows = [{"label": v["label"], "value": _price_value(v)} for v in versions(ph)]
    return {"title": PRICES_GROUP_BOTH if ph.amazon else PRICES_GROUP, "rows": rows} if rows else None


def datasheet(cat: Catalogue, ph: Phone) -> dict:
    groups = datasheet_groups(ph.rec)
    caps = cat.combos.get(ph.rec["slug"])
    if caps:
        at = next((i + 1 for i, gr in enumerate(groups) if gr["title"] == "Network"), 0)
        groups.insert(at, {"title": "Network combos", "combos": caps})
    c = ph.card
    return {
        **{k: c[k] for k in ("slug", "brand", "name", "released", "announced", "status", "image", "price") if k in c},
        **({"new": True} if is_new(ph) else {}),
        "fullName": ph.rec["name"],
        "priceNote": price_note(ph),
        **({"priceUrl": ph.price.url} if ph.price and ph.price.url else {}),
        "versions": versions(ph),
        "glance": glance(cat, ph),
        "catalogueSize": f"{len(cat.phones):,}",
        "groups": groups,
    }

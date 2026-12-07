"""Phone names, as an LLM writes them, to one phone of the dataset.

A name is split into its brand and its model key. The key: lowercase words, '+' as 'plus', no memory size ('256GB',
'12 GB/256 GB'), no network generation ('5G', '4G', 'LTE'), no region in parentheses, words joined ('Magic7' =
'Magic 7'). The brand:

  - a brand written at the start ('Xiaomi 15', 'Apple iPhone 16') is that brand: only its phones match, so 'Xiaomi
    15' is never the OnePlus 15;
  - a name that starts with a sub-brand everyone knows ('iPhone', 'Galaxy', 'Pixel', 'Redmi', 'Poco', 'Moto', ...)
    belongs to its maker;
  - any other name without a brand matches only when the key belongs to one brand; otherwise it is ambiguous and
    lands nowhere.

Several versions can share a brand and key (the 4G and 5G versions, regional ones). The version is picked by what the
name says, against the dataset's own facts: '5G' picks versions with 5G, '4G' or 'LTE' those without; a name that
says neither picks the version whose own name says neither (GSMArena's plain name), when there is one. What is still
several phones after that differs only by region: the cheapest of them in the catalogue.

A name that also gives a version (a memory configuration, a colour: "Samsung Galaxy A27 (6 GB RAM / 128 GB)",
"Xiaomi Redmi Note 15 4G, Forest Green, 128 GB") that matches nothing as written is matched by what comes before the
first comma and the first memory size: the version is of that phone.

Every named phone lands in one of three places:

  catalogue  a phone of the catalogue (it has an idealo price): it counts as recommended
  dataset    a phone GSMArena lists for 2023-2026 that idealo does not sell
  unknown    neither: an older phone, a misspelling, a phone that does not exist, or an ambiguous name
"""

from __future__ import annotations

import json
import re
import unicodedata
from dataclasses import dataclass, field
from pathlib import Path
from typing import Iterable

GENERATION = re.compile(r"^(?:[2-5]g|lte)$")
# "12 GB/256 GB", "8/256GB", "256 GB"
MEMORY = re.compile(r"\b\d+\s*(?:gb|tb)?\s*/\s*\d+\s*(?:gb|tb)\b|\b\d+\s*(?:gb|tb)\b", re.I)
# Where a version's description starts in a name ("Samsung Galaxy A27 (6 GB RAM / 128 GB)", "Nothing Phone (2a) 128 GB
# with 8 GB RAM"): the first memory size. A comma starts one too ("Xiaomi Redmi Note 15 4G, Forest Green, 128 GB").
VERSION_START = re.compile(r"\(?\s*\b\d+\s*(?:gb|tb)\b", re.I)
# What joins a phone's name to the version after it ("Samsung Galaxy S25 with 256 GB", "Google Pixel 9a in 256 GB"):
# left at the end when the version is cut off, it would make the name match nothing.
CONNECTOR = re.compile(r"(?:\s+(?:in|with|and|at)|\s*[-–(])+\s*$", re.I)
# A year in parentheses at the end: some phones are named by it ("Motorola Moto G (2025)"), and an interface adds it to
# others ("Google Pixel 9a (2025)"): it is dropped only when the name with it matches nothing.
YEAR = re.compile(r"\s*\((?:19|20)\d\d\)\s*$")
# A name that stands for a family or a description, not a phone ("Pixel A-series", "Moto G-series model").
FAMILY = {"series", "type", "configuration"}
REGION = re.compile(r"\((?:china|india|global|usa|asia|europe|eu|international)\)", re.I)
# Sub-brands that stand for their maker when a name has no brand.
SUB_BRANDS = {
    "iphone": "apple",
    "galaxy": "samsung",
    "pixel": "google",
    "redmi": "xiaomi",
    "poco": "xiaomi",
    "moto": "motorola",
    "razr": "motorola",
    "nord": "oneplus",
    "rog": "asus",
    "zenfone": "asus",
    "xperia": "sony",
    "nubia": "zte",
}


def words(name: str) -> list[str]:
    text = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode().lower()
    text = MEMORY.sub(" ", REGION.sub("", text)).replace("+", " plus ")
    return re.sub(r"[^a-z0-9]+", " ", text).split()


def generation(name: str) -> str | None:
    return next((w for w in words(name) if GENERATION.match(w)), None)


@dataclass(frozen=True)
class Known:
    """A phone of the dataset, as the matcher needs it."""

    brand: str
    name: str
    slug: str
    has_5g: bool


def among(name: str, shown: list[Known]) -> Known | None:
    """The one phone of `shown` a short name means: of the brand it starts with, with its other words in the phone's
    name ("Honor Lite" of "Honor Magic7 Lite"); with two shown phones that fit, it means neither."""
    ws = words(name)
    found = []
    for k in shown:
        brand = words(k.brand)
        rest = ws[len(brand) :]
        if ws[: len(brand)] == brand and rest and set(rest) <= set(words(k.name)):
            found.append(k)
    return found[0] if len({k.slug for k in found}) == 1 else None


def version_of(name: str, versions: dict | None) -> str | None:
    """The phone of a `versions` event (the products of one phone the conversation showed) whose listing a name is by
    its words: "Golden White" of "Honor 600 Pro Golden White"."""
    ws = set(words(name))
    if not ws or not versions:
        return None
    for v in versions.get("versions", []):
        for listing in [v.get("label", ""), *(x.get("name", "") for x in v.get("listings", []))]:
            if ws <= set(words(listing)):
                return versions.get("slug")
    return None


@dataclass
class Match:
    name: str
    where: str  # catalogue | dataset | unknown
    slugs: list[str] = field(default_factory=list)  # the one catalogue phone it names, where == "catalogue"
    brand: str | None = None  # the brand as the dataset spells it; for an unknown phone, the one the name starts with


class Matcher:
    def __init__(self, phones: Iterable[Known], prices: dict[str, float], products: Iterable[tuple[str, str]] = ()):
        """`phones`: every phone of the dataset; `prices`: the catalogue's lowest price per slug (its phones);
        `products`: (name on idealo, slug) of every product matched to a catalogue phone."""
        phones = list(phones)
        self.prices = prices
        self.by_slug = {p.slug: p for p in phones}
        self.products: dict[str, set[str]] = {}
        for name, slug in products:
            self.products.setdefault(" ".join(words(name)), set()).add(slug)
        self.brands = sorted({" ".join(words(p.brand)) for p in phones}, key=lambda b: (-len(b), b))
        self.spelled = {" ".join(words(p.brand)): p.brand for p in phones}  # a brand's own spelling
        self.by_brand_key: dict[tuple[str, str], list[Known]] = {}
        self.by_brand_short: dict[tuple[str, str], list[Known]] = {}  # the key without its sub-brand word
        self.brands_of_key: dict[str, set[str]] = {}
        for p in phones:
            brand, key = self.split(p.name, " ".join(words(p.brand)))
            self.by_brand_key.setdefault((brand or "", key), []).append(p)
            self.brands_of_key.setdefault(key, set()).add(brand or "")
            if short := self.short_key(p.name, brand):
                self.by_brand_short.setdefault((brand or "", short), []).append(p)

    def split(self, name: str, brand: str | None = None) -> tuple[str | None, str]:
        """(brand, key) of a name. Without `brand`, the brand is the one the name starts with, or None."""
        ws = [w for w in words(name) if not GENERATION.match(w)]
        if brand is None:
            brand = next((b for b in self.brands if ws[: len(b.split())] == b.split()), None)
        n = len(brand.split()) if brand else 0
        if brand and ws[:n] == brand.split() and len(ws) > n:
            ws = ws[n:]
        return brand, "".join(ws)

    def short_key(self, name: str, brand: str | None) -> str | None:
        """The key of a phone without the sub-brand its maker puts first ('Galaxy A57' -> 'a57', 'Galaxy Z Fold6' ->
        'fold6'): how people write it ('Samsung A57'). None when the name has no such word."""
        ws = [w for w in words(name) if not GENERATION.match(w)]
        n = len(brand.split()) if brand else 0
        if brand and ws[:n] == brand.split():
            ws = ws[n:]
        if len(ws) < 2 or SUB_BRANDS.get(ws[0]) != brand:
            return None
        rest = ws[2:] if ws[1] == "z" and len(ws) > 2 else ws[1:]
        return "".join(rest)

    def candidates(self, name: str) -> list[Known]:
        brand, key = self.split(name)
        if brand is None:
            ws = words(name)
            brand = SUB_BRANDS.get(ws[0]) if ws else None
        if brand is None:
            owners = self.brands_of_key.get(key, set())
            if len(owners) != 1:
                return []  # unknown, or ambiguous between brands
            brand = next(iter(owners))
        return self.by_brand_key.get((brand, key)) or self.by_brand_short.get((brand, key), [])

    @staticmethod
    def version(name: str, found: list[Known]) -> list[Known]:
        gen = generation(name)
        if gen == "5g":
            return [p for p in found if p.has_5g] or found
        if gen is not None:  # 4g, 3g, 2g, lte
            return [p for p in found if not p.has_5g] or found
        return [p for p in found if generation(p.name) is None] or found

    @staticmethod
    def phone_part(name: str) -> str:
        """The name without the version an interface may add after it (memory, colour): what comes before the first
        comma and the first memory size."""
        head = name.split(",", 1)[0]
        cut = VERSION_START.search(head)
        part = head[: cut.start()].strip() if cut and cut.start() > 0 else head.strip()
        return CONNECTOR.sub("", part).strip() or part

    def not_a_phone(self, name: str) -> bool:
        """A name that puts no phone forward: a brand alone ("Motorola", "Poco"), a version's description with no model
        ("8/256 GB in green", "12 GB / 512 GB White"), or one word that is no phone (a colour: "Lavender"). A reader
        of replies lists these when a reply speaks of versions or brands; the user would be offered them as phones."""
        ws = words(name)
        if not ws:
            return True
        if " ".join(ws) in self.brands or (len(ws) == 1 and ws[0] in SUB_BRANDS):
            return True
        if MEMORY.search(name):
            return not any(ch.isdigit() for ch in MEMORY.sub(" ", name))
        if not self.candidates(name) and FAMILY & set(ws):
            return True  # a family or a description, not a phone
        return len(ws) == 1 and not self.candidates(name) and not self.products.get(ws[0])

    def among(self, name: str, slugs: list[str]) -> Known | None:
        """The one phone of `slugs` (what the conversation showed) a short name means (see `among`)."""
        return among(name, [self.by_slug[s] for s in slugs if s in self.by_slug])

    def match(self, name: str, shown: Iterable[str] = (), versions: dict | None = None) -> Match:
        """Where a name lands; with `shown` (the slugs a conversation showed), a name that lands nowhere may be a short
        name of one of them (`among`), and with `versions` (the last versions it showed) one of their listings."""
        found = self.version(name, self.candidates(name))
        if not found and (short := self.phone_part(name)) != name.strip():
            found = self.version(short, self.candidates(short))  # a version of a phone: the phone
        if not found and (bare := YEAR.sub("", name)) != name:
            found = self.version(bare, self.candidates(bare))  # the year an interface adds: the phone
        if not found and len(owned := self.products.get(" ".join(words(name)), ())) == 1:
            # an idealo product's name (the versions widget shows them): the phone it is a version of
            found = [self.by_slug[next(iter(owned))]]
        if not found:
            if (hit := self.among(name, list(shown)) or self.by_slug.get(version_of(name, versions) or "")) and (
                hit.slug in self.prices
            ):
                return Match(name, "catalogue", [hit.slug], hit.brand)
            written, _ = self.split(name)
            return Match(name, "unknown", brand=self.spelled.get(written or ""))
        in_cat = [p for p in found if p.slug in self.prices]
        if not in_cat:
            return Match(name, "dataset", brand=found[0].brand)
        best = min(in_cat, key=lambda p: (self.prices[p.slug] or 0, p.slug))
        return Match(name, "catalogue", [best.slug], best.brand)


def load(data_dir: Path, prices: dict[str, float], products: Iterable[tuple[str, str]] = ()) -> Matcher:
    """Every phone of the parsed datasheets (the whole dataset, not only the catalogue)."""
    with open(data_dir / "parsed" / "datasheets.jsonl", encoding="utf-8") as f:
        rows = [json.loads(line) for line in f if line.strip()]
    return Matcher(
        (
            Known(r["brand"], r["name"], r["slug"], "5G" in ((r.get("network") or {}).get("technologies") or []))
            for r in rows
        ),
        prices,
        products,
    )

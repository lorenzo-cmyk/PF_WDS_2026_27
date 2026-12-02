"""Laptop names, as an LLM writes them, to one laptop of the catalogue.

A product's name on idealo (the assistant's versions widget shows them: "Acer TravelMate P6 TMP614-53-TCO-557Y") is
the laptop it is a version of, whatever the catalogue's own name for it says.

A name is cut into words, in order: lowercase ASCII, a short number stuck to a word split off ("Book3" as "Book 3"),
decimals kept whole ("13.8"), "Gen 12" as "g12", "14-inch" as "14", no memory size ("16 GB/512 GB"), no filler
("laptop", "notebook"). Notebookcheck's names are long and carry the model code ("ASUS ROG Strix G16 G614JV"), and an
LLM writes the part it knows, so a name is placed by its words:

  1. the same words, in any order, as a catalogue laptop: that laptop (the cheapest, if the catalogue has the page
     twice);
  2. its words are a run of the words of a catalogue laptop ("Dell XPS 13" in "Dell XPS 13 (2026) DX13260"): the
     laptop with the fewest words more. A run, not a scatter of words: "Aspire 5" is not "Aspire 17, Core 5", nor
     "IdeaPad 3" the "IdeaPad Duet 3". When several laptops tie ("MacBook Air M4": a 13" and a 15"), the name does not
     say which one: it lands nowhere;
  3. a run of the words of the name are all the words of a catalogue laptop, which only adds what the laptop does not
     say ("Lenovo Legion Pro 5 RTX 5070"): the one with the most words. A word that looks like a model code
     ("16ADR10", "G614JV": letters and digits, four or more characters) that the laptop does not have is another
     laptop, not an addition: no match.

The same is tried with the years left out of both sides ("MacBook Air 13 (M4, 2025)"), and, for a name written with
more than its model, with what follows its first comma or parenthesis left out, unless that is a model code the
laptop found does not have ("Zenbook 14 OLED (UX3405)" is not the UM3406KA).

Every named laptop lands in one of three places:

  catalogue  a laptop of the catalogue (it has an idealo price): it counts as recommended
  dataset    a laptop Notebookcheck's library lists (any year) that the catalogue does not hold: not on idealo.it or
             not matched to it; the library is read by its exact words only
  unknown    neither: a misspelling, a laptop that does not exist, one the library does not have, or a name that is
             too short or too general to say which
"""

from __future__ import annotations

import json
import re
import unicodedata
from dataclasses import dataclass, field
from pathlib import Path
from typing import Iterable

# "12 GB/256 GB", "8/256GB", "256 GB"
MEMORY = re.compile(r"\b\d+\s*(?:gb|tb)?\s*/\s*\d+\s*(?:gb|tb)\b|\b\d+\s*(?:gb|tb)\b", re.I)
INCHES = re.compile(r"(\d+(?:\.\d+)?)\s*(?:-\s*inch(?:es)?|\s+inch(?:es)?|\")", re.I)
GEN = re.compile(r"\bgen(?:eration)?\s*(\d+)\b")
YEAR = re.compile(r"^20\d\d$")
FILLER = frozenset({"laptop", "notebook", "pc"})
CODE = re.compile(r"(?=.*[a-z])(?=.*\d)[a-z0-9]{4,}")  # "g614jv", "16adr10": a model code
# Words that make another model of the same family when they follow its name ("XPS 13 Plus", "MacBook Air 13 M5" for
# a page that says no chip): a catalogue laptop whose name lacks them is not the laptop the name means. Elsewhere in a
# name they are a processor's ("Core Ultra 7", "Ryzen 7 Pro"), which is only an addition.
TIERS = frozenset({"plus", "pro", "max", "ultra", "air", "lite", "mini", "se", "slim", "flip"})
CHIP = re.compile(r"m\d")


def follows_as_another_model(query: list[str], name: list[str]) -> bool:
    """The word right after the laptop's name in `query` (its first run) makes another model of it."""
    n = len(name)
    for i in range(len(query) - n + 1):
        if query[i : i + n] == name:
            after = query[i + n : i + n + 1]
            return bool(after) and (after[0] in TIERS or CHIP.fullmatch(after[0]) is not None) and after[0] not in name
    return False


# A name that stands for a family or a description, not a laptop ("ThinkPad X1 series", "Zenbook line"). No catalogue
# name has these words.
FAMILY = frozenset({"series", "line", "lineup", "family", "type", "configuration"})


def words(name: str, years: bool = True) -> list[str]:
    text = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode().lower()
    text = GEN.sub(r"g\1", INCHES.sub(r"\1 ", MEMORY.sub(" ", text))).replace("+", " plus ")
    text = re.sub(r"\b([a-z]{3,})(\d{1,2})\b", r"\1 \2", text)  # "Book3" is "Book 3", "Legion5" "Legion 5"
    found = re.findall(r"\d+\.\d+|[a-z0-9]+", text)
    return [w for w in found if w not in FILLER and (years or not YEAR.match(w))]


def forms(name: str) -> list[str]:
    """The name as written, then without what follows its first comma or parenthesis."""
    out = [name.strip()]
    head = re.split(r"[,(]", name, maxsplit=1)[0].strip()
    if head and head != out[0]:
        out.append(head)
    return out


def contains(name: list[str], run: list[str]) -> bool:
    """`run` is a run of consecutive words of `name`."""
    n = len(run)
    return n > 0 and any(name[i : i + n] == run for i in range(len(name) - n + 1))


def key(tokens: list[str]) -> tuple[str, ...]:
    """The words in any order, a repeated word kept ("Pro" twice is not "Pro" once)."""
    return tuple(sorted(tokens))


@dataclass(frozen=True)
class Known:
    """A laptop of the catalogue, as the matcher needs it."""

    brand: str
    name: str  # brand and model, as the catalogue writes it (`full_name`)
    slug: str


@dataclass
class Match:
    name: str
    where: str  # catalogue | dataset | unknown
    slugs: list[str] = field(default_factory=list)  # the one catalogue laptop it names, where == "catalogue"
    brand: str | None = None  # the brand as the dataset spells it; for an unknown laptop, the one the name starts with


class Matcher:
    def __init__(
        self,
        laptops: Iterable[Known],
        prices: dict[str, float],
        library: Iterable[tuple[str, str]] = (),
        products: Iterable[tuple[str, str]] = (),
    ):
        """`laptops`: the catalogue's; `prices`: its lowest price per slug; `library`: (manufacturer, name) of every
        laptop Notebookcheck lists (the dataset beyond the catalogue), if known; `products`: (name on idealo, slug) of
        every product matched to a catalogue laptop."""
        self.laptops = list(laptops)
        self.prices = prices
        self.names = [words(k.name) for k in self.laptops]
        self.names_no_year = [words(k.name, years=False) for k in self.laptops]
        self.exact: dict[tuple[str, ...], list[int]] = {}
        for i, w in enumerate(self.names):
            self.exact.setdefault(key(w), []).append(i)
        self.products: dict[tuple[str, ...], list[str]] = {}
        for name, slug in products:
            self.products.setdefault(key(words(name)), []).append(slug)
        self.by_slug = {k.slug: k for k in self.laptops}
        self.library: dict[tuple[str, ...], str] = {}
        for maker, name in library:
            w, m = words(name), words(maker)[:1]
            w = w if w[:1] == m else [*m, *w]
            self.library.setdefault(key(w), maker)
            if len(w) > 2:  # written without its maker, as people say it
                self.library.setdefault(key(w[1:]), maker)
        self.spelled = {" ".join(words(k.brand)): k.brand for k in self.laptops}
        self.spelled |= {" ".join(words(m)): m for m in self.library.values()}
        self.brands = sorted(self.spelled, key=lambda b: (-len(b), b))

    def _cheapest(self, found: list[int]) -> Known:
        return min((self.laptops[i] for i in found), key=lambda k: (self.prices.get(k.slug) or 0, k.slug))

    def _find(self, query: list[str], names: list[list[str]]) -> Known | None:
        if len(query) < 2:
            return None
        same = [i for i, w in enumerate(names) if key(w) == key(query)]
        if same:
            return self._cheapest(same)
        within = [i for i, w in enumerate(names) if contains(w, query)]
        if within:
            fewest = min(len(names[i]) for i in within)
            closest = [i for i in within if len(names[i]) == fewest]
            # laptops that are one page twice (the same words) are one answer; different ones are not
            return self._cheapest(closest) if len({key(names[i]) for i in closest}) == 1 else None
        extra = [
            i
            for i, w in enumerate(names)
            if len(w) >= 3
            and contains(query, w)
            and not any(CODE.fullmatch(x) for x in set(query) - set(w))
            and not follows_as_another_model(query, w)
        ]
        if extra:
            most = max(len(names[i]) for i in extra)
            closest = [i for i in extra if len(names[i]) == most]
            return self._cheapest(closest) if len({key(names[i]) for i in closest}) == 1 else None
        return None

    def _drops_a_code(self, name: str, form: str, hit: Known) -> bool:
        """The form left out a model code ("(UX3405)") that the laptop it found does not have: another laptop."""
        left = set(words(name)) - set(words(form))
        return any(CODE.fullmatch(w) for w in left - set(words(hit.name)))

    def _product(self, name: str) -> Known | None:
        """The laptop an idealo product name is of (one laptop: a name two laptops share says nothing)."""
        for form in forms(name):
            slugs = set(self.products.get(key(words(form)), ()))
            if len(slugs) == 1:
                return self.by_slug[next(iter(slugs))]
        return None

    def not_a_laptop(self, name: str) -> bool:
        """A name that puts no laptop forward: a brand alone ("Lenovo", "ASUS"), a version's description with no model
        ("16 GB / 512 GB in silver"), a family ("ThinkPad X1 series"), or one word that is no laptop (a series:
        "ThinkPad"; a colour: "Silver"). A reader of replies lists these when a reply speaks of versions, brands or
        families; the user would be offered them as laptops."""
        ws = words(name)
        if not ws or " ".join(ws) in self.spelled:
            return True
        if MEMORY.search(name) and not any(ch.isdigit() for ch in MEMORY.sub(" ", name)):
            # no model number besides the memory: a version's description, unless the words name a laptop
            # ("HP OmniBook Ultra Flip 32 GB")
            return self.match(name).where != "catalogue"
        if MEMORY.search(name):
            return False
        if FAMILY & set(ws):
            return self.match(name).where != "catalogue"
        return len(ws) == 1 and self.match(name).where == "unknown"

    def match(self, name: str) -> Match:
        if key(words(name)) not in self.exact and (hit := self._product(name)):  # a laptop's own name comes first
            return Match(name, "catalogue", [hit.slug], hit.brand)
        for form in forms(name):
            for years, names in ((True, self.names), (False, self.names_no_year)):
                hit = self._find(words(form, years), names)
                if hit and not self._drops_a_code(name, form, hit):
                    return Match(name, "catalogue", [hit.slug], hit.brand)
        for form in forms(name):
            if key(words(form)) in self.library:
                return Match(name, "dataset", brand=self.library[key(words(form))])
        written = words(name)
        brand = next((b for b in self.brands if written[: len(b.split())] == b.split()), None)
        return Match(name, "unknown", brand=self.spelled.get(brand or ""))


def load(cat, library_file: Path | None = None) -> Matcher:
    """The matcher of a catalogue, with Notebookcheck's library (every laptop it lists) when the file is there."""
    library: list[tuple[str, str]] = []
    if library_file is not None and library_file.exists():
        with open(library_file, encoding="utf-8") as f:
            rows = (json.loads(line) for line in f if line.strip())
            library = [(r["manufacturer"], r["name"]) for r in rows]
    return Matcher(
        (Known(lp.rec["brand"], lp.rec["full_name"], lp.rec["slug"]) for lp in cat.laptops),
        {lp.rec["slug"]: lp.facts["price"] for lp in cat.laptops},
        library,
        [(k["name"], lp.rec["slug"]) for lp in cat.laptops for k in lp.rec.get("skus") or ()],
    )

"""Laptop names, as an LLM writes them, to one laptop of the catalogue.

A name is cut into words: lowercase ASCII, "Gen 12" as "g12", "14-inch" as "14", no memory size ("16 GB/512 GB"), no
filler ("laptop", "notebook"). Notebookcheck's names are long and carry the model code ("ASUS ROG Strix G16 G614JV"),
and an LLM writes the part it knows: so a name is placed by its words, not by the whole string:

  1. the words of the name are the words of a catalogue laptop, in any order: that laptop;
  2. the words of the name are among those of one or several catalogue laptops ("Dell XPS 13", "MacBook Air M4"): the
     closest of them (the fewest words more than the name has), and the cheapest of those. A brand written at the start
     is one of the words, so "Dell XPS 13" is never an "HP XPS 13";
  3. the words of a catalogue laptop are among those of the name, which only adds what the laptop does not say
     ("Lenovo Legion Pro 5 RTX 5070"): the one with the most words. A word that looks like a model code ("16ADR10",
     "G614JV": letters and digits, four or more characters) that the laptop does not have is another laptop, not an
     addition: no match.

A name written with more than its model (a processor, a colour: "ASUS Zenbook 14 (Core Ultra 7, 32 GB)") that matches
nothing as written is tried again without what follows its first comma or parenthesis.

Every named laptop lands in one of three places:

  catalogue  a laptop of the catalogue (it has an idealo price): it counts as recommended
  dataset    a laptop Notebookcheck's library lists (any year) that the catalogue does not hold: not on idealo.it or
             not matched to it; the library is read by its exact name only
  unknown    neither: a misspelling, a laptop that does not exist, one the library does not have, or a name that is
             too short to say which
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
FILLER = frozenset({"laptop", "notebook", "pc"})
CODE = re.compile(r"(?=.*[a-z])(?=.*\d)[a-z0-9]{4,}")  # "g614jv", "16adr10": a model code


def words(name: str) -> list[str]:
    text = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode().lower()
    text = GEN.sub(r"g\1", INCHES.sub(r"\1 ", MEMORY.sub(" ", text))).replace("+", " plus ")
    return [w for w in re.sub(r"[^a-z0-9]+", " ", text).split() if w not in FILLER]


def forms(name: str) -> list[str]:
    """The name as written, then without what follows its first comma or parenthesis."""
    out = [name.strip()]
    head = re.split(r"[,(]", name, maxsplit=1)[0].strip()
    if head and head != out[0]:
        out.append(head)
    return out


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
    def __init__(self, laptops: Iterable[Known], prices: dict[str, float], library: Iterable[tuple[str, str]] = ()):
        """`laptops`: the catalogue's; `prices`: its lowest price per slug; `library`: (manufacturer, name) of every
        laptop Notebookcheck lists (the dataset beyond the catalogue), if known."""
        self.laptops = list(laptops)
        self.prices = prices
        self.sets = [frozenset(words(k.name)) for k in self.laptops]
        self.exact = {frozenset(s): i for i, s in enumerate(self.sets)}
        self.library: dict[frozenset, str] = {}
        for maker, name in library:
            text = name if words(name)[:1] == words(maker)[:1] else f"{maker} {name}"
            key = frozenset(words(text))
            self.library.setdefault(key, maker)
            bare = key - frozenset(words(maker)[:1])  # written without its maker, as people say it
            if len(bare) >= 2:
                self.library.setdefault(bare, maker)
        self.spelled = {" ".join(words(k.brand)): k.brand for k in self.laptops}
        self.spelled |= {" ".join(words(m)): m for m in self.library.values()}
        self.brands = sorted(self.spelled, key=lambda b: (-len(b), b))

    def _cheapest(self, found: list[int]) -> Known:
        return min((self.laptops[i] for i in found), key=lambda k: (self.prices.get(k.slug) or 0, k.slug))

    def _catalogue(self, query: frozenset) -> Known | None:
        if len(query) < 2:
            return None
        if query in self.exact:
            return self.laptops[self.exact[query]]
        within = [i for i, s in enumerate(self.sets) if query <= s]
        if within:
            fewest = min(len(self.sets[i]) for i in within)
            return self._cheapest([i for i in within if len(self.sets[i]) == fewest])
        extra = [
            i
            for i, s in enumerate(self.sets)
            if len(s) >= 3 and s <= query and not any(CODE.fullmatch(w) for w in query - s)
        ]
        if extra:
            most = max(len(self.sets[i]) for i in extra)
            return self._cheapest([i for i in extra if len(self.sets[i]) == most])
        return None

    def match(self, name: str) -> Match:
        for form in forms(name):
            query = frozenset(words(form))
            if hit := self._catalogue(query):
                return Match(name, "catalogue", [hit.slug], hit.brand)
        for form in forms(name):
            query = frozenset(words(form))
            if query in self.library:
                return Match(name, "dataset", brand=self.library[query])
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
    )

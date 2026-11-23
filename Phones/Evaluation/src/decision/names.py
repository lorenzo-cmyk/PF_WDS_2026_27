"""Phone names, as an LLM writes them, to the dataset's phones.

A name becomes a key: lowercase words, '+' as 'plus', no memory size ('256GB', '12 GB/256 GB'), no network
generation ('5G', '4G', 'LTE'), no region in parentheses, no brand words at the start (so 'iPhone 16', 'Apple
iPhone 16' and 'Redmi Note 14' / 'Xiaomi Redmi Note 14' meet), words joined ('Magic7' = 'Magic 7'). A key can
fit several phones (the 4G and 5G versions): a generation in the written name picks the versions that have it,
when there are any.

Every named phone lands in one of three places:

  catalogue  a phone of the catalogue (it has an idealo price): it counts as shown
  dataset    a phone GSMArena lists for 2023-2026 that idealo does not sell
  unknown    neither: an older phone, a misspelling or a phone that does not exist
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
REGION = re.compile(r"\((?:china|india|global|usa|asia|europe|eu|international)\)", re.I)


def words(name: str) -> list[str]:
    text = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode().lower()
    text = MEMORY.sub(" ", REGION.sub("", text)).replace("+", " plus ")
    return re.sub(r"[^a-z0-9]+", " ", text).split()


def generation(name: str) -> str | None:
    return next((w for w in words(name) if GENERATION.match(w)), None)


@dataclass
class Match:
    name: str
    where: str  # catalogue | dataset | unknown
    slugs: list[str] = field(default_factory=list)  # the catalogue's phones it names (where == "catalogue")


class Matcher:
    def __init__(self, phones: Iterable[tuple[str, str, str]], catalogue: set[str]):
        """`phones`: (brand, name, slug) for every phone of the dataset; `catalogue`: the slugs with a price."""
        phones = list(phones)
        self.brand_words = {w for b, _, _ in phones for w in words(b)}
        self.catalogue = catalogue
        self.names = {s: n for _, n, s in phones}
        self.by_key: dict[str, list[str]] = {}
        for _, n, s in phones:
            self.by_key.setdefault(self.key(n), []).append(s)

    def key(self, name: str) -> str:
        ws = [w for w in words(name) if not GENERATION.match(w)]
        while len(ws) > 1 and ws[0] in self.brand_words:
            ws = ws[1:]
        return "".join(ws)

    def match(self, name: str) -> Match:
        found = self.by_key.get(self.key(name), [])
        gen = generation(name)
        if gen:
            same = [s for s in found if generation(self.names[s]) == gen]
            found = same or found
        if not found:
            return Match(name, "unknown")
        in_cat = [s for s in found if s in self.catalogue]
        return Match(name, "catalogue", in_cat) if in_cat else Match(name, "dataset")


def load(data_dir: Path, catalogue: set[str]) -> Matcher:
    """Every phone of the parsed datasheets (the whole dataset, not only the catalogue)."""
    with open(data_dir / "parsed" / "datasheets.jsonl", encoding="utf-8") as f:
        rows = [json.loads(line) for line in f if line.strip()]
    return Matcher(((r["brand"], r["name"], r["slug"]) for r in rows), catalogue)

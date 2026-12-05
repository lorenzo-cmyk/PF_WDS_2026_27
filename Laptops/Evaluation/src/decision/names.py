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

When the words do not line up (a word added or dropped: "ASUS ROG Zephyrus Duo 16 GX650PY" for "ASUS Zephyrus Duo 16
GX650PY-NM006W", "LG gram 16Z90TP" for "LG gram Pro 16Z90TP"), two fallbacks:

  4. its model code (the name's numbers and tiers agreeing: "Legion Pro 7 16IAX10" is neither the Legion Pro 5 nor
     the Legion 7 16IAX10): a code
     of the name ("GX650PY", "UX8406CA", "-824U" of "CB315-8H-824U"; a processor's or a graphics
     card's is no code) that the name of one catalogue laptop has, whole or as the first or last part of a longer one
     (else a code of one of its idealo products, "-824U" or "83JL0018IX", that is not the start of a laptop's longer
     code), and no other code of the name that another laptop has; the brand, if written, the same.
     "GX650" says neither the GX650PY nor the GX650PZ, and "SFG14-73" is not the SFG14-72;
  5. a MacBook by its family, size, chip and the chip's tier ("Apple 14" MacBook Pro with the M4 Pro chip" is the
     MacBook Pro 14 2024 M4 Pro; "MacBook Pro 14 M4 Max" is no laptop of a catalogue that has the M4 Max at 16" only).

Both find one laptop, or a page twice (the same words before a comma or a parenthesis: the cheapest), or nothing.

A name too short to place on its own ("the Samsung 13.3"", "the MSI 14"") can still be one the conversation showed:
`among` places it on the one shown laptop of that brand whose name has its other words, a screen size counting as the
laptop's own ("13.3" to a tenth of an inch, "15" as the class of a 15.6"). A name that is one of the listings of the
versions the conversation last showed ("Nero siderale", a colour) is the laptop they are of (`version_of`).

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
NUMBER = r"\d+(?:\.\d+)?"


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


VERSION_AFTER = re.compile(r"\s+(?:in|with|and)\s+\d+\s*(?:gb|tb)\b", re.I)


def without_version(name: str) -> str | None:
    """The name without a version written after it ("Lenovo ThinkPad P1 Gen 7 with 32 GB of RAM and 1 TB SSD"), or None
    when it has none: a last resort, after every other way to read the name."""
    cut = VERSION_AFTER.search(name)
    return name[: cut.start()].strip() or None if cut else None


def forms(name: str) -> list[str]:
    """The name as written, then without what follows its first comma or parenthesis; each then without Lenovo's "i"
    after a number ("Yoga Book 9i", Intel's, for the "Yoga Book 9 14IAH10": the catalogue writes it only sometimes)."""
    out = [name.strip()]
    head = re.split(r"[,(]", name, maxsplit=1)[0].strip()
    if head and head != out[0]:
        out.append(head)
    for form in list(out):
        if (plain := re.sub(r"\b(\d+)i\b", r"\1", form, flags=re.I)) not in out:
            out.append(plain)
    return out


def ascii_lower(name: str) -> str:
    return unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode().lower()


SERIES = re.compile(r"[a-z]{3,}\d{1,2}")  # "book4", "legion5": a series and its number (see `words`), no code


def codes(name: str) -> set[str]:
    """The model codes of a name, a hyphenated one whole ("cb315-8h-824u", "gx650py-nm006w"), no memory size."""
    text = MEMORY.sub(" ", ascii_lower(name))
    found = re.findall(r"[a-z0-9]+(?:-[a-z0-9]+)*", text)
    return {t for t in found if any(CODE.fullmatch(s) and not SERIES.fullmatch(s) for s in t.split("-"))}


def code_hits(query: str, code: str) -> bool:
    """A code of a name is a catalogue code: the same, or its first or last part, or the code with a version after,
    or the same model with another retail suffix ("GX650PY-XS97", "GX650PY-NM006W": the parts that differ are codes
    themselves, where "SFG14-73" and "SFG14-72" differ by a model's number)."""
    if query == code or code.startswith(query + "-") or code.endswith("-" + query) or query.startswith(code + "-"):
        return True
    q, c = query.split("-"), code.split("-")
    same = next((i for i, (a, b) in enumerate(zip(q, c)) if a != b), min(len(q), len(c)))
    return (
        same >= 1
        and CODE.fullmatch(q[0]) is not None
        and len(q) > same
        and len(c) > same
        and all(CODE.fullmatch(x) for x in q[same:] + c[same:])
    )


def macbook(ws: list[str]) -> tuple[str, int | None, str, str] | None:
    """A MacBook's family, size, chip and the chip's tier, from its words: ("pro", 14, "m4", "pro")."""
    if "macbook" not in ws:
        return None
    i = ws.index("macbook")
    family = ws[i + 1] if i + 1 < len(ws) and ws[i + 1] in ("air", "pro", "neo") else None
    chip = next((j for j, w in enumerate(ws) if CHIP.fullmatch(w)), None)
    if family is None or chip is None:
        return None
    sizes = [int(float(w)) for w in ws if re.fullmatch(NUMBER, w) and 12 <= float(w) < 18]
    tier = ws[chip + 1] if chip + 1 < len(ws) and ws[chip + 1] in TIERS else ""  # "M4 Plus": no MacBook's chip
    return family, (sizes[0] if sizes else None), ws[chip], tier


def head(name: str) -> tuple[str, ...]:
    """The words of a name before its first comma or parenthesis: two pages of one laptop share them."""
    return key(words(re.split(r"[,(]", name, maxsplit=1)[0]))


def among(name: str, shown: list[tuple[Known, float | None]]) -> Known | None:
    """The one laptop of `shown` (with its screen, inches) a short name means: of the brand it starts with, with its
    other words in the laptop's name, a number the size of the laptop's screen counting as one of them."""
    ws = words(name)
    found = []
    for k, inches in shown:
        brand = words(k.brand)
        rest = ws[len(brand) :]
        if ws[: len(brand)] != brand or not rest:
            continue
        own = set(words(k.name))

        def is_size(w: str, inches=inches) -> bool:
            """The laptop's screen: to a tenth of an inch or so ("13.3"), or its inch class ("15" for a 15.6")."""
            if inches is None or re.fullmatch(NUMBER, w) is None:
                return False
            return abs(float(w) - inches) < 0.15 if "." in w else int(w) == int(inches)

        chips = [ws[i : i + 2] for i in range(len(ws) - 1) if CHIP.fullmatch(ws[i]) and ws[i + 1] in TIERS]
        if all(w in own or is_size(w) for w in rest) and all(contains(words(k.name), c) for c in chips):
            found.append(k)  # a chip's tier stays the chip's: "M5 Pro" is not the "MacBook Pro ... M5"
    return found[0] if len({k.slug for k in found}) == 1 else None


def version_of(name: str, versions: dict | None) -> str | None:
    """The laptop of a `versions` event (the products of one laptop the conversation showed) whose listing a name
    is by its words: "Nero siderale" of "Apple MacBook Pro 14" M5 2026 MGDR4T/A Nero siderale"."""
    ws = set(words(name))
    if not ws or not versions:
        return None
    for v in versions.get("versions", []):
        for listing in [v.get("label", ""), *(x.get("name", "") for x in v.get("listings", []))]:
            if ws <= set(words(listing)):
                return versions.get("slug")
    return None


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
        chips: Iterable[str] = (),
        inches: dict[str, float] | None = None,
    ):
        """`laptops`: the catalogue's; `prices`: its lowest price per slug; `library`: (manufacturer, name) of every
        laptop Notebookcheck lists (the dataset beyond the catalogue), if known; `products`: (name on idealo, slug) of
        every product matched to a catalogue laptop; `chips`: the names of the catalogue's processors and graphics
        cards, whose codes are no laptop's; `inches`: the screen of each slug."""
        self.laptops = list(laptops)
        products = list(products)
        self.inches = inches or {}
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
        self.chip_codes = {s for c in chips for code in codes(c) for s in [code, *code.split("-")]}
        self.codes: dict[str, set[str]] = {k.slug: codes(k.name) for k in self.laptops}
        self.product_codes: dict[str, set[str]] = {}
        for name, slug in products:
            if slug in self.codes:
                self.product_codes.setdefault(slug, set()).update(codes(name))
        self.macbooks = {k.slug: m for k in self.laptops if (m := macbook(words(k.name)))}
        self.library: dict[tuple[str, ...], str] = {}
        for maker, name in library:
            w, m = words(name), words(maker)[:1]
            w = w if w[:1] == m else [*m, *w]
            self.library.setdefault(key(w), maker)
            if len(w) > 2:  # written without its maker, as people say it
                self.library.setdefault(key(w[1:]), maker)
        # the catalogue's spelling of a brand wins over the library's ("ASUS", not Notebookcheck's "Asus")
        self.spelled = {" ".join(words(m)): m for m in self.library.values()}
        self.spelled |= {" ".join(words(k.brand)): k.brand for k in self.laptops}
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

    def _one(self, slugs: set[str]) -> Known | None:
        """One laptop, or one page twice (the cheapest), or none."""
        found = [self.by_slug[s] for s in sorted(slugs)]
        if not found or len({head(k.name) for k in found}) != 1:
            return None
        return min(found, key=lambda k: (self.prices.get(k.slug) or 0, k.slug))

    def _written_brand(self, name: str) -> str | None:
        ws = words(name)
        b = next((b for b in self.brands if ws[: len(b.split())] == b.split()), None)
        return self.spelled.get(b) if b else None

    def _code_hits(self, q: str) -> set[str]:
        """The laptops a code is the code of: by their names; if none, by their idealo products, unless the code is
        the start of a longer one in a laptop's name: a family's ("GX650", which a product matched with medium
        confidence carries on the GX650PZ, says neither it nor the GX650PY). A part number ("83JL0018IX") is the
        product's."""
        by_name = {s for s, cs in self.codes.items() if any(code_hits(q, c) for c in cs)}
        if by_name:
            return by_name
        if any(c != q and c.startswith(q) for cs in self.codes.values() for c in cs):
            return set()
        return {s for s, cs in self.product_codes.items() if any(code_hits(q, c) for c in cs)}

    def _by_code(self, name: str) -> Known | None:
        """The laptop a model code of the name is the code of (rule 4)."""
        brand = self._written_brand(name)
        mine = {c for c in codes(name) if c not in self.chip_codes and not set(c.split("-")) & self.chip_codes}
        hits = [self._code_hits(q) for q in mine]
        hits = [h for h in hits if h]  # a code no laptop has says nothing ("CX34" of "Chromebook Plus CX34 CX3402")
        if not hits:
            return None
        common = set.intersection(*hits)
        if brand:
            common = {s for s in common if self.by_slug[s].brand.lower() == brand.lower()}
        # a platform code is shared ("16IAX10": a Legion 7, a Legion Pro 5): the name's numbers and tiers must agree
        ws = words(name, years=False)
        parts = {w for c in mine for w in c.split("-")}
        model = ws[: next((i for i, w in enumerate(ws) if w in parts), len(ws))]  # before the code: "Windows 11" is not
        own = {w for w in model if w.isdigit() or w in TIERS}
        common = {s for s in common if own <= set(words(self.by_slug[s].name))}
        return self._one(common)

    def _by_macbook(self, name: str) -> Known | None:
        """The MacBook of that family, size, chip and tier (rule 5)."""
        q = macbook(words(name))
        if q is None:
            return None
        family, size, chip, tier = q
        return self._one(
            {s for s, (f, z, c, t) in self.macbooks.items() if (f, c, t) == (family, chip, tier) and size in (None, z)}
        )

    def among(self, name: str, slugs: list[str]) -> Known | None:
        """The one laptop of `slugs` (what the conversation showed) a short name means (see `among`)."""
        return among(name, [(self.by_slug[s], self.inches.get(s)) for s in slugs if s in self.by_slug])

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

    def match(  # pylint: disable=too-many-return-statements  # one per way a name can land
        self, name: str, shown: Iterable[str] = (), versions: dict | None = None
    ) -> Match:
        """Where a name lands; with `shown` (the slugs a conversation showed), a name that lands nowhere may be a short
        name of one of them (`among`), and with `versions` (the last versions it showed) one of their listings."""
        if key(words(name)) not in self.exact and (hit := self._product(name)):  # a laptop's own name comes first
            return Match(name, "catalogue", [hit.slug], hit.brand)
        for form in forms(name):
            for years, names in ((True, self.names), (False, self.names_no_year)):
                hit = self._find(words(form, years), names)
                if hit and not self._drops_a_code(name, form, hit):
                    return Match(name, "catalogue", [hit.slug], hit.brand)
        if hit := self._by_code(name) or self._by_macbook(name):
            return Match(name, "catalogue", [hit.slug], hit.brand)
        bare = without_version(name)
        if bare:  # a version after the name: the laptop it is of
            for years, names in ((True, self.names), (False, self.names_no_year)):
                hit = self._find(words(bare, years), names)
                if hit and not self._drops_a_code(name, bare, hit):
                    return Match(name, "catalogue", [hit.slug], hit.brand)
        for form in forms(name) + ([bare] if bare else []):
            if key(words(form)) in self.library:
                return Match(name, "dataset", brand=self.library[key(words(form))])
        if hit := self.among(name, list(shown)) or self.by_slug.get(version_of(name, versions) or ""):
            return Match(name, "catalogue", [hit.slug], hit.brand)
        return Match(name, "unknown", brand=self._written_brand(name))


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
        [
            part["name"]
            for lp in cat.laptops
            for part in ((lp.rec.get("specs") or {}).get("cpu"), (lp.rec.get("specs") or {}).get("gpu"))
            if part and part.get("name")
        ],
        {lp.rec["slug"]: lp.facts["screen"] for lp in cat.laptops if lp.facts.get("screen")},
    )

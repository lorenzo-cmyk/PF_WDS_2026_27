"""Scenarios: a simulated user and the oracle that says which laptop is right for it. Both are written by hand, in a
YAML file (`scenarios/*.yaml`, a list):

    - id: s01
      persona: "You are a student with about 300 euros. You want a laptop that is light and lasts all day."
      opening: "Hi, I need a new laptop."         # optional: the user's first message (else the simulator's own)
      style: corrects                               # optional: how the user talks (see STYLES), corrects by default
      target:                                       # the oracle: which laptops are right, `filter` and/or `models`
        filter: {price: [null, 900], use: [ultraportable], battery: [60, null], not_brand: [HP]}
        best_by: battery                            # optional: rank the laptops that match, best first
      # or
      target: {models: [apple-macbook-air-13-m4-984389]}   # one particular laptop (or a few acceptable ones), by slug
      # or, graded by hand: slug -> how good that laptop is for the person, 0 to 100. The laptops at the top weight are
      # the right ones; any other listed laptop earns its weight / 100 as score (the `graded` term, the default score)
      target: {models: {apple-macbook-air-13-m5-1244083: 100, apple-macbook-air-13-m4-984389: 80}}
      # or both: a laptop is right if it is one of the models or passes the filter
      # graded models plus a filter: a laptop that passes the filter without being listed is right too, but earns only
      # `floor` (25 by default, 0 to 100) as score: the persona accepts it, the hand-graded laptops are better
      target: {models: {apple-macbook-air-13-m5-1244083: 100}, filter: {price: [null, 1200]}, floor: 25}
      score: [accepted, {kind: near, key: price}]   # optional: how well any laptop serves the person (see scoring.py)

The persona is what the simulated user knows about itself, in words: nothing is derived from the target, so the two
are written together. A `filter` uses the same keys, and the same definitions, as the catalogue's filters
(Laptop Finder's `Query`): price, screen, battery (ranges `[lo, hi]`, either end null; battery in Wh, screen in inches),
weight (kg, at most), refresh, ram, storage (GB) and cpu, gpu (the app's class, 1 to 4), all three at least, brand,
vendor (the processor's maker), use, os (a system family) and features (any of the catalogue's switches: dgpu, oled,
...), plus `not_brand`. A missing value fails a filter on it (but a processor or graphics class that is unknown passes,
as in the app). `best_by` is a fact (price, battery, weight, screen, refresh, ram, storage, perf, cpu, gpu, offers),
best first: `price` and `weight` lowest first, the others highest first, and `-x` flips the direction (`-weight`:
heaviest first).

`score` is optional and says how well *any* laptop serves the person, from 0 to 1, as a weighted mean of terms (see
`scoring.py`). Without it the score is 1 for a right laptop and 0 for any other: the binary right or wrong.

`style` is how forthcoming the simulated user is (`STYLES`): `corrects` (the default) says only what it is asked,
but objects when it is shown laptops that break what it knows about itself, as a person would; `reticent` says only
what it is asked and never objects (what a questioning interface has to find out: the `unstated` scenarios); `open`
says all its needs in its first message (filtering and recommending alone, no questions needed).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Iterable, Protocol, Sequence

from laptopfinder import classes
from laptopfinder.catalogue import SWITCHES, Query, predicates

from .scoring import LOWEST_FIRST, MINIMUMS, RANGES, Scoring, ScoringError

LISTS = ("brand", "vendor", "use", "os", "features", "not_brand")
FILTER_KEYS = frozenset((*RANGES, *MINIMUMS, *LISTS, "weight"))
RANKABLE = ("price", "battery", "weight", "screen", "refresh", "ram", "storage", "perf", "cpu", "gpu", "offers")
FLOOR = 25.0  # the default weight of a laptop that passes a graded target's filter without being listed
STYLES = ("corrects", "reticent", "open")  # how forthcoming the simulated user is; the first is the default


class Item(Protocol):
    """A laptop as the evaluation sees it: the catalogue's `Laptop` fits."""

    rec: dict
    facts: dict


def slug(item: Item) -> str:
    return item.rec["slug"]


class ScenarioError(ValueError):
    """A scenario file that does not say what it should."""


def _number(x: Any) -> bool:
    return isinstance(x, (int, float)) and not isinstance(x, bool)


@dataclass(frozen=True)
class Target:
    """Which laptops are right: a list of models, the laptops that pass a filter, or both (a laptop is right if it is
    one of the models or passes the filter). Weighted models may come with a filter too: a laptop that passes it
    without being listed is right and earns `floor`."""

    models: tuple[str, ...] = ()
    weights: dict[str, float] = field(default_factory=dict)  # models written as a mapping: slug -> 0..100
    filter: dict[str, Any] = field(default_factory=dict)
    best_by: str | None = None  # a fact; price and weight: lowest first, `-` before a fact flips its order
    floor: float = FLOOR  # with weighted models and a filter: the weight of a laptop that passes the filter, unlisted

    @classmethod
    def from_dict(cls, d: dict) -> "Target":
        if not isinstance(d, dict):
            raise ScenarioError("target must be a mapping")
        unknown = set(d) - {"models", "filter", "best_by", "floor"}
        if unknown:
            raise ScenarioError(f"target: unknown keys {sorted(unknown)}")
        models, flt = d.get("models") or [], d.get("filter") or {}
        weights: dict[str, float] = {}
        if isinstance(models, dict):
            if not all(isinstance(m, str) and _number(w) and 0 < w <= 100 for m, w in models.items()):
                raise ScenarioError("target models: a mapping of slug to a weight above 0 and up to 100")
            weights = {m: float(w) for m, w in models.items()}
            models = list(models)
        if not isinstance(models, list) or not all(isinstance(m, str) for m in models):
            raise ScenarioError("target models: a list of slugs (or a mapping of slug to weight)")
        if not isinstance(flt, dict):
            raise ScenarioError("target filter: a mapping")
        if not models and not flt:
            raise ScenarioError("target needs `models`, `filter` or both")
        if d.get("best_by") and not flt:
            raise ScenarioError("best_by ranks the laptops of a filter: a list of models has none")
        if d.get("best_by") and not (isinstance(d["best_by"], str) and d["best_by"].lstrip("-") in RANKABLE):
            raise ScenarioError(f"best_by {d['best_by']!r}: one of {', '.join(RANKABLE)}")
        floor = d.get("floor", FLOOR)
        if "floor" in d and not (weights and flt):
            raise ScenarioError("target floor: for weighted models together with a filter")
        if not (_number(floor) and 0 <= floor <= 100):
            raise ScenarioError("target floor: a number from 0 to 100")
        if weights and flt and floor >= min(weights.values()):  # an unlisted laptop must not beat a hand-graded one
            raise ScenarioError(f"target floor: below the lowest weight ({min(weights.values()):g})")
        t = cls(tuple(models), weights, dict(flt), d.get("best_by"), float(floor))
        t.query()  # raises on a bad filter
        return t

    def query(self) -> tuple[Query, set[str]]:  # pylint: disable=too-many-branches
        """The catalogue's own query for the filter, and the brands it rules out."""
        unknown = set(self.filter) - FILTER_KEYS
        if unknown:
            raise ScenarioError(f"filter: unknown keys {sorted(unknown)} (known: {', '.join(sorted(FILTER_KEYS))})")
        args: dict[str, Any] = {}
        for k, v in self.filter.items():
            if k in RANGES:
                if not (isinstance(v, (list, tuple)) and len(v) == 2 and all(x is None or _number(x) for x in v)):
                    raise ScenarioError(f"filter {k}: a range [lo, hi] of numbers, either end null")
                args[k] = (v[0], v[1])
            elif k in LISTS:
                if not (isinstance(v, list) and v and all(isinstance(x, str) for x in v)):
                    raise ScenarioError(f"filter {k}: a non-empty list of names")
                if k != "not_brand":
                    args[k] = list(v)
            elif not _number(v):
                raise ScenarioError(f"filter {k}: a number")
            else:
                args[k] = v
        bad = [f for f in args.get("features", []) if f not in SWITCHES]
        if bad:
            raise ScenarioError(f"filter features {bad}: not among {', '.join(SWITCHES)}")
        bad = [u for u in args.get("use", []) if u not in classes.USE_CASES]
        if bad:
            raise ScenarioError(f"filter use {bad}: not among {', '.join(classes.USE_CASES)}")
        for k in ("cpu", "gpu"):
            if k in args and args[k] not in (1, 2, 3, 4):
                raise ScenarioError(f"filter {k}: a class from 1 to 4")
        return Query(**args), set(self.filter.get("not_brand") or [])

    def to_dict(self) -> dict:
        models: Any = {m: int(w) if w == int(w) else w for m, w in self.weights.items()} or list(self.models)
        out = {k: v for k, v in {"models": models, "filter": self.filter, "best_by": self.best_by}.items() if v}
        if self.weights and self.filter:
            out["floor"] = int(self.floor) if self.floor == int(self.floor) else self.floor
        return out


@dataclass(frozen=True)
class Scenario:
    id: str
    persona: str
    target: Target
    opening: str | None = None
    tests: str | None = None  # what the scenario probes ("recent", "constraints", ...): results can be cut by it
    style: str = STYLES[0]  # how forthcoming the simulated user is: one of STYLES
    scoring: Scoring = field(default_factory=Scoring)  # how well any laptop serves the person (default: right or wrong)

    @classmethod
    def from_dict(cls, d: dict) -> "Scenario":
        for key in ("id", "persona", "target"):
            if not d.get(key):
                raise ScenarioError(f"scenario {d.get('id', '?')}: `{key}` is missing")
        unknown = set(d) - {"id", "persona", "target", "opening", "tests", "style", "score"}
        if unknown:
            raise ScenarioError(f"scenario {d['id']}: unknown keys {sorted(unknown)}")
        for key in ("persona", "opening", "tests", "style"):
            if d.get(key) is not None and not isinstance(d[key], str):
                raise ScenarioError(f"scenario {d['id']}: `{key}` must be text")
        style = d.get("style") or STYLES[0]
        if style not in STYLES:
            raise ScenarioError(f"scenario {d['id']}: style {style!r}: one of {', '.join(STYLES)}")
        if style == "open" and d.get("opening"):
            raise ScenarioError(f"scenario {d['id']}: style open writes its own opening, with all its needs")
        try:
            target = Target.from_dict(d["target"])
        except ScenarioError as e:
            raise ScenarioError(f"scenario {d['id']}: {e}") from None
        try:
            default = Scoring.from_list(["graded"]) if target.weights else Scoring()
            scoring = Scoring.from_list(d["score"]) if d.get("score") is not None else default
        except ScoringError as e:
            raise ScenarioError(f"scenario {d['id']}: {e}") from None
        return cls(str(d["id"]), d["persona"].strip(), target, d.get("opening"), d.get("tests"), style, scoring)

    def definition(self) -> dict:
        """What a record keeps of the scenario, so it can be read and judged again without the file."""
        return {
            "persona": self.persona,
            "opening": self.opening,
            "style": self.style,
            "tests": self.tests,
            "target": self.target.to_dict(),
            "score": self.scoring.to_list(),
        }


def load(path: Path) -> list[Scenario]:
    import yaml  # pylint: disable=import-outside-toplevel

    data = yaml.safe_load(path.read_text(encoding="utf-8")) or []
    if not isinstance(data, list):
        raise ScenarioError(f"{path}: a list of scenarios")
    out = [Scenario.from_dict(d) for d in data]
    ids = [s.id for s in out]
    if len(set(ids)) != len(ids):
        raise ScenarioError(f"{path}: an id is used twice")
    return out


@dataclass
class Outcome:
    """How one choice fares against a target, and what it scores."""

    slug: str | None
    size: int  # laptops that are right
    correct: bool = False
    rank: int | None = None  # with `best_by`: 1 = best of the laptops that match; None when the choice is not one
    top1: bool = False  # correct, and (with `best_by`) the best; for a list of models, the same as `correct`
    violations: list[str] = field(default_factory=list)  # filter keys the choice fails; "not_the_model"; "no_choice"
    score: float = 0.0  # from 0 to 1, by the scenario's `score` (default: 1 if correct, else 0)
    terms: dict[str, float] = field(default_factory=dict)  # each term of the score, by name


class Oracle:
    """The laptops a target accepts, a judge of a choice and a scorer of any laptop. The catalogue's own predicates
    decide a filter."""

    def __init__(self, target: Target, items: Iterable[Item], scoring: Scoring | None = None):
        self.target = target
        self.scoring = scoring or (Scoring.from_list(["graded"]) if target.weights else Scoring())
        self.by_slug = {slug(it): it for it in items}
        unknown = [m for m in target.models if m not in self.by_slug]
        if unknown:
            raise ScenarioError(f"target models not in the catalogue: {unknown}")
        self._preds, self._banned = {}, set()
        self._facts: dict[str, dict] = {}
        self._nofit: dict[str, str] = {}  # laptops with no product of the memory a clause asks for: the clause
        passing: list[Item] = []
        if target.filter:
            query, self._banned = target.query()
            self._known(query)
            self._preds = predicates(query)
            passing = [it for it in self.by_slug.values() if not self.fails(it)]
        models = target.models
        if target.weights:  # graded models: only those at the top weight are right, the rest earn partial credit
            top = max(target.weights.values())
            models = tuple(m for m, w in target.weights.items() if w == top)
        chosen = {*models, *(slug(it) for it in passing)}
        self.accepted = sorted((self.by_slug[s] for s in chosen), key=slug)
        self.rank = self._ranking()
        self._spans: dict[str, tuple[float, float]] = {}
        self._chance: float | None = None
        try:
            self.scoring.check(self)
        except ScoringError as e:
            raise ScenarioError(str(e)) from None

    def _known(self, query: Query) -> None:
        """A brand or vendor the catalogue does not have is a typo (they are case-sensitive: "vivo", "OnePlus"): it
        would silently accept or exclude nothing."""
        for fact, wanted in (("brand", [*query.brand, *self._banned]), ("vendor", query.vendor), ("os_any", query.os)):
            if fact == "os_any":  # a laptop's system families are a set
                have = {o for it in self.by_slug.values() for o in it.facts["os_any"]}
            else:
                have = {it.facts.get(fact) for it in self.by_slug.values()} - {None}
            for name in wanted:
                if name not in have:
                    close = sorted(h for h in have if h.lower() == name.lower())
                    hint = f" (did you mean {close[0]}?)" if close else ""
                    raise ScenarioError(
                        f"filter {fact.removesuffix('_any')} {name!r} is not one of the catalogue's{hint}"
                    )

    @property
    def empty(self) -> bool:
        """No laptop is right: nothing can be judged."""
        return not self.accepted

    @property
    def clause_count(self) -> int:
        """How many clauses the filter has (each switch, each limit, the banned brands)."""
        return len(self._preds) + bool(self._banned)

    def facts_of(self, it: Item) -> dict:
        """A laptop's facts as this target judges them. The filters on `ram` and `storage` read the most the laptop
        is known to come with (the datasheet's or an idealo product's: `ram_any`, `storage_any`), so ranking and the
        score's facts do too, and its `price` is its cheapest product's. With a `ram` or `storage` clause, the price is
        that of the cheapest idealo product that has that much (a product whose configuration idealo does not state
        has the datasheet's, and an HDD never counts for storage); a laptop with no such product cannot be bought as the
        clause asks, so it fails that clause too, and has no price."""
        s = slug(it)
        if s not in self._facts:
            facts = {
                **it.facts,
                "ram": it.facts.get("ram_any", it.facts.get("ram")),
                "storage": it.facts.get("storage_any", it.facts.get("storage")),
            }
            need_ram, need_sto = self.target.filter.get("ram"), self.target.filter.get("storage")
            skus = it.rec.get("skus") or ()
            if (need_ram or need_sto) and skus:
                datasheet = {"ram_gb": it.facts.get("ram"), "storage_gb": it.facts.get("storage")}

                def has(k: dict, key: str, need) -> bool:
                    """A product has enough of it: by its own configuration, else the datasheet's; a value nobody
                    states does not rule the product out."""
                    if need and key == "storage_gb" and (k.get("config") or {}).get("storage_kind") == "HDD":
                        return False
                    value = (k.get("config") or {}).get(key) or datasheet[key]
                    return not need or value is None or value >= need

                fit = [k["price"] for k in skus if has(k, "ram_gb", need_ram) and has(k, "storage_gb", need_sto)]
                facts["price"] = min(fit) if fit else None
                if not fit:
                    only_ram = not any(has(k, "ram_gb", need_ram) for k in skus)
                    self._nofit[s] = "ram" if need_ram and only_ram else "storage" if need_sto else "ram"
            self._facts[s] = facts
        return self._facts[s]

    def fails(self, it: Item) -> list[str]:
        """The clauses of the filter a laptop breaks (its facts as `facts_of` gives them)."""
        facts = self.facts_of(it)
        out = [k for k, fn in self._preds.items() if not fn(facts)]
        if self._nofit.get(slug(it)) and self._nofit[slug(it)] not in out:
            out.append(self._nofit[slug(it)])
        if it.facts.get("brand") in self._banned:
            out.append("not_brand")
        return out

    def span(self, fact: str) -> tuple[float, float]:
        """The least and the most of a numeric fact in the catalogue."""
        if fact not in self._spans:
            values = [v for it in self.by_slug.values() if isinstance(v := self.facts_of(it).get(fact), (int, float))]
            self._spans[fact] = (min(values), max(values)) if values else (0.0, 0.0)
        return self._spans[fact]

    def _ranking(self) -> dict[str, int]:
        best = self.target.best_by
        if not best:
            return {slug(it): 1 for it in self.accepted}
        fact = best.lstrip("-")
        lowest = (fact in LOWEST_FIRST) != best.startswith("-")
        value = {slug(it): self.facts_of(it).get(fact) for it in self.accepted}
        have = [it for it in self.accepted if value[slug(it)] is not None]
        have.sort(key=lambda it: (value[slug(it)] if lowest else -value[slug(it)], slug(it)))
        ranks: dict[str, int] = {}
        for i, it in enumerate(have):  # ties share a rank; a laptop without the fact ranks after all that have it
            prev = have[i - 1] if i else None
            same = prev is not None and value[slug(prev)] == value[slug(it)]
            ranks[slug(it)] = ranks[slug(prev)] if same else i + 1
        for it in self.accepted:
            ranks.setdefault(slug(it), len(have) + 1)
        return ranks

    @property
    def best(self) -> list[str]:
        """The laptops at the top: the accepted ones, or those of rank 1 with `best_by`."""
        return sorted(s for s, r in self.rank.items() if r == 1)

    def score(self, s: str | None) -> tuple[float, dict[str, float]]:
        """The score of a laptop by slug, and each term's value; a choice that is not a catalogue laptop scores 0."""
        if s is None or s not in self.by_slug:
            return 0.0, {}
        return self.scoring.evaluate(self, self.by_slug[s])

    @property
    def chance(self) -> float:
        """What a laptop drawn at random from the whole catalogue scores: the floor an interface has to beat, which
        differs a lot between scenarios (a few right laptops among hundreds, or dozens)."""
        if self._chance is None:
            scores = [self.scoring.evaluate(self, it)[0] for it in self.by_slug.values()]
            self._chance = sum(scores) / len(scores) if scores else 0.0
        return self._chance

    def judge(self, s: str | None) -> Outcome:
        out = Outcome(slug=s, size=len(self.accepted))
        if s is None:
            out.violations = ["no_choice"]
        elif s not in self.by_slug:
            out.violations = ["unknown_laptop"]
        else:
            out.correct = s in self.rank
            if not out.correct:
                out.violations = self.fails(self.by_slug[s]) if self.target.filter else ["not_the_model"]
        if out.correct:
            out.rank = self.rank[s]
            out.top1 = out.rank == 1
        out.score, out.terms = self.score(s)
        return out

    def choose(self, shown: Sequence[str]) -> str | None:
        """The laptop the user would do best to end with among those an interface showed: the highest score, then the
        best ranked, then the fewest broken clauses (the first by slug on a tie)."""
        known = [s for s in shown if s in self.by_slug]
        if not known:
            return None
        return min(
            known, key=lambda s: (-self.score(s)[0], self.rank.get(s, 1 << 30), len(self.judge(s).violations), s)
        )

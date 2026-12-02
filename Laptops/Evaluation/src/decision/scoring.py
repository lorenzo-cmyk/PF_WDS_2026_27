"""Scoring: how good a laptop is for a scenario, from 0 (useless) to 1 (as good as it gets).

The oracle's `target` says which laptops are *right* (a yes/no: `correct`). A scenario's `score` says how well any
laptop, right or not, serves the person: a list of **terms**, each a value between 0 and 1, combined into one number
by a weighted mean. Without a `score` the only term is `accepted`, so the score is 1 for a right laptop and 0 for any
other: the binary outcome is the simplest scoring, and any other is made from the same pieces.

    score:
      - {kind: accepted, weight: 2}               # 1 if the target accepts the laptop, else 0
      - {kind: near, key: price, tolerance: 0.1}  # a clause of the filter, softened: partial credit up to 10% beyond
      - {kind: fact, fact: battery}               # linear utility of a fact (lo/hi default to the catalogue's range)
      - {kind: brand, not_in: [HP], gate: true}   # a gate: 0 here makes the whole score 0
      - rank                                      # a term with no options may be written as its name

Terms (`kind`):

  accepted   1 if the target accepts the laptop, else 0
  clauses    the share of the filter's clauses the laptop meets (a missing value fails its clause); 1 if a listed model
  rank       with `best_by`: 1 for the best accepted laptop, down to 0 for the worst accepted one; 0 if not accepted
  fact       `fact`: a catalogue fact (price, battery, weight, ...; price and weight are lower-is-better, and
             `-weight` or `-price` flips one to higher-is-better), scaled linearly between `lo` and
             `hi` (default: the least and most in the whole catalogue, which the extremes stretch: give `lo` and
             `hi` for a sensible scale)
  near       `key`: a clause of the target's filter (price, screen, battery, refresh, ram, storage, cpu, gpu,
             weight); 1 inside it, falling to 0 at `tolerance` (default 0.1) of the limit beyond it
  soft       `tolerance: {price: 0.1}`: 1 for a laptop the target accepts, and for one that breaks only the listed
             clauses, by how far (as `near`: a soft budget, every other clause hard); 0 if it breaks any other
  feature    `features`: the share of these switches (dgpu, oled, ...) the laptop has
  brand      `in`: 1 if the laptop's brand is one of them; `not_in`: 0 if it is one of them; else 1
  model      `models`: 1 if the laptop is one of these slugs
  graded     the target's weighted `models` (slug -> 0..100): the laptop's weight / 100; a laptop not listed earns the
             target's `floor` / 100 if it passes the target's filter, else 0

Every term takes `weight` (default 1) and `gate` (default false: when true and the term is 0, the score is 0), and
a `name` for the record (default: the kind). A choice that is no laptop (none, or one the catalogue does not hold)
scores 0 whatever the terms. The record keeps each term's value, so a score can be taken apart afterwards.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from laptopfinder.catalogue import SWITCHES

LOWEST_FIRST = frozenset({"price", "weight"})  # facts where lower is better, unless written `-x`
RANGES = ("price", "screen", "battery")  # the filter's `[lo, hi]` keys
MINIMUMS = ("refresh", "ram", "storage", "cpu", "gpu")  # at least
NEAR_KEYS = (*RANGES, *MINIMUMS, "weight")
COMMON = ("kind", "weight", "gate", "name")
# What each kind takes besides COMMON: its options and which are required.
OPTIONS: dict[str, tuple[tuple[str, ...], tuple[str, ...]]] = {
    "accepted": ((), ()),
    "clauses": ((), ()),
    "rank": ((), ()),
    "fact": (("fact", "lo", "hi"), ("fact",)),
    "near": (("key", "tolerance"), ("key",)),
    "soft": (("tolerance",), ("tolerance",)),
    "feature": (("features",), ("features",)),
    "brand": (("in", "not_in"), ()),
    "model": (("models",), ("models",)),
    "graded": ((), ()),
}


class ScoringError(ValueError):
    """A `score` that does not say what it should."""


def _number(x: Any) -> bool:
    return isinstance(x, (int, float)) and not isinstance(x, bool)


def _names(x: Any) -> bool:
    return isinstance(x, list) and bool(x) and all(isinstance(v, str) for v in x)


@dataclass(frozen=True)
class Term:
    kind: str
    weight: float = 1.0
    gate: bool = False
    name: str = ""
    options: dict[str, Any] = field(default_factory=dict)

    def __post_init__(self):
        if not self.name:
            object.__setattr__(self, "name", self.kind)

    @classmethod
    def from_dict(cls, d: Any) -> "Term":
        d = {"kind": d} if isinstance(d, str) else d
        if not isinstance(d, dict) or d.get("kind") not in OPTIONS:
            raise ScoringError(f"score term {d!r}: a kind, one of {', '.join(OPTIONS)}")
        kind = d["kind"]
        known, required = OPTIONS[kind]
        unknown = set(d) - {*COMMON, *known}
        if unknown:
            raise ScoringError(f"score term {kind}: unknown keys {sorted(unknown)}")
        for key in required:
            if key not in d:
                raise ScoringError(f"score term {kind}: `{key}` is missing")
        weight = d.get("weight", 1)
        if not _number(weight) or weight < 0:
            raise ScoringError(f"score term {kind}: weight is a number, 0 or more")
        if not isinstance(d.get("gate", False), bool):
            raise ScoringError(f"score term {kind}: gate is true or false")
        options = {k: d[k] for k in known if k in d}
        term = cls(kind, float(weight), bool(d.get("gate", False)), str(d.get("name") or kind), options)
        term.check_options()
        return term

    def check_options(self) -> None:  # pylint: disable=too-many-branches
        o, kind = self.options, self.kind
        if kind == "fact":
            fact = o["fact"]
            if not isinstance(fact, str) or not fact.lstrip("-"):
                raise ScoringError("score term fact: `fact` names a catalogue fact")
            for k in ("lo", "hi"):
                if k in o and not _number(o[k]):
                    raise ScoringError(f"score term fact: `{k}` is a number")
            if "lo" in o and "hi" in o and o["lo"] == o["hi"]:
                raise ScoringError("score term fact: `lo` and `hi` are the same")
        elif kind == "near":
            if o["key"] not in NEAR_KEYS:
                raise ScoringError(f"score term near: `key` is one of {', '.join(NEAR_KEYS)}")
            if "tolerance" in o and not (_number(o["tolerance"]) and o["tolerance"] > 0):
                raise ScoringError("score term near: `tolerance` is a positive number")
        elif kind == "soft":
            tol = o["tolerance"]
            ok = isinstance(tol, dict) and tol and all(k in NEAR_KEYS and _number(v) and v > 0 for k, v in tol.items())
            if not ok:
                raise ScoringError(
                    f"score term soft: `tolerance` maps clauses ({', '.join(NEAR_KEYS)}) to positive numbers"
                )
        elif kind == "feature":
            bad = [f for f in o["features"] if f not in SWITCHES] if _names(o["features"]) else ["?"]
            if bad:
                raise ScoringError(f"score term feature: `features` is a list of {', '.join(SWITCHES)}")
        elif kind == "brand":
            if not o:
                raise ScoringError("score term brand: needs `in` or `not_in`")
            if not all(_names(v) for v in o.values()):
                raise ScoringError("score term brand: `in` and `not_in` are non-empty lists of brands")
        elif kind == "model" and not _names(o["models"]):
            raise ScoringError("score term model: `models` is a non-empty list of slugs")

    def to_dict(self) -> dict:
        out: dict[str, Any] = {"kind": self.kind, **self.options}
        if self.weight != 1:
            out["weight"] = self.weight
        if self.gate:
            out["gate"] = True
        if self.name != self.kind:
            out["name"] = self.name
        return out


@dataclass(frozen=True)
class Scoring:
    terms: tuple[Term, ...] = (Term("accepted"),)  # the default: the binary right or wrong

    @classmethod
    def from_list(cls, items: Any) -> "Scoring":
        if not isinstance(items, list) or not items:
            raise ScoringError("score: a non-empty list of terms")
        terms = [Term.from_dict(i) for i in items]
        if not any(t.weight > 0 for t in terms):
            raise ScoringError("score: every weight is 0")
        seen: dict[str, int] = {}
        named = []
        for t in terms:  # the names label the record's breakdown: they must be told apart
            seen[t.name] = seen.get(t.name, 0) + 1
            named.append(
                t if seen[t.name] == 1 else Term(t.kind, t.weight, t.gate, f"{t.name}#{seen[t.name]}", t.options)
            )
        return cls(tuple(named))

    def to_list(self) -> list[dict]:
        return [t.to_dict() for t in self.terms]

    @property
    def is_binary(self) -> bool:
        return len(self.terms) == 1 and self.terms[0].kind == "accepted"

    def check(self, oracle) -> None:
        """What only the oracle's catalogue and target can tell: a brand or a model it lacks, a `near` clause that
        the filter does not have."""
        brands = {it.facts.get("brand") for it in oracle.by_slug.values()}
        for t in self.terms:
            o = t.options
            if t.kind == "near" and o["key"] not in oracle.target.filter:
                raise ScoringError(f"score term near: the target's filter has no `{o['key']}`")
            for key in o.get("tolerance", {}) if t.kind == "soft" else ():
                if key not in oracle.target.filter:
                    raise ScoringError(f"score term soft: the target's filter has no `{key}`")
            if t.kind == "clauses" and not (oracle.target.filter or oracle.target.models):
                raise ScoringError("score term clauses: needs a target")
            if t.kind == "graded" and not oracle.target.weights:
                raise ScoringError("score term graded: the target's models have no weights")
            if t.kind == "rank" and not oracle.target.best_by:
                raise ScoringError("score term rank: the target has no `best_by`")
            if t.kind == "fact" and not any(
                _number(it.facts.get(o["fact"].lstrip("-"))) for it in oracle.by_slug.values()
            ):
                raise ScoringError(f"score term fact: the catalogue has no numeric `{o['fact'].lstrip('-')}`")
            for name in (*o.get("in", []), *o.get("not_in", [])):
                if name not in brands:
                    close = sorted(b for b in brands if b and b.lower() == name.lower())
                    hint = f" (did you mean {close[0]}?)" if close else ""
                    raise ScoringError(f"score term brand {name!r} is not one of the catalogue's{hint}")
            unknown = [m for m in o.get("models", []) if m not in oracle.by_slug]
            if unknown:
                raise ScoringError(f"score term model: not in the catalogue: {unknown}")

    def evaluate(self, oracle, item) -> tuple[float, dict[str, float]]:
        """The score of one laptop, and each term's value."""
        values = {t.name: _clip(TERMS[t.kind](oracle, item, t)) for t in self.terms}
        if any(t.gate and values[t.name] == 0 for t in self.terms):
            return 0.0, values
        total = sum(t.weight for t in self.terms)
        return sum(t.weight * values[t.name] for t in self.terms) / total, values


def _clip(x: float) -> float:
    return round(min(1.0, max(0.0, x)), 4)


# ---------------------------------------------------------------------------------------------------- the terms
# Each takes the oracle (its target, accepted laptops and ranking), the laptop and the term, and gives a value in
# [0, 1].


def _accepted(oracle, item, term) -> float:
    return 1.0 if item.rec["slug"] in oracle.rank else 0.0


def _clauses(oracle, item, term) -> float:
    if item.rec["slug"] in oracle.rank and not oracle.target.filter:
        return 1.0
    if item.rec["slug"] in oracle.target.models:
        return 1.0
    total = oracle.clause_count
    return (total - len(oracle.fails(item))) / total if total else 0.0


def _rank(oracle, item, term) -> float:
    rank = oracle.rank.get(item.rec["slug"])
    if rank is None:
        return 0.0
    worst = max(oracle.rank.values())
    return 1.0 if worst == 1 else (worst - rank) / (worst - 1)


def _fact(oracle, item, term) -> float:
    spec = term.options["fact"]
    fact = spec.lstrip("-")
    value = oracle.facts_of(item).get(fact)
    if not _number(value):
        return 0.0
    lo, hi = oracle.span(fact)
    lo, hi = term.options.get("lo", lo), term.options.get("hi", hi)
    if hi == lo:
        return 1.0
    share = (value - lo) / (hi - lo)
    return 1 - share if (fact in LOWEST_FIRST) != spec.startswith("-") else share


def _closeness(value, key: str, bound, tolerance: float) -> float:
    """How well a value meets a clause of the filter: 1 inside it, falling to 0 at `tolerance` of the limit beyond."""
    if not _number(value):
        return 0.0
    lo, hi = (bound[0], bound[1]) if key in RANGES else ((bound, None) if key in MINIMUMS else (None, bound))
    limit, miss = (hi, value - hi) if hi is not None and value > hi else (lo, lo - value if lo is not None else 0)
    if miss <= 0:
        return 1.0
    room = abs(limit) * tolerance
    return 1 - miss / room if room else 0.0


def _near(oracle, item, term) -> float:
    key = term.options["key"]
    return _closeness(
        oracle.facts_of(item).get(key), key, oracle.target.filter[key], term.options.get("tolerance", 0.1)
    )


def _soft(oracle, item, term) -> float:
    if item.rec["slug"] in oracle.rank:
        return 1.0
    tolerance, worst = term.options["tolerance"], 1.0
    for clause in oracle.fails(item) if oracle.target.filter else ["models"]:
        if clause not in tolerance:
            return 0.0
        value = oracle.facts_of(item).get(clause)
        worst = min(worst, _closeness(value, clause, oracle.target.filter[clause], tolerance[clause]))
    return worst


def _feature(oracle, item, term) -> float:
    wanted = term.options["features"]
    return sum(1 for f in wanted if item.facts.get(f)) / len(wanted)


def _brand(oracle, item, term) -> float:
    brand = item.facts.get("brand")
    o = term.options
    return float(("in" not in o or brand in o["in"]) and brand not in o.get("not_in", ()))


def _model(oracle, item, term) -> float:
    return 1.0 if item.rec["slug"] in term.options["models"] else 0.0


def _graded(oracle, item, term) -> float:
    w = oracle.target.weights.get(item.rec["slug"])
    if w is None:  # not listed: a laptop that passes the target's filter earns its floor, any other 0
        w = oracle.target.floor if oracle.target.filter and not oracle.fails(item) else 0.0
    return w / 100


TERMS = {
    "accepted": _accepted,
    "clauses": _clauses,
    "rank": _rank,
    "fact": _fact,
    "near": _near,
    "soft": _soft,
    "feature": _feature,
    "brand": _brand,
    "model": _model,
    "graded": _graded,
}

"""Hidden user profiles: the preferences are generated as numbers first; any text a simulated user says is made
from them later. The oracle reads only these numbers.

A profile has hard constraints (a budget, switches such as 5G or NFC, at most a weight or a screen size) and
two to four attributes it cares about, with weights. How it combines them is its family:

  compensatory   a weighted sum of the attribute scores: trade-offs
  lexicographic  the attributes in order of weight, each compared in bands of a tenth of the catalogue
  satisficing    a threshold per attribute; among the phones that pass the most thresholds, the cheapest

Every profile also has implicit constraints: what nearly everyone wants without saying it. By default no brick
(over 250 g: rugged phones with huge batteries) and no feature phone (a screen under 5"); a few profiles opt out of
one. They are hard constraints for the oracle, but the profile never states them: a simulated user does not say
them and the rule-based filters user does not type them (it skips such phones when it sees them). A missing value
does not break an implicit constraint: nobody rules out a phone for a weight that is not listed.
"""

from __future__ import annotations

import json
import random
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Sequence

from .attributes import ATTRIBUTES, EXCLUSIVE, HARD_SWITCHES, Item

FAMILIES = ("compensatory", "lexicographic", "satisficing")
VAGUENESS = ("low", "high")

# Generator settings. They are part of the frozen design: changing one changes every profile.
BUDGETS: list[float | None] = [200, 300, 400, 500, 700, 1000, None]
SWITCH_P = {"5g": 0.35, "nfc": 0.3, "esim": 0.1, "wireless": 0.1, "jack": 0.1, "card": 0.1, "ip68": 0.15}
MAX_WEIGHTS = [170, 185, 200]
MAX_WEIGHT_P = 0.15
MAX_SCREENS = [6.3, 6.5]
MAX_SCREEN_P = 0.1
ATTRIBUTE_COUNTS = [2, 3, 4]
THRESHOLD_RANGE = (0.4, 0.8)
# Implicit constraints: name -> (fact, test on a known value that breaks it).
BRICK_G = 250
FEATURE_PHONE_IN = 5.0
IMPLICIT = {
    "brick": ("weight", lambda v: v > BRICK_G),
    "feature_phone": ("screen", lambda v: v < FEATURE_PHONE_IN),
}
OPT_OUT_P = {"brick": 0.05, "feature_phone": 0.03}  # the share of profiles that do not mind one
MIN_FEASIBLE = 10  # a profile no more than this many phones satisfy is drawn again


@dataclass
class Profile:
    id: str
    family: str
    vagueness: str
    budget: float | None = None
    switches: list[str] = field(default_factory=list)
    max_weight: float | None = None
    max_screen: float | None = None
    weights: dict[str, float] = field(default_factory=dict)  # attribute -> weight, summing to 1, heaviest first
    thresholds: dict[str, float] = field(default_factory=dict)  # satisficing only: score to reach per attribute
    implicit: list[str] = field(default_factory=lambda: list(IMPLICIT))  # unstated constraints in force

    def order(self) -> list[str]:
        """The attributes, most important first (ties by name, so the order is stable)."""
        return sorted(self.weights, key=lambda k: (-self.weights[k], k))

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, d: dict) -> "Profile":
        return cls(**d)


def violations(p: Profile, facts: dict) -> list[str]:
    """The hard constraints a phone breaks. A missing value breaks the constraint on it."""
    out = []
    if p.budget is not None and (facts.get("price") is None or facts["price"] > p.budget):
        out.append("budget")
    out += [s for s in p.switches if not facts.get(s)]
    if p.max_weight is not None and (facts.get("weight") is None or facts["weight"] > p.max_weight):
        out.append("max_weight")
    if p.max_screen is not None and (facts.get("screen") is None or facts["screen"] > p.max_screen):
        out.append("max_screen")
    for name in p.implicit:
        fact, breaks = IMPLICIT[name]
        if facts.get(fact) is not None and breaks(facts[fact]):
            out.append(name)
    return out


def _weights(rng: random.Random, keys: Sequence[str]) -> dict[str, float]:
    """Uniform on the simplex (flat Dirichlet), rounded to 3 decimals; the heaviest takes the rounding."""
    g = [rng.gammavariate(1.0, 1.0) for _ in keys]
    w = [round(x / sum(g), 3) for x in g]
    top = max(range(len(w)), key=lambda i: w[i])
    w[top] = round(w[top] + 1 - sum(w), 3)
    pairs = sorted(zip(keys, w), key=lambda kw: (-kw[1], kw[0]))
    return dict(pairs)


def _attributes(rng: random.Random, k: int, banned: set[str]) -> list[str]:
    pool = [a for a in ATTRIBUTES if a not in banned]
    out: list[str] = []
    while len(out) < k:
        a = rng.choice(pool)
        out.append(a)
        pool.remove(a)
        for group in EXCLUSIVE:
            if a in group:
                pool = [x for x in pool if x not in group]
    return out


def draw(rng: random.Random, pid: str, family: str) -> Profile:
    p = Profile(id=pid, family=family, vagueness=rng.choice(VAGUENESS))
    p.budget = rng.choice(BUDGETS)
    p.switches = [s for s in HARD_SWITCHES if rng.random() < SWITCH_P[s]]
    if rng.random() < MAX_WEIGHT_P:
        p.max_weight = rng.choice(MAX_WEIGHTS)
    banned = set()
    if rng.random() < MAX_SCREEN_P:
        p.max_screen = rng.choice(MAX_SCREENS)
        banned.add("big_screen")
    p.weights = _weights(rng, _attributes(rng, rng.choice(ATTRIBUTE_COUNTS), banned))
    p.implicit = [name for name in IMPLICIT if rng.random() >= OPT_OUT_P[name]]
    if family == "satisficing":
        lo, hi = THRESHOLD_RANGE
        p.thresholds = {a: round(rng.uniform(lo, hi), 2) for a in p.order()}
    return p


def generate(items: Sequence[Item], n: int, seed: int, min_feasible: int = MIN_FEASIBLE) -> list[Profile]:
    """`n` profiles, the families in turn, each with at least `min_feasible` phones that satisfy it."""
    rng = random.Random(seed)
    out = []
    for i in range(n):
        family = FAMILIES[i % len(FAMILIES)]
        for _ in range(1000):
            p = draw(rng, f"p{i:04d}", family)
            if sum(1 for it in items if not violations(p, it.facts)) >= min_feasible:
                out.append(p)
                break
        else:
            raise RuntimeError(f"no feasible profile after 1000 draws (min_feasible={min_feasible})")
    return out


def save(profiles: Sequence[Profile], path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        for p in profiles:
            f.write(json.dumps(p.to_dict(), ensure_ascii=False) + "\n")


def load(path: Path) -> list[Profile]:
    with open(path, encoding="utf-8") as f:
        return [Profile.from_dict(json.loads(line)) for line in f if line.strip()]


def stratified(profiles: Sequence[Profile], n: int) -> list[Profile]:
    """`n` profiles balanced over family x vagueness: the same number from each cell (in file order), the cells
    taken in turn until `n`. With 3 families and 2 vagueness levels, 48 gives 8 per cell."""
    cells: dict[tuple[str, str], list[Profile]] = {}
    for p in profiles:
        cells.setdefault((p.family, p.vagueness), []).append(p)
    keys = [(f, v) for f in FAMILIES for v in VAGUENESS if (f, v) in cells]
    out: list[Profile] = []
    depth = 0
    while len(out) < n and any(depth < len(cells[k]) for k in keys):
        for k in keys:
            if len(out) < n and depth < len(cells[k]):
                out.append(cells[k][depth])
        depth += 1
    return out

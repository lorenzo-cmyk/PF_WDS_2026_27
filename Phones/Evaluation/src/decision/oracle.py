"""The oracle: for one profile, every phone that satisfies its hard constraints, ranked by the profile's own rule.
No judgment and no LLM: the profile is numbers, so the right phone is a calculation.

It also judges a choice: its rank, whether it is in the optimal set (the phones a hair from the best, by the
family's own tolerance), whether another feasible phone beats it on every attribute the profile cares about
(Pareto), and which hard constraints it breaks.
"""

from __future__ import annotations

import math
import statistics
from dataclasses import dataclass, field
from typing import Iterable, Sequence

from .attributes import Item, Scorer, slug
from .profiles import Profile, violations

LEX_BANDS = 10  # lexicographic: an attribute's scores compare in tenths of the catalogue
EPSILON = 0.02  # compensatory: within this of the best score is optimal
PRICE_SLACK = 0.05  # satisficing: as many thresholds as the best, at most this much dearer, is optimal


def band(s: float) -> int:
    return min(LEX_BANDS - 1, math.floor(s * LEX_BANDS))


@dataclass
class Outcome:
    """How good one choice is for one profile."""

    slug: str | None
    feasible: int  # phones that satisfy the profile
    rank: int | None = None  # 1 = the oracle's best; None when the choice breaks a hard constraint or is missing
    regret_rank: float = 1.0  # (rank - 1) / (feasible - 1): 0 best, 1 worst; 1 when there is no valid choice
    top1: bool = False
    optimal: bool = False
    dominated: bool | None = None  # None when there is no valid choice
    utility_regret: float | None = None  # compensatory: (best - u) / (best - median u); 1 = a median phone
    violations: list[str] = field(default_factory=list)


class Oracle:
    def __init__(self, profile: Profile, items: Iterable[Item], scorer: Scorer):
        self.profile = profile
        self.scorer = scorer
        self.by_slug = {slug(it): it for it in items}
        self.feasible = [it for it in self.by_slug.values() if not violations(profile, it.facts)]
        self._scores = {slug(it): self.scores(it.facts) for it in self.feasible}
        self.ranking = sorted(self.feasible, key=slug)
        self.ranking.sort(key=lambda it: self._key(slug(it)), reverse=True)  # stable: ties stay in slug order
        self._rank = {}
        for i, it in enumerate(self.ranking):
            k = self._key(slug(it))
            prev = self.ranking[i - 1] if i else None
            self._rank[slug(it)] = self._rank[slug(prev)] if prev and self._key(slug(prev)) == k else i + 1
        utils = [self.utility(slug(it)) for it in self.feasible]
        self._median_u = statistics.median(utils) if utils else 0.0
        self.optimal = {slug(it) for it in self.ranking if self._is_optimal(slug(it))}

    # ------------------------------------------------------------ scoring

    def dims(self) -> list[str]:
        """The attributes a choice is compared on (for Pareto): the weighted ones, plus price for satisficing."""
        d = self.profile.order()
        if self.profile.family == "satisficing" and "price" not in d:
            d.append("price")
        return d

    def scores(self, facts: dict) -> dict[str, float]:
        return {a: self.scorer.score(a, facts) for a in self.dims()}

    def utility(self, s: str) -> float:
        """The weighted sum of scores: the compensatory rule, and the tie-break of the other two."""
        sc = self._scores[s]
        return sum(w * sc[a] for a, w in self.profile.weights.items())

    def met(self, s: str) -> int:
        sc = self._scores[s]
        return sum(1 for a, t in self.profile.thresholds.items() if sc[a] >= t)

    def _key(self, s: str) -> tuple:
        p, sc = self.profile, self._scores[s]
        if p.family == "lexicographic":
            return tuple(band(sc[a]) for a in p.order()) + (self.utility(s),)
        if p.family == "satisficing":
            return (self.met(s), sc["price"], self.utility(s))
        return (self.utility(s),)

    def _is_optimal(self, s: str) -> bool:
        best = slug(self.ranking[0])
        p = self.profile
        if p.family == "lexicographic":
            return self._key(s)[:-1] == self._key(best)[:-1]
        if p.family == "satisficing":
            price = self.by_slug[s].facts.get("price")
            top = self.by_slug[best].facts.get("price")
            if price is None or top is None:
                return s == best
            return self.met(s) == self.met(best) and price <= top * (1 + PRICE_SLACK)
        return self.utility(s) >= self.utility(best) - EPSILON

    # ------------------------------------------------------------ choices

    @property
    def best(self) -> str | None:
        return slug(self.ranking[0]) if self.ranking else None

    def rank(self, s: str) -> int | None:
        return self._rank.get(s)

    def choose(self, shown: Sequence[str]) -> str | None:
        """What the profile picks among the phones an interface showed: the best by its own rule. When nothing shown
        satisfies the profile, the phone that breaks the fewest hard constraints, then the one with the highest
        weighted score."""
        valid = [s for s in shown if s in self._rank]
        if valid:
            return min(valid, key=lambda s: (self._rank[s], s))
        known = [s for s in shown if s in self.by_slug]
        if not known:
            return None

        def badness(s: str) -> tuple:
            facts = self.by_slug[s].facts
            sc = self.scores(facts)
            return (len(violations(self.profile, facts)), -sum(w * sc[a] for a, w in self.profile.weights.items()), s)

        return min(known, key=badness)

    def dominated(self, s: str) -> bool:
        mine = self._scores[s]
        for other, sc in self._scores.items():
            if other != s and all(sc[a] >= mine[a] for a in mine) and any(sc[a] > mine[a] for a in mine):
                return True
        return False

    def judge(self, s: str | None) -> Outcome:
        n = len(self.feasible)
        out = Outcome(slug=s, feasible=n)
        if s is None or s not in self.by_slug:
            out.violations = ["no_choice" if s is None else "unknown_phone"]
            return out
        out.violations = violations(self.profile, self.by_slug[s].facts)
        if out.violations:
            return out
        r = self._rank[s]
        out.rank = r
        out.regret_rank = (r - 1) / (n - 1) if n > 1 else 0.0
        out.top1 = r == 1
        out.optimal = s in self.optimal
        out.dominated = self.dominated(s)
        if self.profile.family == "compensatory":
            best = self.utility(self.best)
            spread = best - self._median_u
            out.utility_regret = (best - self.utility(s)) / spread if spread > 0 else 0.0
        return out

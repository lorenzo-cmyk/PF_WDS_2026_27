"""What a profile can care about: the catalogue's facts (the same definitions as the filters and the assistant's
`phones` table), each with the direction that is better, and the score that makes them comparable.

The score of a value is its mid-rank percentile in the whole catalogue, turned so that 1 is best: no units, no
arbitrary scales (mAh against grams), and the same for every profile. A phone with no value for an attribute
scores 0 on it: "not listed" counts as the worst, never as average.
"""

from __future__ import annotations

import bisect
from dataclasses import dataclass
from typing import Iterable, Protocol

from phonefinder.catalogue import SWITCHES


@dataclass(frozen=True)
class Attribute:
    key: str  # its name in profiles
    fact: str  # the catalogue fact it reads
    higher_is_better: bool
    sort: str  # the catalogue's sort key for it


ATTRIBUTES: dict[str, Attribute] = {
    a.key: a
    for a in (
        Attribute("price", "price", False, "price"),
        Attribute("battery", "battery", True, "battery"),
        Attribute("weight", "weight", False, "weight"),
        Attribute("big_screen", "screen", True, "screen"),
        Attribute("small_screen", "screen", False, "screen"),
        Attribute("charging", "charging", True, "charging"),
        Attribute("refresh", "refresh", True, "refresh"),
        Attribute("storage", "storage", True, "storage"),
        Attribute("ram", "ram", True, "ram"),
    )
}

# Attributes no profile wants together.
EXCLUSIVE: list[frozenset[str]] = [frozenset({"big_screen", "small_screen"})]

# Hard constraints a profile may set, as the catalogue's switches ("5g", "nfc", ...).
HARD_SWITCHES: list[str] = list(SWITCHES)


class Item(Protocol):
    """A phone as the evaluation sees it: the catalogue's `Phone` fits."""

    rec: dict
    facts: dict


def slug(item: Item) -> str:
    return item.rec["slug"]


class Scorer:
    """Percentile scores over a fixed population (the catalogue)."""

    def __init__(self, items: Iterable[Item]):
        items = list(items)
        facts = {a.fact for a in ATTRIBUTES.values()}
        self._values = {f: sorted(it.facts[f] for it in items if it.facts.get(f) is not None) for f in facts}

    def score(self, key: str, facts: dict) -> float:
        a = ATTRIBUTES[key]
        v = facts.get(a.fact)
        vals = self._values[a.fact]
        if v is None or not vals:
            return 0.0
        below = bisect.bisect_left(vals, v)
        above = len(vals) - bisect.bisect_right(vals, v)
        equal = len(vals) - below - above
        better_than = below if a.higher_is_better else above
        return (better_than + 0.5 * equal) / len(vals)

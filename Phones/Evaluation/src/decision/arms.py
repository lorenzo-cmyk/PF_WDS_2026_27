"""Arms with no LLM: what each one shows the profile. The choice is always the oracle's `choose` over what was
shown (the profile decides), so an arm is judged only on the phones it puts in front of the user.

  filters  a rule-based user of the catalogue: its stated hard constraints as filters, sorted by its most
           important attribute, looking at the first N results (the catalogue's own search, as /api/phones runs
           it). Its implicit constraints are not typed: it skips such phones among those it sees
  random   one phone drawn among those that satisfy the profile: the floor any interface should beat
"""

from __future__ import annotations

import random
from dataclasses import dataclass

from phonefinder.catalogue import Catalogue, Query, search

from .attributes import ATTRIBUTES, slug
from .oracle import Oracle
from .profiles import Profile


@dataclass
class Shown:
    arm: str
    profile: str
    shown: list[str]


def filters_query(p: Profile) -> Query:
    """The catalogue query a rule-based user sets: its stated hard constraints (not the implicit ones), sorted by its
    top attribute."""
    top = ATTRIBUTES[p.order()[0]]
    return Query(
        price=(None, p.budget),
        weight=p.max_weight,
        screen=(None, p.max_screen),
        features=list(p.switches),
        sort=top.sort,
        dir="desc" if top.higher_is_better else "asc",
    )


def filters_arm(cat: Catalogue, p: Profile, n_seen: int) -> Shown:
    """The first `n_seen` results of the catalogue for the profile's filters and sort, page after page."""
    q = filters_query(p)
    shown: list[str] = []
    page = 1
    while len(shown) < n_seen:
        q.page = page
        res = search(cat, q, suggest=False)
        shown += [it["slug"] for it in res["items"]]
        if page >= res["pageCount"]:
            break
        page += 1
    return Shown(f"filters@{n_seen}", p.id, shown[:n_seen])


def random_arm(oracle: Oracle, rng: random.Random) -> Shown:
    pool = sorted(slug(it) for it in oracle.feasible)
    return Shown("random", oracle.profile.id, [rng.choice(pool)] if pool else [])

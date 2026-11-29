"""A small catalogue of made-up phones, built with Phone Finder's own classes so the catalogue's search runs on it."""

from __future__ import annotations

import pytest
from phonefinder.catalogue import Catalogue, Phone

SWITCH_KEYS = ("5g", "nfc", "esim", "wireless", "jack", "card", "ip68")


def phone(slug: str, brand: str = "Acme", **facts) -> Phone:
    f = {
        "brand": brand,
        "price": 300.0,
        "year": 2025,
        "screen": 6.5,
        "weight": 190.0,
        "battery": 5000,
        "refresh": 120,
        "charging": 33.0,
        "ram": 8,
        "storage": 256,
        "date": "2025-01-01",
        **{k: False for k in SWITCH_KEYS},
    }
    f.update(facts)
    name = f"{brand} {slug}"
    return Phone(
        rec={"slug": slug, "name": name, "brand": brand},
        facts=f,
        card={"slug": slug, "brand": brand, "name": name},
        cells={},
        search=name.lower(),
        compact=name.lower().replace(" ", ""),
    )


def catalogue(phones: list[Phone]) -> Catalogue:
    cat = Catalogue(phones=phones, by_slug={p.rec["slug"]: p for p in phones})
    cat.brands = sorted({p.facts["brand"] for p in phones})
    return cat


@pytest.fixture
def small():
    """Five phones with clear trade-offs between price, battery and weight."""
    return [
        phone("a", price=100.0, battery=4000, weight=150.0, **{"5g": True}),
        phone("b", price=200.0, battery=5000, weight=180.0, **{"5g": True, "nfc": True}),
        phone("c", price=300.0, battery=6000, weight=210.0, nfc=True),
        phone("d", price=400.0, battery=6000, weight=230.0, **{"5g": True}),
        phone("e", price=500.0, battery=None, weight=None, brand="Other"),
    ]


@pytest.fixture
def big():
    """Thirty phones: more than a catalogue page, for paging."""
    return [phone(f"p{i:02d}", price=100.0 + 10 * i, battery=3000 + 100 * i) for i in range(30)]


def acme_matcher(cat: Catalogue):
    """A name matcher over the `big` fixture's phones ("Acme p00" ... "Acme p29")."""
    from src.decision import names

    return names.Matcher(
        [names.Known("Acme", f"Acme p{i:02d}", f"p{i:02d}", False) for i in range(30)],
        {s: p.facts["price"] for s, p in cat.by_slug.items()},
    )


def scenario(sid="s1", persona="A student.", opening=None, **target):
    from src.decision.scenario import Scenario, Target

    return Scenario(sid, persona, Target.from_dict(target or {"models": ["a"]}), opening)

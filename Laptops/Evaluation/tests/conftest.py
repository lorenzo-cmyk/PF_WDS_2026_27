"""A small catalogue of made-up laptops, built with Laptop Finder's own classes so the catalogue's search runs on it.
The numbers are made up: the oracle compares them and does not care what unit they are in."""

from __future__ import annotations

import pytest
from laptopfinder.catalogue import Catalogue, Laptop

SWITCH_KEYS = ("dgpu", "oled", "usb4", "hdmi", "card", "wifi7")


def laptop(slug: str, brand: str = "Acme", **facts) -> Laptop:
    f = {
        "brand": brand,
        "vendor": "Intel",
        "price": 300.0,
        "offers": 5,
        "screen": 15.6,
        "weight": 190.0,
        "battery": 5000,
        "refresh": 120,
        "ram": 8,
        "storage": 256,
        "cpu": 2,
        "gpu": 1,
        "perf": 3,
        "use": {"office"},
        "os": "Windows",
        **{k: False for k in SWITCH_KEYS},
    }
    f.update(facts)
    f["ram_any"], f["storage_any"] = f["ram"], f["storage"]  # what the filters on RAM and storage read
    f["os_any"] = {f["os"]} if f["os"] else set()
    name = f"{brand} {slug}"
    return Laptop(
        rec={"slug": slug, "name": slug, "full_name": name, "brand": brand, "skus": []},
        facts=f,
        card={"slug": slug, "brand": brand, "name": slug},
        cells={},
        search=name.lower(),
        compact=name.lower().replace(" ", ""),
    )


def catalogue(laptops: list[Laptop]) -> Catalogue:
    cat = Catalogue(laptops=laptops, by_slug={p.rec["slug"]: p for p in laptops})
    cat.brands = sorted({p.facts["brand"] for p in laptops})
    return cat


@pytest.fixture
def small():
    """Five laptops with clear trade-offs between price, battery and weight."""
    return [
        laptop("a", price=100.0, battery=4000, weight=150.0, dgpu=True),
        laptop("b", price=200.0, battery=5000, weight=180.0, dgpu=True, oled=True),
        laptop("c", price=300.0, battery=6000, weight=210.0, oled=True),
        laptop("d", price=400.0, battery=6000, weight=230.0, dgpu=True),
        laptop("e", price=500.0, battery=None, weight=None, brand="Other"),
    ]


@pytest.fixture
def big():
    """Thirty laptops: more than a catalogue page, for paging."""
    return [laptop(f"p{i:02d}", price=100.0 + 10 * i, battery=3000 + 100 * i) for i in range(30)]


def acme_matcher(cat: Catalogue):
    """A name matcher over the `big` fixture's laptops ("Acme p00" ... "Acme p29")."""
    from src.decision import names

    return names.Matcher(
        [names.Known("Acme", f"Acme p{i:02d}", f"p{i:02d}") for i in range(30)],
        {s: p.facts["price"] for s, p in cat.by_slug.items()},
        inches={s: p.facts["screen"] for s, p in cat.by_slug.items()},
    )


def scenario(sid="s1", persona="A student.", opening=None, **target):
    from src.decision.scenario import Scenario, Target

    return Scenario(sid, persona, Target.from_dict(target or {"models": ["a"]}), opening)

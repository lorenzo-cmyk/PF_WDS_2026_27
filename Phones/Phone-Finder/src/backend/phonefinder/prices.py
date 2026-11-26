"""Prices from idealo.it, read from the Prices/ subproject's matches (offline, the snapshot's parsed files).

idealo is the source of the one commercial fact the catalogue shows, the lowest price on offer. It is never
the source of a technical fact: its specs are often wrong (a 2014 phone's under a 2026 name), so the
datasheet stays GSMArena's alone and only the price and the number of offers are taken from idealo's products.

One datasheet has many idealo products (a colour, a memory size: many SKUs): the cheapest of them is the
phone's price and its offers are the phone's offers; every one of them, with its own lowest price and offers, is
kept in `skus` (for the datasheet and the assistant, never the catalogue), with the GSMArena memory configuration the
matching found it to be. A product with no offer is ignored, and so is one the matching did not place on a phone.
"""

from __future__ import annotations

import datetime as dt
import json
import logging
from dataclasses import dataclass
from pathlib import Path

logger = logging.getLogger(__name__)

CURRENCY = "EUR"
IDEALO = "https://www.idealo.it/"  # the only pages a product link may point to


@dataclass(frozen=True)
class Sku:
    """One idealo product of a phone: a version (memory, colour) as idealo names and prices it."""

    name: str  # idealo's name as written: "Apple iPhone 17 256GB Sage"
    amount: float  # EUR, the lowest offer for this product
    offers: int
    idealo_id: int
    url: str | None = None
    # which of the phone's memory configurations on GSMArena it is, (RAM GB or None, storage GB), as the
    # matching decided (Prices' `memory`); None when it could not tell
    memory: tuple[float | None, float] | None = None


@dataclass(frozen=True)
class Price:
    """The lowest price found for one phone."""

    amount: float  # EUR
    offers: int  # how many offers idealo lists for the cheapest product
    idealo_id: int
    snapshot: dt.date  # the day the pages were saved: prices change daily
    url: str | None = None  # the cheapest product's page on idealo.it; None when idealo lists it without one
    skus: tuple[Sku, ...] = ()  # every product of the phone with an offer, cheapest first (ties: lower id first)


def latest_snapshot(prices_dir: Path) -> Path | None:
    """The newest `<date>/` folder that holds a parsed products and matches file (names sort by date)."""
    if not prices_dir.is_dir():
        return None
    found = [
        d
        for d in prices_dir.iterdir()
        if d.is_dir() and (d / "products.jsonl").is_file() and (d / "matches.jsonl").is_file()
    ]
    return max(found, key=lambda d: d.name) if found else None


def read_rows(path: Path):
    """The documents of a JSON Lines file, one per non-empty line."""
    with open(path, encoding="utf-8") as f:
        for line in f:
            if line.strip():
                yield json.loads(line)


def memory_of(doc: dict | None) -> tuple[float | None, float] | None:
    return (doc.get("ram_gb"), doc["storage_gb"]) if doc else None  # no RAM where GSMArena gives none


def load(prices_dir: Path | None) -> dict[str, Price]:
    """Slug -> the cheapest idealo price of the products matched to that phone, with every one of them in `skus`.
    Empty when there is no snapshot."""
    snap = latest_snapshot(prices_dir) if prices_dir else None
    if snap is None:
        logger.warning("no idealo snapshot in %s: no phone has a price", prices_dir)
        return {}
    day = dt.date.fromisoformat(snap.name)
    matched = {m["idealo_id"]: m for m in read_rows(snap / "matches.jsonl") if m.get("status") == "matched"}
    skus: dict[str, list[Sku]] = {}
    ignored = 0
    for p in read_rows(snap / "products.jsonl"):
        match = matched.get(p["id"])
        slug = match["slug"] if match else None
        price = p.get("price") or {}
        if slug is None or not p.get("offers") or price.get("currency") != CURRENCY or not price.get("amount"):
            ignored += 1
            continue
        url = p.get("url")
        skus.setdefault(slug, []).append(
            Sku(
                p.get("name") or f"idealo product {p['id']}",  # never nameless on screen
                price["amount"],
                p["offers"],
                p["id"],
                url if isinstance(url, str) and url.startswith(IDEALO) else None,
                memory_of(match.get("memory")),
            )
        )
    out: dict[str, Price] = {}
    for slug, found in skus.items():
        found.sort(key=lambda k: (k.amount, k.idealo_id))
        low = found[0]
        out[slug] = Price(low.amount, low.offers, low.idealo_id, day, low.url, tuple(found))
    logger.info(
        "prices: snapshot %s, %d matched products, %d phones priced, %d products ignored (unmatched or no valid offer)",
        snap.name,
        len(matched),
        len(out),
        ignored,
    )
    return out

"""Prices from idealo.it, read from the Prices/ subproject's matches (offline, the snapshot's parsed files).

idealo is the source of the one commercial fact the catalogue shows, the lowest price on offer. It is never
the source of a technical fact: its specs are often wrong (a 2014 phone's under a 2026 name), so the
datasheet stays GSMArena's alone and only the price and the number of offers are taken from idealo's products.

One datasheet has many idealo products (a colour, a memory size: many SKUs): the cheapest of them is the
phone's price and its offers are the phone's offers. A product with no offer is ignored, and so is one the
matching did not place on a phone.
"""

from __future__ import annotations

import datetime as dt
import json
from dataclasses import dataclass
from pathlib import Path

CURRENCY = "EUR"
IDEALO = "https://www.idealo.it/"  # the only pages a product link may point to


@dataclass(frozen=True)
class Price:
    """The lowest price found for one phone."""

    amount: float  # EUR
    offers: int  # how many offers idealo lists for the cheapest product
    idealo_id: int
    snapshot: dt.date  # the day the pages were saved: prices change daily
    url: str | None = None  # the cheapest product's page on idealo.it; None when idealo lists it without one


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


def _rows(path: Path):
    with open(path, encoding="utf-8") as f:
        for line in f:
            if line.strip():
                yield json.loads(line)


def load(prices_dir: Path | None) -> dict[str, Price]:
    """Slug -> the cheapest idealo price of the products matched to that phone. Empty when there is no snapshot."""
    snap = latest_snapshot(prices_dir) if prices_dir else None
    if snap is None:
        return {}
    day = dt.date.fromisoformat(snap.name)
    slugs = {m["idealo_id"]: m["slug"] for m in _rows(snap / "matches.jsonl") if m.get("status") == "matched"}
    best: dict[str, Price] = {}
    for p in _rows(snap / "products.jsonl"):
        slug = slugs.get(p["id"])
        price = p.get("price") or {}
        if slug is None or not p.get("offers") or price.get("currency") != CURRENCY or not price.get("amount"):
            continue
        url = p.get("url")
        cand = Price(
            price["amount"], p["offers"], p["id"], day, url if isinstance(url, str) and url.startswith(IDEALO) else None
        )
        cur = best.get(slug)
        if cur is None or (cand.amount, cand.idealo_id) < (cur.amount, cur.idealo_id):
            best[slug] = cand
    return best

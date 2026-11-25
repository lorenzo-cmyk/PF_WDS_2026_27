"""Prices from Amazon.it, read from the Prices/ subproject's extra (offline: `data/extra/amazon/parsed/`).

Amazon is an extra beside idealo, which stays the reference: its prices are never a phone's price in the catalogue,
never what puts a phone in it (a phone with no idealo offer is not in the catalogue, whatever Amazon says), and the
folder need not be there. The listings come from a catalogue scraped elsewhere and matched to GSMArena phones by Prices
(`products.jsonl`: the listing, its title and price; `matches.jsonl`: the phone and which of its memory configurations
it is). Only a listing the matching placed on a phone, with a euro price and a link on amazon.it, is read; one that is
ambiguous or unmatched is ignored.

A phone has none, one or several listings (one per memory size, mostly). Each keeps its own title, link, price and the
day it was scraped: the title is what the seller wrote, so the user can see what the price is for.
"""

from __future__ import annotations

import datetime as dt
import logging
from dataclasses import dataclass
from pathlib import Path

from .prices import CURRENCY, memory_of, read_rows

logger = logging.getLogger(__name__)

AMAZON = "https://www.amazon.it/"  # the only pages a listing's link may point to
# Words that make another model of a name (Pro, Ultra, ...): a listing whose name has one the phone's lacks is that
# other model ('C61 Pro' matched to 'C61'), not the phone, whatever the score. A colour or an edition left over is fine.
MODEL_WORDS = frozenset(
    "fe se xl xe mini max go edge note flip fold air neo lite pro plus ultra power play prime active turbo pad".split()
)


@dataclass(frozen=True)
class AmazonSku:
    """One Amazon.it listing of a phone: a version (memory, colour) as a seller titles and prices it."""

    title: str  # as the seller wrote it: "Apple iPhone 17 256 GB: display 6,3" con ProMotion, ..."
    amount: float  # EUR
    asin: str
    url: str
    seen: dt.date  # the day it was scraped: prices change daily
    # which of the phone's memory configurations on GSMArena it is, (RAM GB or None, storage GB), as the matching
    # decided (Prices' `memory`); None when it could not tell
    memory: tuple[float | None, float] | None = None


def _day(stamp: str | None) -> dt.date | None:
    try:
        return dt.datetime.fromisoformat(stamp or "").date()
    except ValueError:
        return None


def _sku(product: dict, match: dict | None) -> AmazonSku | None:
    """The listing as a sku, or None when it is not one: not matched, no euro price, no link on amazon.it, no title or
    no day to show."""
    price, url, seen = product.get("price") or {}, product.get("url"), _day(product.get("scraped_at"))
    if match is None or price.get("currency") != CURRENCY or not price.get("amount"):
        return None
    if MODEL_WORDS & set(match.get("left_over") or ()):
        return None
    if not (isinstance(url, str) and url.startswith(AMAZON)) or not product.get("title") or seen is None:
        return None
    return AmazonSku(product["title"], price["amount"], product["asin"], url, seen, memory_of(match.get("memory")))


def load(amazon_dir: Path | None) -> dict[str, tuple[AmazonSku, ...]]:
    """Slug -> the Amazon.it listings matched to that phone, cheapest first (ties: by asin). Empty when the folder, or
    either of its files, is not there: Amazon is optional."""
    if amazon_dir is None or not all((amazon_dir / n).is_file() for n in ("products.jsonl", "matches.jsonl")):
        logger.info("no Amazon.it prices in %s: the datasheets show idealo's alone", amazon_dir)
        return {}
    matched = {
        m["asin"]: m for m in read_rows(amazon_dir / "matches.jsonl") if m.get("status") == "matched" and "asin" in m
    }
    found: dict[str, list[AmazonSku]] = {}
    ignored = 0
    for p in read_rows(amazon_dir / "products.jsonl"):
        match = matched.get(p.get("asin"))
        try:
            sku = _sku(p, match)
        except (
            AttributeError,
            KeyError,
            TypeError,
            ValueError,
        ):  # a row Prices would not have written: the extra is optional
            logger.warning("Amazon.it listing %s is malformed: ignored", p.get("asin"))
            sku = None
        if sku is None or not match.get("slug"):
            ignored += 1
        else:
            found.setdefault(match["slug"], []).append(sku)
    out = {slug: tuple(sorted(skus, key=lambda k: (k.amount, k.asin))) for slug, skus in found.items()}
    logger.info(
        "Amazon.it prices: %d matched listings, %d phones, %d listings ignored (unmatched or no valid price)",
        len(matched),
        len(out),
        ignored,
    )
    return out

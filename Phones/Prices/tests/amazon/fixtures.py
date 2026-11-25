"""Synthetic scraped listings, products and phones for the Amazon tests."""

# pylint: disable=missing-function-docstring,too-many-arguments

import json
from pathlib import Path


def scraped(
    asin: str = "B000000001",
    title: str = 'Acme Phone 1 256GB: display 6,5" con Batteria 5000mAh',
    *,
    brand: str = "Acme",
    model: str = "Acme Phone 1",
    storage: str = "256GB",
    price: float = 299.0,
    **more,
) -> dict:
    """One listing as the scraper writes it."""
    return {
        "dedup_key": f"acme|{model.lower().replace(' ', '_')}|{storage.lower()}",
        "brand": brand,
        "model": model,
        "storage": storage,
        "discovery_query": "Acme smartphone",
        "amazon_title": title,
        "price_eur": price,
        "asin": asin,
        "url": f"https://www.amazon.it/dp/{asin}",
        "timestamp_utc": "2026-11-24T12:18:12.656436+00:00",
        **more,
    }


def product(
    asin: str = "B000000001",
    name: str | None = "Acme Phone 1",
    *,
    brand: str = "Acme",
    title: str = "Acme Phone 1 256GB",
    price: float = 299.0,
    **specs,
) -> dict:
    """An Amazon product document (what products.py writes)."""
    doc = {
        "_schema": "amazon.product/1",
        "asin": asin,
        "url": f"https://www.amazon.it/dp/{asin}",
        "title": title,
        "brand": brand,
        "model": name or brand,
        "price": {"amount": price, "currency": "EUR"},
        "scraped_at": "2026-11-24T12:18:12+00:00",
        "discovery_query": "Acme smartphone",
        "dedup_key": f"acme|{asin.lower()}",
    }
    if name:
        doc["name"] = name
    if specs:
        doc["specs"] = specs
    return doc


def write_json(path: Path, content) -> None:
    path.write_text(json.dumps(content), encoding="utf-8")


def read_jsonl(path: Path) -> list[dict]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]

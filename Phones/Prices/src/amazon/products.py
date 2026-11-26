"""
Parse the Amazon.it catalogue scraped elsewhere (this project does not scrape Amazon) into typed
JSON Lines, offline:

    uv run python -m src.amazon.products
    uv run python -m src.amazon.products --input some/other-catalogue.json

Reads data/extra/amazon/snapshot/scraped-catalogue.json, a JSON list with one object per listing
(asin, url, amazon_title, price_eur, brand, model, storage, discovery_query, dedup_key,
timestamp_utc and sometimes amazon_first_available), and writes in data/extra/amazon/parsed/:

    products.jsonl     one document per listing (models.py; schema/amazon-product.schema.json)

Every field of a listing goes into a typed field, and the title is read for the phone's name and
the figures it states (titles.py). The scraper's own `brand` and `model` are kept as written: they
are often just the title's first words. What the parse could not place, or finds in disagreement,
is a `warnings` entry in the product, never silent. Every document is validated with the Pydantic
model before anything is written: if one is invalid, nothing is written. Fields a listing does not
have are omitted, never null.

Exit status: 0 if all is well, 1 if validation failed (nothing written) or a problem was reported
(files written): an asin that is there twice.
"""

from __future__ import annotations

import argparse
import json
import logging
import re
import sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

from ..common.documents import prune, report_validation, validate as validate_documents
from ..common.errors import InputError
from ..common.files import jsonl, write_all
from ..common.logs import configure_logging
from ..common.paths import AMAZON_PARSED, AMAZON_SNAPSHOT, ROOT
from ..matching.score import idealo_storage_mb
from ..parsers.text import squash
from . import titles
from .models import DOCUMENTS

logger = logging.getLogger(__name__)

SCHEMA = "amazon.product/1"
KNOWN_FIELDS = frozenset(
    "asin url amazon_title price_eur brand model storage discovery_query dedup_key "
    "timestamp_utc amazon_first_available".split()
)
UNKNOWN_STORAGE = "UNKNOWN"  # what the scraper writes where it found none
SCRAPED_STORAGE = re.compile(r"^(\d+)\s*(GB|TB)$", re.IGNORECASE)  # '256GB', '1TB'


def read_catalogue(path: Path) -> list[dict]:
    """The scraped listings. Raises InputError when the file is missing or is not a list of
    objects."""
    if not path.is_file():
        raise InputError(f"{path}: no scraped catalogue (scraping Amazon is not done here)")
    try:
        listings = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as error:
        raise InputError(f"{path}: not JSON: {error}") from error
    if not isinstance(listings, list) or not all(isinstance(item, dict) for item in listings):
        raise InputError(f"{path}: expected a list of objects, one per listing")
    return listings


def scraped_at(text: str) -> str:
    """'2026-11-24T12:18:12.656436+00:00' -> '2026-11-24T12:18:12+00:00' (UTC, to the second)."""
    moment = datetime.fromisoformat(
        text.removesuffix("Z") + "+00:00" if text.endswith("Z") else text
    )
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=timezone.utc)
    return moment.astimezone(timezone.utc).replace(microsecond=0).isoformat()


def _show(size: dict) -> str:
    return f"{size['amount']} {size['unit']}"


def _scraped_storage(text: str | None, warnings: list[str]) -> dict | None:
    """The scraper's '256GB' or '1TB' as a size; None where it found none."""
    if text is None or text == UNKNOWN_STORAGE:
        return None
    found = SCRAPED_STORAGE.match(text)
    if not found:
        warnings.append(f"storage not recognized: {text!r}")
        return None
    return {"amount": int(found.group(1)), "unit": found.group(2).upper()}


def _specs(title: str, scraped_storage: str | None, warnings: list[str]) -> dict:
    """What the title says, and the scraper's storage where the title says none; where they
    disagree, the title wins and the warning keeps what the scraper said."""
    specs = titles.sizes(title)
    scraped = _scraped_storage(scraped_storage, warnings)
    if scraped and "storage" not in specs:
        specs["storage"] = scraped
    elif scraped and idealo_storage_mb(scraped) != idealo_storage_mb(specs["storage"]):
        warnings.append(
            f"storage: the scraper says {_show(scraped)}, the title says {_show(specs['storage'])}"
        )
    if (inches := titles.inches(title)) is not None:
        specs["display"] = {"inches": inches}
    if (mah := titles.battery_mah(title)) is not None:
        specs["battery_mah"] = mah
    return specs


def parse_listing(raw: dict) -> dict:
    """The product document of one scraped listing. Raises KeyError, TypeError, AttributeError or ValueError for a listing
    that lacks a field or has one the parse cannot read."""
    title = squash(raw["amazon_title"])
    warnings = [f"field not read: {key}" for key in sorted(set(raw) - KNOWN_FIELDS)]
    specs = _specs(title, raw.get("storage"), warnings)
    name = titles.model_name(title)
    if not name:
        warnings.append("no name could be read from the title")
    doc = {
        "_schema": SCHEMA,
        "asin": raw["asin"],
        "url": raw["url"],
        "title": title,
        "brand": squash(raw["brand"]),
        "model": squash(raw["model"]) or None,
        "name": name or None,
        "specs": specs,
        "price": {"amount": raw["price_eur"], "currency": "EUR"},
        "scraped_at": scraped_at(raw["timestamp_utc"]),
        "first_available": raw.get("amazon_first_available"),
        "discovery_query": raw["discovery_query"],
        "dedup_key": raw["dedup_key"],
        "warnings": warnings,
    }
    return prune(doc, set())


def build(listings: list[dict]) -> tuple[list[dict], list[str]]:
    """-> (the documents of the listings that could be read, what could not)."""
    docs, errors = [], []
    for number, raw in enumerate(listings, 1):
        try:
            docs.append(parse_listing(raw))
        except (AttributeError, KeyError, TypeError, ValueError) as error:
            key = raw.get("asin", f"#{number}")
            logger.debug("listing %s cannot be read: %r", key, error)
            errors.append(f"listing {key}: cannot be read ({error.__class__.__name__}: {error})")
    return docs, errors


def validate(docs: list[dict]) -> tuple[list[dict], list[str]]:
    """Every document through its model, which must not change it. -> (dumped, errors)."""
    return validate_documents(docs, DOCUMENTS["products"][1], "product")


def problems(docs: list[dict]) -> list[str]:
    """What is wrong with the catalogue as a whole: an asin that is there twice."""
    twice = sorted(asin for asin, n in Counter(d["asin"] for d in docs).items() if n > 1)
    return [f"asin {asin} is there more than once" for asin in twice]


def write(docs: list[dict], directory: Path) -> None:
    """Write products.jsonl, all or nothing."""
    directory.mkdir(parents=True, exist_ok=True)
    write_all({directory / "products.jsonl": jsonl(docs)})


def report(docs: list[dict]) -> None:
    """Counts worth checking after a run."""

    def count(label: str, found) -> None:
        print(f"{label}: {sum(1 for d in docs if found(d))} of {len(docs)}")

    count("name read from the title", lambda d: "name" in d)
    count("storage", lambda d: "storage" in d.get("specs", {}))
    count("RAM", lambda d: "ram" in d.get("specs", {}))
    count("display", lambda d: "display" in d.get("specs", {}))
    count("battery", lambda d: "battery_mah" in d.get("specs", {}))
    warned = Counter(w.split(":")[0] for d in docs for w in d.get("warnings", []))
    print("warnings:", dict(warned) or "none")


def main(argv: list[str] | None = None) -> int:
    """Parse, validate, write, report."""
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n", maxsplit=1)[0])
    parser.add_argument("--input", type=Path, default=AMAZON_SNAPSHOT, help="the scraped catalogue")
    parser.add_argument(
        "--output", type=Path, default=AMAZON_PARSED, help="where products.jsonl goes"
    )
    args = parser.parse_args(argv)
    configure_logging()
    try:
        listings = read_catalogue(args.input)
    except InputError as error:
        raise SystemExit(str(error)) from error
    logger.info("parsing %d listings of %s", len(listings), args.input.name)
    docs, errors = build(listings)
    docs, more = validate(docs)
    if report_validation(errors + more, "Pydantic model"):
        logger.error("%d listings failed: nothing written", len(errors) + len(more))
        return 1
    found = problems(docs)
    for problem in found:
        print("problem:", problem)
        logger.warning(problem)
    write(docs, args.output)
    try:
        shown = args.output.relative_to(ROOT)
    except ValueError:
        shown = args.output
    print(f"written to {shown}/")
    logger.info("wrote %d products to %s", len(docs), args.output)
    report(docs)
    return 1 if found else 0


if __name__ == "__main__":
    sys.exit(main())

"""
Match the Amazon listings to GSMArena phones, offline:

    uv run python -m src.amazon.matching
    uv run python -m src.amazon.matching --idealo 2026-11-23

Reads data/extra/amazon/parsed/products.jsonl (written by src.amazon.products) and the phones of
Datasheets (../Datasheets/data/parsed/: devices.jsonl, datasheets.jsonl), and writes beside it:

    matches.jsonl   one document per listing (models.py; schema/amazon-match.schema.json)
    matches.csv     the same as a table: the listing (title, link, price) next to its phone

The decision is idealo's: the same matcher (src.matching), the same scoring of the name and of the
facts both sides give, the same memory configurations of the datasheet. A listing only has to be
put in the shape of an idealo product first: its name is the one read from the title, its maker
is looked up from the name (makers.py: 'POCO' is Xiaomi), its facts are the ones the title states.
The matcher learns what a colour or an edition is from idealo's products (the latest parsed
snapshot, or --idealo), which are many and the reference; without them colours go unrecognised
and cost a little score.

There are no overrides: Amazon is an extra, and what is ambiguous stays ambiguous. Every document
is validated before anything is written. Exit status: 0 if all is well, 1 if validation failed
(nothing written).
"""

from __future__ import annotations

import argparse
import json
import logging
import sys
from collections import Counter
from pathlib import Path

from ..common.documents import prune, report_validation, validate as validate_documents
from ..common.files import jsonl, newest_folder, write_all
from ..common.logs import configure_logging
from ..common.paths import AMAZON_PARSED, DATASHEETS_DIR, PARSED_DIR, ROOT
from ..common.tables import as_csv, cell
from ..matching.documents import decided, phone_columns
from ..matching.match import Decision, Matcher
from ..matching.pool import load_pool
from .makers import Makers
from .models import DOCUMENTS

logger = logging.getLogger(__name__)

SCHEMA = "amazon.match/1"
SIDE = "amazon"  # the key of what the listing says in a fact


def idealo_products(snapshot: str | None) -> list[dict]:
    """The parsed products of idealo's snapshot (the latest by default); none, with a warning,
    when there is no such snapshot."""
    directory = PARSED_DIR / snapshot if snapshot else newest_folder(PARSED_DIR, "products.jsonl")
    path = directory / "products.jsonl" if directory else None
    if path is None or not path.is_file():
        logger.warning("no idealo products in %s: colours are not learned", PARSED_DIR)
        return []
    logger.info("learning colours from the idealo products of %s", directory.name)
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]


def as_idealo(product: dict, makers: Makers) -> dict:
    """The product in the shape the matcher takes (an idealo product's): `brand` is the maker's
    name on GSMArena where the name says it, and there is no year to compare."""
    name = product.get("name", "")
    return {
        "id": product["asin"],
        "name": name,
        "brand": makers.of(name, product["brand"]),
        "specs": product.get("specs", {}),
        "occurrences": [{}],
    }


def match_doc(product: dict, listing: dict, decision: Decision | None) -> dict:
    """The document of what the matcher decided about a product (`listing`: as_idealo of it, and
    `decision` None for a product with no name to compare)."""
    doc: dict = {"_schema": SCHEMA, "asin": product["asin"], "brand": listing["brand"]}
    if decision is None:
        return {**doc, "status": "unmatched", "reason": "no_name"}
    doc.update({"name": listing["name"], "status": decision.status})
    doc.update(decided(decision, listing, SIDE))
    return doc


def build(products: list[dict], matcher: Matcher, makers: Makers) -> list[dict]:
    """One document per product, in the products' order."""
    docs = []
    for product in products:
        listing = as_idealo(product, makers)
        decision = matcher.decide(listing) if listing["name"] else None
        docs.append(match_doc(product, listing, decision))
    return [prune(d, set()) for d in docs]


def validate(docs: list[dict]) -> tuple[list[dict], list[str]]:
    """Every document through its model, which must not change it. -> (dumped, errors)."""
    return validate_documents(docs, DOCUMENTS["matches"][1], "match")


CSV_COLUMNS = [
    "asin", "amazon_title", "amazon_url", "price_eur", "name", "brand", "status", "confidence",
    "score", "gsmarena_id", "gsmarena_name", "gsmarena_memory", "gsmarena_url", "reason",
]  # fmt: skip


def table(docs: list[dict], products: list[dict]) -> str:
    """matches.csv: one row per listing, the Amazon side next to the phone it was matched to."""
    by_asin = {p["asin"]: p for p in products}
    return as_csv(CSV_COLUMNS, (_row(doc, by_asin[doc["asin"]]) for doc in docs))


def _row(doc: dict, product: dict) -> dict:
    return {
        "asin": doc["asin"],
        "amazon_title": cell(product["title"]),
        "amazon_url": product["url"],
        "price_eur": product["price"]["amount"],
        "name": cell(doc.get("name", "")),
        "brand": cell(doc["brand"]),
        "status": doc["status"],
        **phone_columns(doc),
    }


def write(docs: list[dict], table_text: str, directory: Path) -> None:
    """Write matches.jsonl and matches.csv, all or none."""
    directory.mkdir(parents=True, exist_ok=True)
    write_all({directory / "matches.jsonl": jsonl(docs), directory / "matches.csv": table_text})


def report(docs: list[dict]) -> None:
    """Counts worth checking after a run."""
    print("status:", dict(Counter(d["status"] for d in docs)))
    print(
        "confidence:", dict(Counter(d.get("confidence") for d in docs if d["status"] == "matched"))
    )
    print("unmatched:", dict(Counter(d["reason"] for d in docs if d["status"] == "unmatched")))
    matched = [d for d in docs if d["status"] == "matched"]
    print(
        f"memory configuration: {sum('memory' in d for d in matched)} of {len(matched)} matched "
        "listings (the others: the title gives no storage, it comes with several RAMs, the sizes "
        "are not one of the datasheet's, or the phone has no datasheet)"
    )


def main(argv: list[str] | None = None) -> int:
    """Match, validate, write, report."""
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n", maxsplit=1)[0])
    parser.add_argument(
        "--directory", type=Path, default=AMAZON_PARSED, help="where products.jsonl is"
    )
    parser.add_argument(
        "--datasheets", type=Path, default=DATASHEETS_DIR, help="Datasheets' data/parsed/"
    )
    parser.add_argument(
        "--idealo", help="folder name in data/parsed/ to learn colours from (default: the latest)"
    )
    args = parser.parse_args(argv)
    configure_logging()
    if not (args.directory / "products.jsonl").is_file():
        raise SystemExit(f"{args.directory}: no products.jsonl, run src.amazon.products first")
    if not (args.datasheets / "devices.jsonl").is_file():
        raise SystemExit(f"{args.datasheets}: no devices.jsonl, run the Datasheets parsers first")
    products = [
        json.loads(line)
        for line in (args.directory / "products.jsonl").read_text(encoding="utf-8").splitlines()
    ]
    logger.info("matching %d Amazon listings", len(products))
    pool = load_pool(args.datasheets)
    logger.info("%d GSMArena phones loaded from %s", len(pool), args.datasheets)
    matcher = Matcher(pool, idealo_products(args.idealo))
    docs = build(products, matcher, Makers(pool))
    docs, errors = validate(docs)
    if report_validation(errors, "Pydantic model"):
        logger.error("%d documents failed validation: nothing written", len(errors))
        return 1
    write(docs, table(docs, products), args.directory)
    try:
        shown = args.directory.relative_to(ROOT)
    except ValueError:
        shown = args.directory
    print(f"written to {shown}/")
    logger.info("wrote %d match documents to %s", len(docs), args.directory)
    report(docs)
    return 0


if __name__ == "__main__":
    sys.exit(main())

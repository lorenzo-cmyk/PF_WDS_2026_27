"""
Match the products of a parsed snapshot to GSMArena phones, offline:

    uv run python -m src.matching                          # the latest parsed snapshot
    uv run python -m src.matching --snapshot 2026-11-23

Reads data/parsed/<snapshot>/products.jsonl (written by src.parsers.products) and the phones of
Datasheets (../Datasheets/data/parsed/: devices.jsonl, datasheets.jsonl), applies the decisions
in overrides.tsv, and writes in data/parsed/<snapshot>/:

    matches.jsonl   one document per product (models.py; schema/match.schema.json)
    matches.csv     the same as a table: the idealo product (name, url, price) next to its phone
    review.tsv      the products a person should look at: ambiguous, or with a close phone
                    but too low a score; add the answer to overrides.tsv

Every document is validated before anything is written. Exit status: 0 if all is well, 1 if
validation failed (nothing written) or an override names a phone GSMArena does not have (files
written). Products that are ambiguous or unmatched do not change it: that is the review list.
"""

from __future__ import annotations

import argparse
import json
import logging
import sys
from collections import Counter
from pathlib import Path

from ..common.documents import prune, report_validation, validate as validate_documents
from ..common.errors import InputError
from ..common.files import jsonl, newest_folder, write_all
from ..common.logs import configure_logging
from ..common.paths import DATASHEETS_DIR, PARSED_DIR, ROOT
from ..common.tables import as_csv, cell
from .documents import about, decided, identity, phone_columns
from .match import Decision, Matcher
from .models import DOCUMENTS
from .overrides import Override, OverridesError, load_overrides
from .pool import Device, load_pool
from .score import Candidate

logger = logging.getLogger(__name__)

OVERRIDES_FILE = ROOT / "overrides.tsv"
SCHEMA = "idealo.match/1"
SIDE = "idealo"  # the key of what the product says in a fact
REVIEW_FROM = 1.0  # an unmatched product is reviewed when its best phone scored at least this


def match_doc(snapshot: str, product: dict, decision: Decision) -> dict:
    """The document of what the algorithm decided."""
    doc: dict = {
        "_schema": SCHEMA,
        "snapshot": snapshot,
        "idealo_id": product["id"],
        "name": product["name"],
        "brand": product["brand"],
        "status": decision.status,
        "method": "algorithm",
    }
    doc.update(decided(decision, product, SIDE))
    return doc


def override_doc(
    snapshot: str,
    product: dict,
    override: Override,
    device: Device | None,
    scored: Candidate | None,
) -> dict:
    """The document of what a person decided."""
    doc: dict = {
        "_schema": SCHEMA,
        "snapshot": snapshot,
        "idealo_id": product["id"],
        "name": product["name"],
        "brand": product["brand"],
        "status": "matched" if device else "unmatched",
        "method": "override",
        "note": override.note or None,
    }
    if device and scored:
        doc.update(identity(device, product))
        doc.update(about(scored, SIDE))
    return doc


def build(
    snapshot: str, products: list[dict], matcher: Matcher, by_id: dict[int, Device], overrides: dict
) -> tuple[list[dict], list[str]]:
    """`by_id`: the pool's phones by GSMArena id. -> (documents, problems)."""
    docs, problems = [], []
    for product in products:
        decision = matcher.decide(product)
        override = overrides.get(product["id"])
        if override is None:
            docs.append(match_doc(snapshot, product, decision))
        elif override.gsmarena_id is None:
            docs.append(override_doc(snapshot, product, override, None, None))
        elif override.gsmarena_id in by_id:
            device = by_id[override.gsmarena_id]
            docs.append(
                override_doc(
                    snapshot, product, override, device, matcher.score_one(product, device)
                )
            )
        else:
            logger.warning(
                "override %s: GSMArena has no phone %s", product["id"], override.gsmarena_id
            )
            problems.append(
                f"override {product['id']}: GSMArena has no phone {override.gsmarena_id}"
            )
            docs.append(match_doc(snapshot, product, decision))
    return [prune(d, set()) for d in docs], problems


def validate(docs: list[dict]) -> tuple[list[dict], list[str]]:
    """Every document through its model, which must not change it. -> (dumped, errors)."""
    return validate_documents(docs, DOCUMENTS["matches"][1], "match")


def review_rows(docs: list[dict]) -> list[str]:
    """TSV lines of what a person should look at."""
    rows = ["idealo_id\tname\tstatus\tbest\tscore\tnext\tscore"]
    for doc in docs:
        if doc["method"] == "override" or doc["status"] == "matched":
            continue
        close = doc.get("candidates", [])
        if doc["status"] == "unmatched" and (not close or close[0]["score"] < REVIEW_FROM):
            continue  # nothing even close: GSMArena most likely does not have the phone
        cells = [str(doc["idealo_id"]), doc["name"], doc["status"]]
        for candidate in close[:2]:
            cells += [f"{candidate['gsmarena_id']} {candidate['name']}", str(candidate["score"])]
        rows.append("\t".join(cells))
    return rows


CSV_COLUMNS = [
    "idealo_id", "idealo_name", "idealo_brand", "idealo_url", "price_eur", "status", "method",
    "confidence", "score", "gsmarena_id", "gsmarena_name", "gsmarena_memory", "gsmarena_url",
    "reason", "note",
]  # fmt: skip


def table(docs: list[dict], products: list[dict]) -> str:
    """matches.csv: one row per product, the idealo side next to the phone it was matched to."""
    by_id = {p["id"]: p for p in products}
    return as_csv(CSV_COLUMNS, (_row(doc, by_id[doc["idealo_id"]]) for doc in docs))


def _row(doc: dict, product: dict) -> dict:
    return {
        "idealo_id": doc["idealo_id"],
        "idealo_name": cell(doc["name"]),
        "idealo_brand": cell(doc["brand"]),
        "idealo_url": product.get("url", ""),
        "price_eur": product["price"]["amount"],
        "status": doc["status"],
        "method": doc["method"],
        "note": cell(doc.get("note", "")),
        **phone_columns(doc),
    }


def write(docs: list[dict], review: list[str], directory: Path, csv_text: str = "") -> None:
    """Write the three files, all or none."""
    directory.mkdir(parents=True, exist_ok=True)
    write_all(
        {
            directory / "matches.jsonl": jsonl(docs),
            directory / "review.tsv": "\n".join(review) + "\n",
            directory / "matches.csv": csv_text,
        }
    )


def report(docs: list[dict]) -> None:
    """Counts worth checking after a run."""
    status = Counter(d["status"] for d in docs)
    print(
        "status:", dict(status), "| confidence:", dict(Counter(d.get("confidence") for d in docs))
    )
    print("method:", dict(Counter(d["method"] for d in docs)))
    absent = Counter(d["brand"] for d in docs if d.get("reason") == "no_candidate")
    listed = ", ".join(f"{b} {n}" for b, n in absent.most_common(8))
    print(
        f"no phone of the brand on GSMArena: {sum(absent.values())} products"
        + (f", {listed}" if listed else "")
    )
    matched = [d for d in docs if d["status"] == "matched"]
    print(
        f"memory configuration: {sum('memory' in d for d in matched)} of {len(matched)} matched "
        "products (the others: idealo gives no storage, its description and name disagree, the "
        "storage comes with several RAMs, the sizes are not one of the datasheet's, or the phone "
        "has no datasheet)"
    )
    review = Counter(d["brand"] for d in docs if d["status"] == "ambiguous")
    print(f"ambiguous: {sum(review.values())}", dict(review.most_common(6)))


def latest_snapshot() -> Path:
    """The newest folder of data/parsed/ that has products.jsonl."""
    found = newest_folder(PARSED_DIR, "products.jsonl")
    if not found:
        raise InputError(f"no parsed snapshot in {PARSED_DIR}: run src.parsers.products first")
    return found


def main(argv: list[str] | None = None) -> int:
    """Match, validate, write, report."""
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n", maxsplit=1)[0])
    parser.add_argument("--snapshot", help="folder name in data/parsed/ (default: the latest)")
    parser.add_argument(
        "--datasheets", type=Path, default=DATASHEETS_DIR, help="Datasheets' data/parsed/"
    )
    parser.add_argument("--overrides", type=Path, default=OVERRIDES_FILE)
    args = parser.parse_args(argv)
    configure_logging()
    try:
        directory = PARSED_DIR / args.snapshot if args.snapshot else latest_snapshot()
    except InputError as error:
        raise SystemExit(str(error)) from error
    if not (directory / "products.jsonl").is_file():
        raise SystemExit(f"{directory}: no products.jsonl, run src.parsers.products first")
    if not (args.datasheets / "devices.jsonl").is_file():
        raise SystemExit(f"{args.datasheets}: no devices.jsonl, run the Datasheets parsers first")
    products = [
        json.loads(line)
        for line in (directory / "products.jsonl").read_text(encoding="utf-8").splitlines()
    ]
    logger.info("matching %d products of %s", len(products), directory.name)
    pool = load_pool(args.datasheets)
    logger.info("%d GSMArena phones loaded from %s", len(pool), args.datasheets)
    try:
        overrides = load_overrides(args.overrides)
    except OverridesError as error:
        raise SystemExit(str(error)) from error
    for unknown in sorted(set(overrides) - {p["id"] for p in products}):
        print(f"note: override {unknown} is for a product not in {directory.name}")
        logger.warning("override %s is for a product not in %s", unknown, directory.name)
    matcher = Matcher(pool, products)
    logger.debug("matcher ready, %d overrides", len(overrides))
    docs, problems = build(
        directory.name, products, matcher, {d.gsmarena_id: d for d in pool}, overrides
    )
    for problem in problems:
        print("problem:", problem)
    docs, errors = validate(docs)
    if report_validation(errors, "Pydantic model"):
        logger.error("%d documents failed validation: nothing written", len(errors))
        return 1
    write(docs, review_rows(docs), directory, table(docs, products))
    print(f"written to {directory.relative_to(ROOT)}/")
    logger.info("wrote %d match documents to %s", len(docs), directory)
    report(docs)
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())

"""
Parse a saved snapshot of the idealo.it notebook catalogue (data/snapshots/<date>/) into typed JSON
Lines, offline:

    data/parsed/<date>/slices.jsonl     one document per slice (a brand, or a brand and a year)
    data/parsed/<date>/pages.jsonl      one document per saved listing page
    data/parsed/<date>/products.jsonl   one document per product

The parse aims to be lossless: every piece of a tile goes into a typed field, and each
description is rebuilt from the parsed fields and compared with the original, so anything lost
is reported as a warning in the product, never silently. The raw pages are never touched.

Every document is validated with the Pydantic models in models.py (the JSON Schemas in schema/
are generated from them); if any is invalid nothing is written. Fields the tile does not show are
omitted, never null. Never contacts any endpoint.

Exit status: 0 if all is well, 1 if validation failed (nothing is written) or if problems were
reported (the files are written): a page that does not match its manifest, a slice whose tiles
do not add up to the count the site announced.

    uv run python -m src.parsers.products                       # the latest snapshot
    uv run python -m src.parsers.products --snapshot 2026-11-23
"""

from __future__ import annotations

import argparse
import hashlib
import json
import logging
import re
import sys
from collections import Counter
from pathlib import Path

from ..common.documents import prune, report_validation, validate as validate_documents
from ..common.errors import InputError
from ..common.files import newest_folder, write_all
from ..common.logs import configure_logging
from ..common.paths import PARSED_DIR, ROOT, SNAPSHOTS_DIR
from ..scraper.store import read_plan
from .models import DOCUMENTS
from .tiles import is_sponsored, page_product_ids, parse_tile, split_tiles

logger = logging.getLogger(__name__)

OUT_DIR = PARSED_DIR
SCHEMA_VERSION = {
    "slices": "idealo.slice/1",
    "pages": "idealo.page/1",
    "products": "idealo.product/1",
}
FLAGS = {"from_price"}  # only when true
YEAR_SUFFIX = re.compile(r" (20\d\d)$")  # 'Lenovo 2025'
KEY_YEAR = re.compile(r"-\d+-(20\d\d)$")  # 'lenovo-1860041-2025'


def slice_year(key: str) -> int | None:
    """The year of a slice split by year (its key ends with it), else None."""
    found = KEY_YEAR.search(key)
    return int(found.group(1)) if found else None


def _page_doc(  # pylint: disable=too-many-arguments,too-many-positional-arguments
    snapshot: str, one, number: int, entry: dict, ids: list[int], sponsored: int
) -> dict:
    doc = {
        "_schema": SCHEMA_VERSION["pages"],
        "snapshot": snapshot,
        "file": f"{one.key}/{entry['file']}",
        "slice": one.key,
        "page": number,
        "url": entry["url"],
        "fetched_at": entry["fetched_at"],
        "bytes": entry["bytes"],
        "sha256": entry["sha256"],
        "items": len(ids),
        "product_ids": ids,
    }
    if sponsored:  # the adverts the page holds besides its products (see tiles.py)
        doc["sponsored"] = sponsored
    return doc


def parse_page(
    directory: Path, one, entry: dict
) -> tuple[list[tuple[int, dict]] | None, int, list[str]]:
    """One saved page -> (its products with their position among the page's tiles, how many
    sponsored tiles it holds, problems with it); no products (None) when the file is not there:
    there is no page to describe."""
    file = f"{one.key}/{entry['file']}"
    try:
        raw = (directory / entry["file"]).read_bytes()
    except FileNotFoundError:
        logger.warning("%s: listed in the manifest, not on disk", file)
        return None, 0, [f"{file}: the manifest lists it, the file is not there"]
    problems = []
    if hashlib.sha256(raw).hexdigest() != entry["sha256"]:
        problems.append(f"{file}: does not match its sha256 in the manifest")
    html = raw.decode("utf-8")
    tiles = []
    sponsored = 0
    for position, text in enumerate(split_tiles(html), 1):
        if is_sponsored(text):
            sponsored += 1
            continue
        try:
            tiles.append((position, parse_tile(text)))
        except ValueError as error:
            logger.warning("%s: tile %d could not be parsed: %s", file, position, error)
            problems.append(f"{file}: tile {position}: {error}")
    if len(tiles) + sponsored != entry["items"]:
        problems.append(
            f"{file}: {len(tiles)} products and {sponsored} sponsored tiles, "
            f"the manifest says {entry['items']} tiles"
        )
    if page_product_ids(html) != [t["id"] for _, t in tiles]:
        problems.append(f"{file}: the tiles are not the products the page announces")
    return tiles, sponsored, problems


def _slice_doc(snapshot: str, one, announced: int | None, pages: int, products: int) -> dict:
    return {
        "_schema": SCHEMA_VERSION["slices"],
        "snapshot": snapshot,
        "key": one.key,
        "label": one.label,
        "brand_id": one.ids[0],
        "brand": YEAR_SUFFIX.sub("", one.label),
        "year": slice_year(one.key),
        "announced": announced,
        "pages": pages,
        "products": products,
    }


def _product_doc(snapshot: str, one, page: dict, position: int, tile: dict) -> dict:
    """A tile's fields with where it was found: its slice, page and position."""
    occurrence = {
        "slice": one.key,
        "file": page["file"],
        "page": page["page"],
        "position": position,
        "fetched_at": page["fetched_at"],
        "year": slice_year(one.key),
    }
    return {
        **tile,
        "_schema": SCHEMA_VERSION["products"],
        "snapshot": snapshot,
        "brand_id": one.ids[0],
        "brand": YEAR_SUFFIX.sub("", one.label),
        "occurrences": [occurrence],
    }


def parse_slice(
    directory: Path, snapshot: str, one
) -> tuple[dict, list[dict], list[dict], list[str]]:
    """One slice folder -> (slice doc, page docs, product docs, problems)."""
    problems: list[str] = []
    manifest = json.loads((directory / "manifest.json").read_text(encoding="utf-8"))
    # the manifest has the key with null while the site has not said: the plan knows then
    announced = manifest.get("total")
    if announced is None:
        announced = one.count
    pages, products = [], []
    for number, entry in sorted((int(n), e) for n, e in manifest["pages"].items()):
        tiles, sponsored, more = parse_page(directory, one, entry)
        problems += more
        if tiles is None:
            continue
        doc = _page_doc(snapshot, one, number, entry, [t["id"] for _, t in tiles], sponsored)
        pages.append({**doc, "announced": announced})
        products += [_product_doc(snapshot, one, doc, at, t) for at, t in tiles]
    if announced is not None and announced != len(products):
        problems.append(f"{one.key}: {len(products)} products, the site announced {announced}")
    slice_doc = _slice_doc(snapshot, one, announced, len(pages), len(products))
    return slice_doc, pages, products, problems


def _same_product(doc: dict) -> dict:
    """What must be equal wherever a product appears (not where it is, nor which brand slice)."""
    return {k: v for k, v in doc.items() if k not in ("occurrences", "brand", "brand_id")}


def merge_products(products: list[dict]) -> tuple[list[dict], list[str]]:
    """One document per product id; the places it appears in are its occurrences."""
    merged: dict[int, dict] = {}
    problems = []
    for doc in products:
        first = merged.get(doc["id"])
        if first is None:
            merged[doc["id"]] = doc
            continue
        first["occurrences"] += doc["occurrences"]
        if _same_product(first) != _same_product(doc):
            problems.append(f"product {doc['id']}: its tiles differ between occurrences")
    return list(merged.values()), problems


def parse_snapshot(directory: Path) -> tuple[dict[str, list[dict]], list[str]]:
    """Every slice of a snapshot folder -> ({'slices', 'pages', 'products'} documents, problems)."""
    plan = read_plan(directory)
    if plan is None:
        raise InputError(f"{directory}: no plan.json, is it a snapshot?")
    out: dict[str, list[dict]] = {"slices": [], "pages": [], "products": []}
    problems: list[str] = []
    products: list[dict] = []
    for one in plan.slices:
        folder = directory / one.key
        if not (folder / "manifest.json").is_file():
            logger.warning("slice %s: not fetched", one.key)
            problems.append(f"{one.key}: not fetched")
            continue
        slice_doc, pages, tiles, more = parse_slice(folder, directory.name, one)
        logger.debug(
            "slice %s: %d pages, %d tiles, %d problems", one.key, len(pages), len(tiles), len(more)
        )
        out["slices"].append(slice_doc)
        out["pages"] += pages
        products += tiles
        problems += more
    out["products"], more = merge_products(products)
    problems += more
    announced = [s["announced"] for s in out["slices"] if s.get("announced") is not None]
    if plan.total and sum(announced) != plan.total:
        problems.append(
            f"the slices announce {sum(announced)} products, the catalogue {plan.total}"
        )
    return {k: [prune(d, FLAGS) for d in docs] for k, docs in out.items()}, problems


def validate(out: dict[str, list[dict]]) -> tuple[dict[str, list[dict]], list[str]]:
    """Validate every document with its Pydantic model (it must survive the model unchanged).
    -> (documents as dumped by the models, in schema field order; error messages)."""
    valid, errors = {}, []
    for name, docs in out.items():
        valid[name], found = validate_documents(docs, DOCUMENTS[name][1], name)
        errors += found
    return valid, errors


def write(out: dict[str, list[dict]], directory: Path) -> None:
    """Write each collection, all or none."""
    directory.mkdir(parents=True, exist_ok=True)
    write_all(
        {
            directory
            / f"{name}.jsonl": "".join(json.dumps(d, ensure_ascii=False) + "\n" for d in docs)
            for name, docs in out.items()
        }
    )


def report(out: dict[str, list[dict]]) -> None:
    """Counts and coverage worth checking after a parse."""
    products = out["products"]
    print(f"slices {len(out['slices'])}, pages {len(out['pages'])}, products {len(products)}")
    count: Counter = Counter()
    for doc in products:
        for key in ("url", "rating", "energy_class", "badges", "warnings"):
            count[key] += key in doc
        for key in doc["specs"]:
            count[f"specs.{key}"] += 1
        count["rating.count"] += "count" in doc.get("rating", {})
        count["rating.score_10"] += "score_10" in doc.get("rating", {})
        count["price.from_price"] += "from_price" in doc["price"]
    for key, n in sorted(count.items()):
        print(f"  {key:22} {n:5} {100 * n / len(products):5.1f}%")
    others = Counter(i for d in products for i in d["specs"].get("other", []))
    for item, n in others.most_common(15):
        print(f"  unrecognized description item {item!r}: {n}")


def latest_snapshot() -> Path:
    """The newest dated folder of data/snapshots/ that has a plan."""
    found = newest_folder(SNAPSHOTS_DIR, "plan.json")
    if not found:
        raise InputError(f"no snapshot with a plan.json in {SNAPSHOTS_DIR}")
    return found


def main(argv: list[str] | None = None) -> int:
    """Parse, validate, write, report."""
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n", maxsplit=1)[0])
    parser.add_argument("--snapshot", help="folder name in data/snapshots/ (default: the latest)")
    args = parser.parse_args(argv)
    configure_logging()
    try:
        directory = SNAPSHOTS_DIR / args.snapshot if args.snapshot else latest_snapshot()
        logger.info("parsing snapshot %s", directory)
        out, problems = parse_snapshot(directory)
    except InputError as error:
        raise SystemExit(str(error)) from error
    logger.info(
        "parsed %d slices, %d pages, %d products, %d problems",
        len(out["slices"]),
        len(out["pages"]),
        len(out["products"]),
        len(problems),
    )
    for problem in problems:
        print("problem:", problem)
    out, errors = validate(out)
    if report_validation(errors, "Pydantic models"):
        logger.error("%d documents failed validation: nothing written", len(errors))
        return 1
    target = OUT_DIR / directory.name
    write(out, target)
    logger.info("wrote %s", target)
    if problems:
        logger.warning("%d problems reported: the exit status is 1", len(problems))
    print(f"written to {target.relative_to(ROOT)}/")
    report(out)
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())

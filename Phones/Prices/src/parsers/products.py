"""
Parse a saved snapshot of the idealo.it catalogue (data/snapshots/<date>/) into typed JSON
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
    uv run python -m src.parsers.products --snapshot 2026-11-20
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from collections import Counter
from pathlib import Path

from pydantic import ValidationError

from ..scraper.store import read_plan
from .models import DOCUMENTS
from .text import prune
from .tiles import page_product_ids, parse_tile, split_tiles

ROOT = Path(__file__).resolve().parents[2]
SNAPSHOTS_DIR = ROOT / "data" / "snapshots"
OUT_DIR = ROOT / "data" / "parsed"
SCHEMA_VERSION = {
    "slices": "idealo.slice/1",
    "pages": "idealo.page/1",
    "products": "idealo.product/1",
}
FLAGS = {"from_price", "expandable_memory"}  # only when true
YEAR_SUFFIX = re.compile(r" (20\d\d)$")  # 'Samsung 2023'
KEY_YEAR = re.compile(r"-\d+-(20\d\d)$")  # 'samsung-1860041-2023'


def slice_year(key: str) -> int | None:
    """The year of a slice split by year (its key ends with it), else None."""
    found = KEY_YEAR.search(key)
    return int(found.group(1)) if found else None


def _page_doc(snapshot: str, one, number: int, entry: dict, ids: list[int]) -> dict:
    return {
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


def parse_page(directory: Path, one, entry: dict) -> tuple[list[tuple[int, dict]], list[str]]:
    """One saved page -> (its tiles with their position on the page, problems with it)."""
    file = f"{one.key}/{entry['file']}"
    raw = (directory / entry["file"]).read_bytes()
    problems = []
    if hashlib.sha256(raw).hexdigest() != entry["sha256"]:
        problems.append(f"{file}: does not match its sha256 in the manifest")
    html = raw.decode("utf-8")
    tiles = []
    for position, text in enumerate(split_tiles(html), 1):
        try:
            tiles.append((position, parse_tile(text)))
        except ValueError as error:
            problems.append(f"{file}: tile {position}: {error}")
    if len(tiles) != entry["items"]:
        problems.append(f"{file}: {len(tiles)} tiles, the manifest says {entry['items']}")
    if page_product_ids(html) != [t["id"] for _, t in tiles]:
        problems.append(f"{file}: the tiles are not the products the page announces")
    return tiles, problems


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
    announced = manifest.get("total", one.count)
    pages, products = [], []
    for number, entry in sorted((int(n), e) for n, e in manifest["pages"].items()):
        tiles, more = parse_page(directory, one, entry)
        problems += more
        doc = _page_doc(snapshot, one, number, entry, [t["id"] for _, t in tiles])
        pages.append({**doc, "announced": announced})
        products += [_product_doc(snapshot, one, doc, at, t) for at, t in tiles]
    if announced is not None and announced != len(products):
        problems.append(f"{one.key}: {len(products)} tiles, the site announced {announced}")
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
        raise SystemExit(f"{directory}: no plan.json, is it a snapshot?")
    out: dict[str, list[dict]] = {"slices": [], "pages": [], "products": []}
    problems: list[str] = []
    products: list[dict] = []
    for one in plan.slices:
        folder = directory / one.key
        if not (folder / "manifest.json").is_file():
            problems.append(f"{one.key}: not fetched")
            continue
        slice_doc, pages, tiles, more = parse_slice(folder, directory.name, one)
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
        model = DOCUMENTS[name][1]
        valid[name] = []
        for doc in docs:
            key = doc.get("id") or doc.get("file") or doc.get("key")
            try:
                dumped = model.model_validate(doc).model_dump(by_alias=True, exclude_none=True)
            except ValidationError as error:
                errors.append(f"{name} {key}: {error}")
                continue
            if json.dumps(dumped, sort_keys=True) != json.dumps(doc, sort_keys=True):
                errors.append(f"{name} {key}: changed by the model (types coerced?)")
            valid[name].append(dumped)
    return valid, errors


def write(out: dict[str, list[dict]], directory: Path) -> None:
    """Write each collection atomically."""
    directory.mkdir(parents=True, exist_ok=True)
    parts = {name: directory / f"{name}.jsonl.part" for name in out}
    try:
        for name, docs in out.items():  # every file is complete before the first is replaced
            with parts[name].open("w", encoding="utf-8") as handle:
                for doc in docs:
                    handle.write(json.dumps(doc, ensure_ascii=False) + "\n")
        for name, tmp in parts.items():
            tmp.replace(directory / f"{name}.jsonl")
    finally:
        for tmp in parts.values():  # what is left of a failed write
            tmp.unlink(missing_ok=True)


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
    """The newest dated folder of data/snapshots/."""
    found = sorted(p for p in SNAPSHOTS_DIR.glob("*") if (p / "plan.json").is_file())
    if not found:
        raise SystemExit(f"no snapshot with a plan.json in {SNAPSHOTS_DIR}")
    return found[-1]


def main(argv: list[str] | None = None) -> int:
    """Parse, validate, write, report."""
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n", maxsplit=1)[0])
    parser.add_argument("--snapshot", help="folder name in data/snapshots/ (default: the latest)")
    args = parser.parse_args(argv)
    directory = SNAPSHOTS_DIR / args.snapshot if args.snapshot else latest_snapshot()
    out, problems = parse_snapshot(directory)
    for problem in problems:
        print("problem:", problem)
    out, errors = validate(out)
    print(f"validation errors (Pydantic models): {len(errors)}")
    for error in errors[:20]:
        print("  ", error)
    if errors:
        print("nothing written")
        return 1
    target = OUT_DIR / directory.name
    write(out, target)
    print(f"written to {target.relative_to(ROOT)}/")
    report(out)
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())

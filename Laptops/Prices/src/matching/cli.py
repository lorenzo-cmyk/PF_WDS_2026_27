"""
Match the products of a parsed snapshot to Notebookcheck entries, offline:

    uv run python -m src.matching                          # the latest parsed snapshot
    uv run python -m src.matching --snapshot 2026-11-29

Reads data/parsed/<snapshot>/products.jsonl (written by src.parsers.products) and the library of
Datasheets (../Datasheets/data/parsed/library.jsonl), applies the decisions in overrides.tsv, and
writes in data/parsed/<snapshot>/:

    matches.jsonl   one document per product (models.py; schema/match.schema.json)
    matches.csv     the same as a table: the idealo product (name, url, price) next to its page
    review.tsv      the products a person should look at: ambiguous, or with a close entry but
                    too low a score; add the answer to overrides.tsv
    pages.tsv       the Notebookcheck pages to download: those of the matched products, then the
                    close candidates of the ambiguous ones (Datasheets: `pages FILE`)

The direction is the opposite of the phone project's: the products are the catalogue, and the
matches say which Notebookcheck pages are worth downloading (`pages` in the report).

Every document is validated before anything is written. Exit status: 0 if all is well, 1 if
validation failed (nothing written) or an override names an entry that is not in the library's
pool (files written, and the algorithm's answer is used for that product). Products that are
ambiguous or unmatched do not change it: that is the review list, and Notebookcheck has reviewed
only a part of what idealo sells. An override that no longer fits (its product is not in the
snapshot, its entry has a conflict a model does not change, or the algorithm now matches the
product to another entry that scores a point better, or matches a product the override says has
no page) is printed as a warning and listed in review.tsv as `override_<kind>`; it does not change
the exit status, and the override still wins.
"""

from __future__ import annotations

import argparse
import json
import logging
import sys
from collections import Counter
from dataclasses import dataclass
from pathlib import Path

from ..common.documents import prune, report_validation, validate as validate_documents
from ..common.errors import InputError
from ..common.files import jsonl, newest_folder, write_all
from ..common.logs import configure_logging
from ..common.paths import LIBRARY_FILE, PARSED_DIR, ROOT
from ..common.tables import as_csv, cell
from .documents import about, decided, identity
from .match import Decision, Matcher
from .models import DOCUMENTS
from .overrides import Override, OverridesError, load_overrides
from .pool import Notebook, load_pool
from .score import Candidate

logger = logging.getLogger(__name__)

OVERRIDES_FILE = ROOT / "overrides.tsv"
SCHEMA = "idealo.match/1"
STRONG = 1.0  # an override whose entry scores this much less than the algorithm's match is flagged
REVIEW_FROM = 3.0  # an unmatched product is reviewed, and an ambiguous one is downloaded, when its
# entry scored at least this


@dataclass(frozen=True)
class Finding:
    """What is wrong with an override, now: `kind` is outside_pool (its entry is not in the
    pool), not_in_snapshot, conflict (its entry differs in something a model keeps) or disagrees
    (the algorithm says otherwise, clearly)."""

    idealo_id: int
    kind: str
    text: str
    name: str = ""


def audit_override(
    product: dict, override: Override, decision: Decision, scored: Candidate | None
) -> Finding | None:
    """Does the person's answer still agree with the algorithm's? None when it does."""
    pid, name = product["id"], product["name"]
    best = decision.best if decision.status == "matched" else None
    if override.nbc_id is None:
        if best:
            text = (
                f"says no page, the algorithm matches {best.notebook.nbc_id} {best.notebook.name}"
            )
            return Finding(pid, "disagrees", f"{text} ({best.score})", name)
        return None
    if scored and scored.hard_conflicts:
        facts = ", ".join(f"{f.name} {f.idealo} / {f.notebookcheck}" for f in scored.hard_conflicts)
        return Finding(pid, "conflict", f"entry {override.nbc_id} conflicts: {facts}", name)
    if best and scored and best.notebook.nbc_id != override.nbc_id:
        if best.score - scored.score >= STRONG:
            text = f"entry {override.nbc_id} scores {scored.score}, the algorithm matches"
            text += f" {best.notebook.nbc_id} {best.notebook.name} ({best.score})"
            return Finding(pid, "disagrees", text, name)
    return None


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
    doc.update(decided(decision))
    return doc


def override_doc(
    snapshot: str, product: dict, override: Override, notebook: Notebook | None,
    scored: Candidate | None,
) -> dict:  # fmt: skip
    """The document of what a person decided."""
    doc: dict = {
        "_schema": SCHEMA,
        "snapshot": snapshot,
        "idealo_id": product["id"],
        "name": product["name"],
        "brand": product["brand"],
        "status": "matched" if notebook else "unmatched",
        "method": "override",
        "note": override.note or None,
    }
    if notebook and scored:
        doc.update(identity(notebook))
        doc.update(about(scored))
    return doc


def build(  # pylint: disable=too-many-arguments,too-many-positional-arguments
    snapshot: str, products: list[dict], matcher: Matcher, by_id: dict[int, Notebook],
    overrides: dict[int, Override], findings: list[Finding] | None = None,
) -> tuple[list[dict], list[str]]:  # fmt: skip
    """`by_id`: the pool's entries by number. -> (documents, problems). The overrides that no longer
    fit are added to `findings` when it is given (see `audit_override`)."""
    docs, problems = [], []
    found = findings if findings is not None else []
    for product in products:
        decision = matcher.decide(product)
        override = overrides.get(product["id"])
        if override is None:
            docs.append(match_doc(snapshot, product, decision))
        elif override.nbc_id is None:
            docs.append(override_doc(snapshot, product, override, None, None))
            found.append(audit_override(product, override, decision, None))
        elif override.nbc_id in by_id:
            notebook = by_id[override.nbc_id]
            scored = matcher.score_one(product, notebook)
            docs.append(override_doc(snapshot, product, override, notebook, scored))
            found.append(audit_override(product, override, decision, scored))
        else:
            logger.warning("override %s: no library entry %s", product["id"], override.nbc_id)
            problems.append(f"override {product['id']}: no library entry {override.nbc_id}")
            text = f"entry {override.nbc_id} is not in the pool: the algorithm's answer is used"
            found.append(Finding(product["id"], "outside_pool", text, product["name"]))
            docs.append(match_doc(snapshot, product, decision))
    if findings is not None:
        findings[:] = [f for f in found if f]
    return [prune(d, set()) for d in docs], problems


def validate(docs: list[dict]) -> tuple[list[dict], list[str]]:
    """Every document through its model, which must not change it. -> (dumped, errors)."""
    return validate_documents(docs, DOCUMENTS["matches"][1], "match")


def review_rows(docs: list[dict], findings: list[Finding] | None = None) -> list[str]:
    """TSV lines of what a person should look at: the close calls, then the overrides that no
    longer fit (status `override_<kind>`, the text in the `best` column)."""
    rows = ["idealo_id\tname\tstatus\tbest\tscore\tnext\tscore"]
    for doc in docs:
        if doc["method"] == "override" or doc["status"] == "matched":
            continue
        close = doc.get("candidates", [])
        if doc["status"] == "unmatched" and (not close or close[0]["score"] < REVIEW_FROM):
            continue  # nothing even close: Notebookcheck most likely did not review it
        cells = [str(doc["idealo_id"]), doc["name"], doc["status"]]
        for candidate in close[:2]:
            cells += [f"{candidate['nbc_id']} {candidate['name']}", str(candidate["score"])]
        rows.append("\t".join(cells))
    for finding in findings or []:
        kind, text = f"override_{finding.kind}", cell(finding.text)
        rows.append(f"{finding.idealo_id}\t{cell(finding.name)}\t{kind}\t{text}")
    return rows


CSV_COLUMNS = [
    "idealo_id", "idealo_name", "idealo_brand", "idealo_url", "price_eur", "status", "method",
    "confidence", "score", "nbc_id", "nbc_name", "nbc_date", "nbc_url", "candidates", "reason",
    "note",
]  # fmt: skip


def table(docs: list[dict], products: list[dict]) -> str:
    """matches.csv: one row per product, the idealo side next to the entry it was matched to."""
    by_id = {p["id"]: p for p in products}
    return as_csv(CSV_COLUMNS, (_row(doc, by_id[doc["idealo_id"]]) for doc in docs))


def _row(doc: dict, product: dict) -> dict:
    close = " | ".join(
        f"{c['nbc_id']} {c['name']} ({c['score']})" for c in doc.get("candidates", [])
    )
    return {
        "idealo_id": doc["idealo_id"],
        "idealo_name": cell(doc["name"]),
        "idealo_brand": cell(doc["brand"]),
        "idealo_url": product.get("url", ""),
        "price_eur": product["price"]["amount"],
        "status": doc["status"],
        "method": doc["method"],
        "confidence": doc.get("confidence", ""),
        "score": doc.get("score", ""),
        "nbc_id": doc.get("nbc_id", ""),
        "nbc_name": cell(doc.get("nbc_name", "")),
        "nbc_date": doc.get("nbc_date", ""),
        "nbc_url": doc.get("url", ""),
        "candidates": cell(close),
        "reason": doc.get("reason", ""),
        "note": cell(doc.get("note", "")),
    }


def page_rows(docs: list[dict]) -> list[str]:
    """TSV lines of the pages to download, `# url, id, why, products, name`: the matched ones
    first (the ones the most products point at first), then the candidates of the ambiguous."""
    matched, close = pages(docs)
    names, urls, products = {}, {}, Counter()
    for doc in docs:
        if doc["status"] == "matched":
            products[doc["nbc_id"]] += 1
            names[doc["nbc_id"]], urls[doc["nbc_id"]] = doc["nbc_name"], doc["url"]
        for candidate in doc.get("candidates", []):
            names.setdefault(candidate["nbc_id"], candidate["name"])
            urls.setdefault(candidate["nbc_id"], candidate["url"])
    rows = ["# url\tnbc_id\twhy\tproducts\tname"]
    ordered = sorted(matched, key=lambda i: (-products[i], i)) + sorted(close)
    for nbc_id in ordered:
        why = "matched" if nbc_id in matched else "candidate"
        rows.append(f"{urls[nbc_id]}\t{nbc_id}\t{why}\t{products[nbc_id]}\t{cell(names[nbc_id])}")
    return rows


def write(
    docs: list[dict], review: list[str], directory: Path, csv_text: str = "", pages_rows=()
) -> None:
    """Write the files, all or none."""
    directory.mkdir(parents=True, exist_ok=True)
    write_all(
        {
            directory / "matches.jsonl": jsonl(docs),
            directory / "review.tsv": "\n".join(review) + "\n",
            directory / "matches.csv": csv_text,
            directory / "pages.tsv": "\n".join(pages_rows or ["# url"]) + "\n",
        }
    )


def pages(docs: list[dict]) -> tuple[set[int], set[int]]:
    """The Notebookcheck pages the matches point at: (those of matched products, and those of
    the best two candidates of ambiguous ones, when they scored at least REVIEW_FROM, that are
    not among the first)."""
    matched = {d["nbc_id"] for d in docs if d["status"] == "matched"}
    close = {
        c["nbc_id"]
        for d in docs
        if d["status"] == "ambiguous"
        for c in d.get("candidates", [])[:2]
        if c["score"] >= REVIEW_FROM
    }
    return matched, close - matched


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
        f"no notebook of the brand on Notebookcheck: {sum(absent.values())} products"
        + (f", {listed}" if listed else "")
    )
    matched, close = pages(docs)
    print(
        f"Notebookcheck pages: {len(matched)} for the {status['matched']} matched products, "
        f"{len(close)} more among the best two candidates of the {status['ambiguous']} ambiguous"
    )
    by_brand = Counter(d["brand"] for d in docs if d["status"] == "matched")
    total = Counter(d["brand"] for d in docs)
    print("matched by brand:", ", ".join(f"{b} {n}/{total[b]}" for b, n in by_brand.most_common(8)))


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
        "--library", type=Path, default=LIBRARY_FILE, help="Datasheets' library.jsonl"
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
    if not args.library.is_file():
        raise SystemExit(
            f"{args.library}: not there, run `python -m src.parsers.library` in Datasheets"
        )
    products = [
        json.loads(line)
        for line in (directory / "products.jsonl").read_text(encoding="utf-8").splitlines()
    ]
    logger.info("matching %d products of %s", len(products), directory.name)
    pool = load_pool(args.library)
    logger.info("%d Notebookcheck notebooks loaded from %s", len(pool), args.library)
    try:
        overrides = load_overrides(args.overrides)
    except OverridesError as error:
        raise SystemExit(str(error)) from error
    findings = [
        Finding(unknown, "not_in_snapshot", f"is for a product not in {directory.name}")
        for unknown in sorted(set(overrides) - {p["id"] for p in products})
    ]
    matcher = Matcher(pool, products)
    docs, problems = build(
        directory.name, products, matcher, {n.nbc_id: n for n in pool}, overrides, findings
    )
    for problem in problems:
        print("problem:", problem)
    for finding in findings:
        print(f"warning: override {finding.idealo_id} ({finding.kind}): {finding.text}")
        logger.warning("override %s (%s): %s", finding.idealo_id, finding.kind, finding.text)
    docs, errors = validate(docs)
    if report_validation(errors, "Pydantic model"):
        logger.error("%d documents failed validation: nothing written", len(errors))
        return 1
    write(docs, review_rows(docs, findings), directory, table(docs, products), page_rows(docs))
    print(f"written to {directory.relative_to(ROOT)}/")
    logger.info("wrote %d match documents to %s", len(docs), directory)
    report(docs)
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())

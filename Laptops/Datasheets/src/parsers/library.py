"""
Parse the saved Notebook Library index (data/library/sorting-by-manufacturer.html) into typed
JSON Lines, offline:

    data/parsed/library.jsonl      one document per entry (a notebook, but also a phone, a tablet:
                                   the library holds every device that was reviewed)

The page is a list: a heading per manufacturer, a series line (`» Series Aspire 1 114`) and under
it the entries, each

    82% Acemagic AX15 (Office)
    01/29/2024, 15.60",  UHD Graphics Xe 16EUs, Alder Lake-N N95, 1.7 kg
     » 1 review(s) - 1 rating(s)

Every field but the name, the link and the date can be missing, so a field is only set when the
page gives it ('unknown' is a missing value). What is not placed is kept in `other`, and what the
parse cannot read at all is a problem: the page's checks (its sha256 against the provenance file,
every entry link of the page being an entry of the result) report it.

Documents are validated with the Pydantic model in library_models.py (the JSON Schema in schema/
is generated from it); if one is invalid nothing is written. Never contacts any endpoint.

Exit status: 0 if all is well, 1 if validation failed (nothing is written) or problems were
reported (the file is written).

    uv run python -m src.parsers.library
"""

from __future__ import annotations

import html
import json
import logging
import re
import sys
from collections import Counter
from datetime import datetime

from pydantic import ValidationError

from ..scraper.checks import notebook_count
from ..scraper.config import DATA, INDEX_FILE, LIBRARY_DIR
from ..scraper.store import read_meta, write_atomic
from ..scraper.util import configure_logging, sha256
from .library_models import DOCUMENTS

logger = logging.getLogger(__name__)

PARSED_DIR = DATA / "parsed"
SCHEMA_VERSION = "notebookcheck.library/1"

# what the page is made of, in order: a manufacturer, a series line, or any other paragraph
BLOCK_RE = re.compile(
    r"<h2>(?P<manufacturer>.*?)</h2>"
    r'|<p><b>&raquo;&nbsp;(?:<a href="(?P<series_url>[^"]*)">)?(?P<series>.*?)(?:</a>)?</b></p>'
    r"|(?P<paragraph><p>(?:(?!</p>).)*</p>)",
    re.S,
)
# an entry; the rating, the category, the closing </span> and the reviews line can each be missing
ENTRY_RE = re.compile(
    r'<p>(?:<span[^>]*class="rating"><span class="average">(?P<rating>\d+)%</span></span>)? ?'
    r'<a href="(?P<url>[^"]+)">(?P<name>.*?)</a>(?: \((?P<category>.*?)\))? ?'
    r"<br><span[^>]*>(?P<details>.*?)(?:</span>)?<br>(?:&nbsp;&raquo; (?P<counts>.*?))?</p>",
    re.S,
)
PAGE_ID_RE = re.compile(r"\.(\d+)\.0\.html$")
DATE_RE = re.compile(r"^(\d\d)/(\d\d)/(\d{4})$")
INCHES_RE = re.compile(r'^(\d+(?:\.\d+)?)"$')
WEIGHT_RE = re.compile(r"^(\d+(?:\.\d+)?) kg$")
REVIEWS_RE = re.compile(r"^(\d+) review\(s\)(?: - (\d+) rating\(s\))?$")
TAG_RE = re.compile(r"<[^>]+>")
LINK_RE = re.compile(r'href="https://www\.notebookcheck\.net/[^"/]+\.\d+\.0\.html"')


def text_of(fragment: str) -> str:
    """The text of an HTML fragment: tags dropped, entities decoded, spaces collapsed."""
    return " ".join(html.unescape(TAG_RE.sub("", fragment)).replace("\xa0", " ").split())


def split_details(line: str) -> list[str]:
    """The comma-separated items of a details line, commas inside parentheses kept
    ('Mendocino (Zen 2, Ryzen 7020) R3 7320U' is one item)."""
    items, depth, current = [], 0, ""
    for char in line:
        depth += (char == "(") - (char == ")")
        if char == "," and depth <= 0:
            items.append(current.strip())
            current = ""
        else:
            current += char
    items.append(current.strip())
    return items


def number(text: str) -> int | float:
    """'1.7' -> 1.7, '15.60' -> 15.6, '3' -> 3 (a number kept as written)."""
    value = float(text)
    return int(value) if value == int(value) and "." not in text else value


def parse_details(line: str) -> dict:
    """`01/29/2024, 15.60",  UHD Graphics Xe 16EUs, Alder Lake-N N95, 1.7 kg` -> the fields it has:
    date, display_inches, gpu, cpu, weight_kg; what it cannot place is `other`."""
    items = [item for item in split_details(text_of(line)) if item]
    doc: dict = {}
    other = []
    if items and (found := DATE_RE.match(items[0])):
        month, day, year = found.groups()
        try:
            doc["date"] = datetime(int(year), int(month), int(day)).date().isoformat()
        except ValueError:  # an impossible date is not placed, and the rest still is
            other.append(items[0])
        items = items[1:]
    if items and (found := INCHES_RE.match(items[0])):
        doc["display_inches"] = number(found.group(1))
        items = items[1:]
    if items and (found := WEIGHT_RE.match(items[-1])):
        doc["weight_kg"] = number(found.group(1))
        items = items[:-1]
    placed = [item.lower() != "unknown" for item in items]
    if len(items) == 2 and placed != [
        False,
        False,
    ]:  # the order of the page: the graphics, then the processor
        if all(placed):
            doc["gpu"], doc["cpu"] = items
        else:  # one of the two is "unknown": its place says which the other is
            doc["cpu" if not placed[0] else "gpu"] = items[placed.index(True)]
        items = []
    else:
        items = [item for item in items if item.lower() != "unknown"]
    if items:
        other += items  # one item alone cannot be told to be the graphics or the processor
    if other:
        doc["other"] = other
    return doc


def parse_counts(counts: str | None) -> dict:
    """'3 review(s) - 2 rating(s)' -> reviews and ratings; nothing for what is not there."""
    found = REVIEWS_RE.match(text_of(counts)) if counts else None
    if not found:
        return {}
    doc = {"reviews": int(found.group(1))}
    if found.group(2):
        doc["ratings"] = int(found.group(2))
    return doc


def page_id(url: str) -> int | None:
    """The number of a notebookcheck page address ('Acemagic-AX15.815767.0.html' -> 815767)."""
    found = PAGE_ID_RE.search(url)
    return int(found.group(1)) if found else None


def parse_entry(match: re.Match, manufacturer: str, series: dict | None, snapshot: str) -> dict:
    """One entry paragraph -> its document (before validation)."""
    url = html.unescape(match.group("url"))
    doc: dict = {
        "_schema": SCHEMA_VERSION,
        "snapshot": snapshot,
        "id": page_id(url),
        "url": url,
        "name": text_of(match.group("name")),
        "manufacturer": manufacturer,
    }
    if series:
        doc["series"] = series
    if match.group("category"):
        doc["category"] = text_of(match.group("category"))
    if match.group("rating"):
        doc["rating_percent"] = int(match.group("rating"))
    doc.update(parse_details(match.group("details")))
    doc.update(parse_counts(match.group("counts")))
    return doc


def parse_page(page: str, snapshot: str) -> tuple[list[dict], list[str]]:
    """The entries of the index page, and the problems found: paragraphs that look like an
    entry (they link to a page of the site) and could not be read as one."""
    start = page.find("notebooks found")
    body = page[start : page.find('<div id="footer"', start)] if start != -1 else ""
    entries: list[dict] = []
    problems: list[str] = []
    manufacturer, series = "", None
    for block in BLOCK_RE.finditer(body):
        if block.group("manufacturer") is not None:
            manufacturer, series = text_of(block.group("manufacturer")), None
        elif block.group("series") is not None:
            series = {"name": text_of(block.group("series"))}
            url = html.unescape(block.group("series_url") or "")
            if url and page_id(url):
                series.update(id=page_id(url), url=url)
        elif entry := ENTRY_RE.fullmatch(block.group("paragraph")):
            entries.append(parse_entry(entry, manufacturer, series, snapshot))
        elif LINK_RE.search(block.group("paragraph")):
            problems.append(
                f"a paragraph that is not an entry: {text_of(block.group('paragraph'))[:90]}"
            )
    return entries, problems


def check_entries(entries: list[dict], announced: int | None) -> list[str]:
    """Problems of the result as a whole: duplicate ids, entries without a date or a page id."""
    problems = []
    for entry in entries:
        if entry["id"] is None or "date" not in entry:
            problems.append(
                f"entry {entry['name']!r} has no {'id' if entry['id'] is None else 'date'}"
            )
    counts = Counter(entry["id"] for entry in entries)
    for page, times in sorted(counts.items(), key=lambda item: item[0] or 0):
        if times > 1:
            problems.append(f"page {page} is listed {times} times")
    logger.info("%d entries, the page announces %s notebooks", len(entries), announced)
    return problems


def validate(entries: list[dict]) -> tuple[list[dict], list[str]]:
    """Every document through the model, which must not change it.
    -> (the documents as the model dumps them; error messages)."""
    model = DOCUMENTS["library"][1]
    valid, errors = [], []
    for doc in entries:
        try:
            dumped = model.model_validate(doc).model_dump(by_alias=True, exclude_none=True)
        except ValidationError as error:
            errors.append(f"entry {doc.get('id')} {doc.get('name')!r}: {error}")
            continue
        if json.dumps(dumped, sort_keys=True) != json.dumps(doc, sort_keys=True):
            errors.append(f"entry {doc.get('id')}: changed by the model (types coerced?)")
        valid.append(dumped)
    return valid, errors


def report(entries: list[dict]) -> None:
    """Counts worth checking after a parse."""
    print(f"entries {len(entries)}, manufacturers {len({e['manufacturer'] for e in entries})}")
    categories = Counter(e.get("category", "(none)") for e in entries)
    print("  categories:", ", ".join(f"{c} {n}" for c, n in categories.most_common()))
    years = Counter(e["date"][:4] for e in entries)
    print("  by year:", ", ".join(f"{y} {n}" for y, n in sorted(years.items())[-6:]))
    for key in (
        "series",
        "category",
        "rating_percent",
        "display_inches",
        "gpu",
        "cpu",
        "weight_kg",
    ):
        found = sum(key in e for e in entries)
        print(f"  {key:15} {found:6} {100 * found / len(entries):5.1f}%")
    others = Counter(item for e in entries for item in e.get("other", []))
    for item, count in others.most_common(8):
        print(f"  not placed {item!r}: {count}")


def main() -> int:
    """Parse, validate, write, report."""
    configure_logging()
    page_file, meta_file = LIBRARY_DIR / f"{INDEX_FILE}.html", LIBRARY_DIR / f"{INDEX_FILE}.json"
    meta = read_meta(meta_file)
    if meta is None or not page_file.is_file():
        sys.exit(f"{page_file}: not saved: run `uv run python -m src.scraper discover`")
    raw = page_file.read_bytes()
    problems = []
    if sha256(raw) != meta.get("sha256"):
        problems.append(f"{page_file.name} does not match its sha256 in {meta_file.name}")
    snapshot = str(meta.get("downloaded_at", ""))[:10]
    page = raw.decode("utf-8")
    entries, found = parse_page(page, snapshot)
    problems += found + check_entries(entries, notebook_count(page))
    logger.info("parsed %d entries, %d problems", len(entries), len(problems))
    for problem in problems:
        print("problem:", problem)
    entries, errors = validate(entries)
    print(f"validation errors (Pydantic model): {len(errors)}")
    for error in errors[:20]:
        print("  ", error)
    if errors:
        print("nothing written")
        return 1
    target = PARSED_DIR / "library.jsonl"
    write_atomic(
        target, "".join(json.dumps(d, ensure_ascii=False) + "\n" for d in entries).encode()
    )
    print(f"written to {target.relative_to(DATA.parent)}")
    report(entries)
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())

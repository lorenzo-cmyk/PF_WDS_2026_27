"""A snapshot on disk: the raw pages byte-for-byte plus a manifest of what was saved."""

import hashlib
import json
import logging
from datetime import datetime, timezone
from pathlib import Path

from ..common.files import write_all
from .errors import ScraperError
from .catalog import Selection, count_items, page_filename, page_url, pages_for
from .plan import Plan, Slice

logger = logging.getLogger(__name__)


def _read_json(path: Path) -> dict:
    """The JSON object in `path`; ScraperError when the file is not one (a half-written or
    hand-edited manifest or plan)."""
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except ValueError as error:  # JSONDecodeError and UnicodeDecodeError
        raise ScraperError(f"{path}: not valid JSON ({error})") from error
    if not isinstance(raw, dict):
        raise ScraperError(f"{path}: expected a JSON object")
    return raw


class Snapshot:
    """One folder: page-0001.html, page-0002.html, ... and manifest.json."""

    def __init__(self, directory: Path):
        self.directory = directory
        self.manifest_path = directory / "manifest.json"
        self.last_page: int | None = None
        self.selection = Selection()  # the filters every page of this folder was fetched with
        self.total: int | None = None  # products the site announced for it
        self.ended = False  # the site itself confirmed that the listing stops at last_page
        self.pages: dict[int, dict] = {}
        if self.manifest_path.exists():
            raw = _read_json(self.manifest_path)
            self.last_page = raw.get("last_page")
            self.selection = Selection(tuple(raw.get("ids", ())), raw.get("options", ""))
            self.total = raw.get("total")
            self.ended = raw.get("ended", False)
            self.pages = {int(number): entry for number, entry in raw.get("pages", {}).items()}

    def has(self, number: int) -> bool:
        """True when the page is in the manifest and its file is still there."""
        return number in self.pages and (self.directory / page_filename(number)).is_file()

    def save(
        self, number: int, body: bytes, last_page: int | None, total: int | None = None
    ) -> dict:
        """Store one page, then record it; the page file always lands before its manifest entry."""
        self.directory.mkdir(parents=True, exist_ok=True)
        filename = page_filename(number)
        write_all({self.directory / filename: body})
        entry = {
            "url": page_url(number, self.selection),
            "file": filename,
            "bytes": len(body),
            "sha256": hashlib.sha256(body).hexdigest(),
            "items": count_items(body),
            "fetched_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        }
        self.pages[number] = entry
        logger.debug("saved %s (%d bytes, %d tiles)", entry["file"], len(body), entry["items"])
        if last_page is not None and last_page > (self.last_page or 0):
            self.last_page = last_page
            self.ended = False
        if total is not None:
            self.total = total
        self._write_manifest()
        return entry

    def set_last_page(self, number: int) -> None:
        """Record where the site says the listing ends (the pagination bar may promise more)."""
        logger.debug("%s: the listing ends at page %d", self.directory.name, number)
        self.last_page = number
        self.ended = True
        self._write_manifest()

    def forget_end(self) -> None:
        """Drop what is known about the listing's length, before downloading it all again."""
        self.last_page = None
        self.ended = False

    def expected_pages(self) -> int:
        """How many pages the slice should have: the confirmed end, else the larger of what the
        pagination bar showed and what the announced product count takes (0 while unknown)."""
        if self.ended:
            return self.last_page or 0
        return max(self.last_page or 0, pages_for(self.total))

    def reset(self) -> None:
        """Forget every saved page and delete the files: they came from another filter."""
        logger.debug("%s: deleting %d saved pages", self.directory.name, len(self.pages))
        for entry in self.pages.values():
            (self.directory / entry["file"]).unlink(missing_ok=True)
        self.pages.clear()
        self.forget_end()
        self.total = None

    def missing(self) -> list[int]:
        """Pages up to the expected last page that are not saved (empty while it is unknown)."""
        return [n for n in range(1, self.expected_pages() + 1) if not self.has(n)]

    def _write_manifest(self) -> None:
        raw = {
            "ids": list(self.selection.ids),
            "options": self.selection.options,
            "total": self.total,
            "last_page": self.last_page,
            "ended": self.ended,
            "pages": {str(number): self.pages[number] for number in sorted(self.pages)},
        }
        write_all({self.manifest_path: json.dumps(raw, indent=2) + "\n"})


def write_plan(directory: Path, plan: Plan) -> None:
    """Record which slices make up the snapshot (written once, before the first page)."""
    directory.mkdir(parents=True, exist_ok=True)
    raw = {
        "options": plan.options,
        "total": plan.total,
        "slices": [
            {"key": s.key, "label": s.label, "ids": list(s.ids), "count": s.count}
            for s in plan.slices
        ],
    }
    logger.debug("writing the plan of %s: %d slices", directory.name, len(plan.slices))
    write_all({directory / "plan.json": json.dumps(raw, indent=2) + "\n"})


def read_plan(directory: Path) -> Plan | None:
    """The plan of a snapshot folder, or None when it has none yet."""
    path = directory / "plan.json"
    if not path.exists():
        return None
    raw = _read_json(path)
    try:
        slices = [Slice(s["key"], s["label"], tuple(s["ids"]), s["count"]) for s in raw["slices"]]
        return Plan(raw["options"], slices, raw.get("total"))
    except (KeyError, TypeError) as error:
        raise ScraperError(f"{path}: not a plan ({error!r})") from error

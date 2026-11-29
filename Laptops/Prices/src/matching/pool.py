"""
The Notebookcheck side: the entries of Datasheets' parsed library (library.jsonl) that are
notebooks, reduced to what the matching compares.

The two subprojects meet at that JSON Lines file, not at imports.
"""

from __future__ import annotations

import json
import logging
from dataclasses import dataclass
from pathlib import Path

logger = logging.getLogger(__name__)

# the library holds every device it reviewed; these are not notebooks. What is left includes the
# categories idealo's notebook list has (a gaming handheld, a mini PC) and entries with no category.
NOT_NOTEBOOKS = frozenset({"Smartphone", "Tablet", "Smartwatch"})
# idealo lists the notebooks introduced from 2023. The date of a library entry is when it was
# listed, never before the model came out, so older entries cannot be the product's.
FIRST_YEAR = 2022


@dataclass(frozen=True)
class Notebook:  # pylint: disable=too-many-instance-attributes
    """One Notebookcheck entry, with the facts that can be compared with an idealo product."""

    nbc_id: int
    url: str
    name: str
    manufacturer: str
    date: str
    category: str | None = None
    inches: float | None = None
    cpu: str | None = None
    gpu: str | None = None
    weight_kg: float | None = None
    reviews: int | None = None

    @property
    def year(self) -> int:
        """The year of its date."""
        return int(self.date[:4])


def notebook_of(doc: dict) -> Notebook:
    """A library document as the matching sees it."""
    return Notebook(
        nbc_id=doc["id"],
        url=doc["url"],
        name=doc["name"],
        manufacturer=doc["manufacturer"],
        date=doc["date"],
        category=doc.get("category"),
        inches=doc.get("display_inches"),
        cpu=doc.get("cpu"),
        gpu=doc.get("gpu"),
        weight_kg=doc.get("weight_kg"),
        reviews=doc.get("reviews"),
    )


def load_pool(path: Path, first_year: int = FIRST_YEAR) -> list[Notebook]:
    """The notebooks of a library.jsonl listed from `first_year` on."""
    pool = []
    for line in path.read_text(encoding="utf-8").splitlines():
        doc = json.loads(line)
        if doc.get("category") in NOT_NOTEBOOKS or int(doc["date"][:4]) < first_year:
            continue
        pool.append(notebook_of(doc))
    logger.debug("%d notebooks of %s from %d on", len(pool), path.name, first_year)
    return pool

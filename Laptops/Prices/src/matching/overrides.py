"""
The matches decided by a person, kept in git: overrides.tsv.

    idealo_id <TAB> notebookcheck_id or "none" <TAB> note

An override always wins over the algorithm. "none" says the product has no Notebookcheck page (so
it leaves the review list); a notebookcheck_id (the number in the page's address,
`Name.<id>.0.html`) fixes a wrong or an ambiguous match. Lines starting with '#' and empty lines
are ignored.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from pathlib import Path

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class Override:
    """One decision: the Notebookcheck page (None: there is none) and why."""

    nbc_id: int | None
    note: str


class OverridesError(ValueError):
    """The file is not in the format above."""


def load_overrides(path: Path) -> dict[int, Override]:
    """idealo id -> Override; an absent file is no overrides."""
    if not path.is_file():
        logger.debug("no overrides file at %s", path)
        return {}
    found: dict[int, Override] = {}
    for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        parts = line.split("\t")
        if len(parts) < 2 or not parts[0].strip().isdigit():
            raise OverridesError(
                f"{path.name}:{number}: expected 'idealo_id<TAB>notebookcheck_id|none'"
            )
        target = parts[1].strip()
        if target != "none" and not target.isdigit():
            raise OverridesError(
                f"{path.name}:{number}: '{target}' is not a notebookcheck id or none"
            )
        idealo_id = int(parts[0])
        if idealo_id in found:
            raise OverridesError(f"{path.name}:{number}: {idealo_id} is there twice")
        note = parts[2].strip() if len(parts) > 2 else ""
        found[idealo_id] = Override(None if target == "none" else int(target), note)
    logger.debug("%d overrides read from %s", len(found), path)
    return found

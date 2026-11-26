"""Writing files all or nothing, and finding the newest snapshot folder."""

from __future__ import annotations

import json
import logging
from pathlib import Path

logger = logging.getLogger(__name__)


def jsonl(docs: list[dict]) -> str:
    """The documents as JSON Lines text, one per line, in the order given."""
    return "".join(json.dumps(doc, ensure_ascii=False) + "\n" for doc in docs)


def write_all(files: dict[Path, str | bytes]) -> None:
    """Write every file, or none: each is written complete beside its target (`<name>.part`)
    before the first target is replaced, and when a replacement fails the ones already replaced
    go back to what they were. Parent folders must exist."""
    originals = {path: path.read_bytes() for path in files if path.exists()}
    staged = {path: path.with_name(path.name + ".part") for path in files}
    replaced: list[Path] = []
    try:
        for path, tmp in staged.items():
            data = files[path]
            if isinstance(data, str):
                tmp.write_text(data, encoding="utf-8")
            else:
                tmp.write_bytes(data)
        for path, tmp in staged.items():
            tmp.replace(path)
            replaced.append(path)
    except BaseException:
        logger.error(
            "writing %d files failed: restoring %d already replaced", len(files), len(replaced)
        )
        for path in replaced:
            if path in originals:
                path.write_bytes(originals[path])
            else:
                path.unlink(missing_ok=True)
        raise
    finally:
        for tmp in staged.values():  # what is left of a failed write
            tmp.unlink(missing_ok=True)


def newest_folder(root: Path, marker: str) -> Path | None:
    """The last folder of `root` (by name: dated folders sort in time order) that holds the file
    `marker`; None when there is none."""
    found = sorted(p for p in root.glob("*") if (p / marker).is_file()) if root.is_dir() else []
    return found[-1] if found else None

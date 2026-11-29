"""A synthetic Notebook Library index page: the markup mirrors the real one, broken shapes
included (an unclosed </span>, a missing reviews line, a missing rating or category)."""

# pylint: disable=missing-function-docstring,too-many-arguments

import hashlib
import json
from pathlib import Path

BASE = "https://www.notebookcheck.net/"


def entry(
    name: str = "Acemagic AX15",
    pid: int = 815767,
    *,
    category: str | None = "Office",
    rating: int | None = 82,
    details: str = '01/29/2024, 15.60",&nbsp; UHD Graphics Xe 16EUs, Alder Lake-N N95, 1.7&nbsp;kg',
    counts: str | None = "1 review(s) - 1 rating(s)",
    close_span: bool = True,
    slug: str | None = None,
) -> str:
    """One entry paragraph."""
    stars = (
        f'<span style="color:#83af4b" class="rating"><span class="average">{rating}%</span></span>'
        if rating is not None
        else ""
    )
    link = f'<a href="{BASE}{slug or name.replace(" ", "-")}.{pid}.0.html">{name}</a>'
    cat = f" ({category})" if category else ""
    span = f'<span style="color:var(--text-color-muted)">{details}' + (
        "</span>" if close_span else ""
    )
    tail = f"&nbsp;&raquo; {counts}" if counts else ""
    return f"<p>{stars} {link}{cat} <br>{span}<br>{tail}</p>"


def series(name: str, pid: int | None = None) -> str:
    """A series line; without an id it links to nothing."""
    href = f"{BASE}{name.replace(' ', '-')}.{pid}.0.html" if pid else ""
    return f'<p><b>&raquo;&nbsp;<a href="{href}">{name}</a></b></p>'


def manufacturer(name: str) -> str:
    return f"<h2>{name}</h2>"


AD = '<div id="div-gpt-ad-1"><script>googletag.display("div-gpt-ad-1");</script></div>'


def library_page(*blocks: str, announced: int = 17753) -> str:
    """A page: header, the count, the blocks, the footer."""
    return (
        "<html><head><title>Sorting by manufacturer - Notebookcheck Reviews Collection</title>"
        '</head><body><h1>Notebook Library</h1><div class="tx">'
        f"<p align='right'>{announced} notebooks found</p>{''.join(blocks)}</div>"
        '<div id="footer">footer</div></body></html>'
    )


def save_page(library_dir: Path, page: str, *, sha: str | None = None) -> bytes:
    """Write the page and its provenance as `discover` does; returns the bytes."""
    library_dir.mkdir(parents=True, exist_ok=True)
    raw = page.encode()
    (library_dir / "sorting-by-manufacturer.html").write_bytes(raw)
    meta = {
        "source": "live",
        "downloaded_at": "2026-11-29T10:37:39Z",
        "sha256": sha or hashlib.sha256(raw).hexdigest(),
    }
    (library_dir / "sorting-by-manufacturer.json").write_text(json.dumps(meta), encoding="utf-8")
    return raw

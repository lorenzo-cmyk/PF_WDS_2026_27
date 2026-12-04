"""The catalogue's page addresses and the checks that need no HTML parser."""

import re
from dataclasses import dataclass

from . import config

# One product tile in the listing; the closing quote keeps `result-item-image` out.
_ITEM_MARKER = b'data-testid="result-item"'
# The "Mostra prodotti usati" switch carries its state in its label, in the server's HTML too.
USED_OFF_MARKER = b"Mostra prodotti usati: No"


@dataclass(frozen=True)
class Selection:
    """Which slice of the catalogue: filter value ids (brand, years) and the options suffix."""

    ids: tuple[int, ...] = ()
    options: str = ""  # e.g. "oE2oJ0": "Mostra prodotti usati" off

    def __post_init__(self):
        object.__setattr__(self, "ids", tuple(sorted(self.ids)))  # idealo's canonical order


def page_url(number: int, selection: Selection = Selection()) -> str:
    """The address of catalogue page `number` (1-based) of `selection`.

    idealo's canonical form is /cat/<category>F<ids>I16-<offset><options>/<slug>.html, the ids
    ascending and joined by "-"; any other order is redirected to it.
    """
    if number < 1:
        raise ValueError(f"page numbers start at 1, got {number}")
    path = str(config.CATEGORY_ID)
    if selection.ids:
        path += "F" + "-".join(map(str, selection.ids))
    if number > 1:
        path += f"I16-{config.PAGE_STEP * (number - 1)}"
    return f"{config.SITE}/cat/{path}{selection.options}/{config.CATEGORY_SLUG}.html"


def selection_of(url: str) -> Selection:
    """The filters a catalogue address carries (none for the plain category address)."""
    match = re.search(rf"/cat/{config.CATEGORY_ID}(?:F([\d-]+))?(?:I16-\d+)?(o\w*)?/", url)
    if not match:
        return Selection()
    ids = tuple(int(part) for part in (match.group(1) or "").split("-") if part)
    return Selection(ids, match.group(2) or "")


def pages_for(total: int | None) -> int:
    """How many pages a listing of `total` products takes (at most the 14 that are served)."""
    if not total:
        return 0
    return min(-(-total // config.TILES_PER_PAGE), config.MAX_PAGES)


def fits(total: int | None) -> bool:
    """True when a slice of `total` products can be read whole through the 14 pages."""
    return total is None or total <= config.SLICE_CAPACITY


def page_filename(number: int) -> str:
    """The file a page is saved as: sorts in page order."""
    return f"page-{number:04d}.html"


def used_products_hidden(html: bytes) -> bool:
    """True when the raw HTML says the "Mostra prodotti usati" switch is off."""
    return USED_OFF_MARKER in html


def count_items(html: bytes) -> int:
    """How many product tiles the raw HTML holds (a plain count, not parsing)."""
    return html.count(_ITEM_MARKER)

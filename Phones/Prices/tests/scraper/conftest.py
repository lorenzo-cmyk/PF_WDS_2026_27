"""Shared fixtures: a fake site serving synthetic listings."""

# pylint: disable=missing-function-docstring,too-many-arguments,too-many-instance-attributes

import re

from src.scraper import config
from src.scraper.fetch import Page
from src.scraper.plan import Brand, Discovery

TILE = b'<li data-testid="result-item"></li>'
USED_OFF = b'<input aria-label="Mostra prodotti usati: No">'
OPTIONS = "oE2oJ0"
YEARS = {2023: 101, 2024: 102, 2025: 103, 2026: 104}
BRANDS = [Brand("Apple", 30, 9001), Brand("Big One", 600, 9002), Brand("Tiny", 5, 9003)]


def make_page(
    number: int,
    last: int,
    *,
    status: int = 200,
    tiles: int = 3,
    current: int | None = ...,
    total: int | None = None,
) -> Page:
    """A synthetic listing page; `current` defaults to `number` (None = nothing recognised)."""
    body = b"<html>" + USED_OFF + TILE * tiles + f"<p>page {number}</p>".encode() + b"</html>"
    return Page(status, body, number if current is ... else current, last, total)


class FakeFetcher:
    """Serves each address as a listing of `reachable` pages; deeper pages answer page 1.

    `script` maps a page number to Pages handed out in turn before the normal answer, whatever
    the slice. `last` is what the pagination bar announces.
    """

    def __init__(
        self,
        last: int = 3,
        script: dict[int, list[Page]] | None = None,
        reachable: int | None = None,
        total: int | None = None,
    ):
        self.last = last
        self.script = script or {}
        self.reachable = reachable or last
        self.total = last * config.TILES_PER_PAGE if total is None else total
        self.requested: list[str] = []
        self.prepared = 0
        self.discovered = 0
        self.catalog_total = sum(brand.count for brand in BRANDS)

    def prepare(self) -> str:
        self.prepared += 1
        return OPTIONS

    def discover(self, options: str) -> Discovery:
        assert options == OPTIONS
        self.discovered += 1
        return Discovery(dict(YEARS), list(BRANDS), self.catalog_total)

    def get(self, url: str) -> Page:
        self.requested.append(url)
        assert url.endswith(f"{OPTIONS}/cellulari-e-smartphone.html"), url
        match = re.search(r"I16-(\d+)", url)
        number = int(match.group(1)) // config.PAGE_STEP + 1 if match else 1
        if number > self.reachable:
            return make_page(1, self.last, total=self.total)
        queued = self.script.get(number)
        if queued:
            return queued.pop(0)
        return make_page(number, self.last, total=self.total)

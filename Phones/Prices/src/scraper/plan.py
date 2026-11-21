"""Which slices of the catalogue to fetch.

One listing shows 14 pages at most (504 products) however many it holds, so the catalogue is
read in slices: every brand with the years 2023-2026 selected, and a brand that is still too big
for 14 pages is split further, one slice per year.
"""

import re
from dataclasses import dataclass

from . import config
from .catalog import Selection, fits
from .errors import SiteChanged


@dataclass(frozen=True)
class Brand:
    """A "Produttore" option: its name, how many products it holds, its filter id."""

    name: str
    count: int
    id: int


@dataclass(frozen=True)
class Discovery:
    """The filter ids read from the site: one per year, one per brand (in the list's order)."""

    years: dict[int, int]
    brands: list[Brand]
    total: int | None = None  # products the site announces for all brands together, years applied


@dataclass(frozen=True)
class Slice:
    """One part of the catalogue, fetched into its own folder named `key`."""

    key: str
    label: str
    ids: tuple[int, ...]
    count: int | None  # products the site announced for it (None: not known before fetching)

    def selection(self, options: str) -> Selection:
        """The filters to put in its addresses."""
        return Selection(self.ids, options)


@dataclass(frozen=True)
class Plan:
    """The slices of a snapshot and what they should add up to."""

    options: str
    slices: list[Slice]
    total: int | None = None


def slug(name: str) -> str:
    """A folder-safe lowercase form of a brand name."""
    return re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-") or "brand"


def build_plan(discovery: Discovery) -> list[Slice]:
    """The slices that together cover the brands of `discovery`, years 2023-2026 only."""
    all_years = tuple(discovery.years.values())
    slices = []
    for brand in discovery.brands:
        key = f"{slug(brand.name)}-{brand.id}"  # the id tells "AGM"/"AGM", "Hammer"/"HAMMER" apart
        if fits(brand.count):
            slices.append(Slice(key, brand.name, (brand.id, *all_years), brand.count))
            continue
        for year, year_id in discovery.years.items():
            slices.append(Slice(f"{key}-{year}", f"{brand.name} {year}", (brand.id, year_id), None))
    return slices


def check_years(years: dict[int, int]) -> None:
    """The years found must be the ones asked for (the page may have changed)."""
    if tuple(years) != config.YEARS:
        raise SiteChanged(f"expected the years {config.YEARS}, found {tuple(years)}")

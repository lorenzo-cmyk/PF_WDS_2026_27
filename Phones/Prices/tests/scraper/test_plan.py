"""Which slices the catalogue is read in."""

# pylint: disable=missing-function-docstring

import pytest

from src.scraper.errors import SiteChanged
from src.scraper.plan import Brand, Discovery, build_plan, check_years, slug

YEARS = {2023: 1, 2024: 2, 2025: 3, 2026: 4}


def plan(*brands):
    return build_plan(Discovery(dict(YEARS), list(brands)))


def test_a_brand_that_fits_is_one_slice_with_all_the_years():
    slices = plan(Brand("Apple", 193, 90))
    assert len(slices) == 1
    only = slices[0]
    assert only.key == "apple-90" and only.label == "Apple"
    assert only.ids == (90, 1, 2, 3, 4) and only.count == 193


def test_a_brand_over_the_capacity_is_split_by_year():
    slices = plan(Brand("Xiaomi", 569, 70))
    assert [s.key for s in slices] == [f"xiaomi-70-{y}" for y in (2023, 2024, 2025, 2026)]
    assert [s.ids for s in slices] == [(70, 1), (70, 2), (70, 3), (70, 4)]
    assert all(s.count is None for s in slices) and slices[0].label == "Xiaomi 2023"


def test_the_capacity_itself_still_fits():
    assert len(plan(Brand("A", 504, 1))) == 1
    assert len(plan(Brand("A", 505, 1))) == 4


def test_equal_names_get_different_keys_through_the_id():
    keys = [s.key for s in plan(Brand("AGM", 27, 5), Brand("AGM", 2, 6))]
    assert keys == ["agm-5", "agm-6"]


@pytest.mark.parametrize(
    "name, expected",
    [
        ("Samsung", "samsung"),
        ("Krüger & Matz", "kr-ger-matz"),
        ("Punkt.", "punkt"),
        ("***", "brand"),
    ],
)
def test_slug(name, expected):
    assert slug(name) == expected


def test_a_slice_knows_its_selection():
    selection = plan(Brand("Apple", 1, 90))[0].selection("oE2oJ0")
    assert selection.ids == (1, 2, 3, 4, 90) and selection.options == "oE2oJ0"


def test_check_years():
    check_years(dict(YEARS))
    with pytest.raises(SiteChanged, match="expected the years"):
        check_years({2023: 1, 2024: 2})

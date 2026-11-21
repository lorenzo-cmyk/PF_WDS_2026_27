"""Page addresses, selections, filenames and the tile count."""

# pylint: disable=missing-function-docstring

import pytest

from src.scraper.catalog import (
    Selection,
    count_items,
    fits,
    pages_for,
    page_filename,
    page_url,
    selection_of,
    used_products_hidden,
)

BASE = "https://www.idealo.it/cat/19116"
SLUG = "cellulari-e-smartphone.html"


def test_first_page_is_the_plain_category_address():
    assert page_url(1) == f"{BASE}/{SLUG}"


@pytest.mark.parametrize("number, offset", [(2, 15), (3, 30), (14, 195)])
def test_later_pages_step_by_fifteen(number, offset):
    assert page_url(number) == f"{BASE}I16-{offset}/{SLUG}"


@pytest.mark.parametrize("number", [0, -1])
def test_page_numbers_start_at_one(number):
    with pytest.raises(ValueError):
        page_url(number)


def test_the_address_is_idealos_canonical_form():
    selection = Selection((107234535, 3063404, 104247101), "oE2oJ0")
    assert page_url(1, selection) == f"{BASE}F3063404-104247101-107234535oE2oJ0/{SLUG}"
    assert page_url(3, selection) == f"{BASE}F3063404-104247101-107234535I16-30oE2oJ0/{SLUG}"


def test_options_alone_come_right_after_the_category():
    assert page_url(2, Selection((), "oE2oJ0")) == f"{BASE}I16-15oE2oJ0/{SLUG}"


@pytest.mark.parametrize(
    "path, selection",
    [
        ("19116", Selection()),
        ("19116oE2oJ0", Selection((), "oE2oJ0")),
        ("19116F1860030oE2oJ0", Selection((1860030,), "oE2oJ0")),
        ("19116F3063404-104247101I16-15oE2oJ0", Selection((3063404, 104247101), "oE2oJ0")),
        ("19116I16-15", Selection()),
    ],
)
def test_selection_of_reads_the_filters_back_from_an_address(path, selection):
    assert selection_of(f"https://www.idealo.it/cat/{path}/{SLUG}") == selection


def test_selection_of_an_unrelated_address_is_empty():
    assert selection_of("https://www.idealo.it/altro/pagina.html") == Selection()


def test_a_selection_has_its_ids_in_ascending_order_whatever_the_input():
    assert Selection((3, 1, 2)) == Selection((1, 2, 3))


@pytest.mark.parametrize("total, ok", [(None, True), (504, True), (505, False), (1, True)])
def test_fits_is_the_fourteen_page_capacity(total, ok):
    assert fits(total) is ok


def test_filenames_sort_in_page_order():
    names = [page_filename(n) for n in (1, 2, 10, 112)]
    assert names == ["page-0001.html", "page-0002.html", "page-0010.html", "page-0112.html"]
    assert names == sorted(names)


def test_count_items_ignores_the_image_and_other_markers():
    html = (
        b'<li data-testid="result-item"><img data-testid="result-item-image"></li>'
        b'<li data-testid="result-item"></li><div data-testid="result-list"></div>'
    )
    assert count_items(html) == 2
    assert count_items(b"<html></html>") == 0


def test_used_products_hidden_reads_the_switch_label():
    assert used_products_hidden(b'<input aria-label="Mostra prodotti usati: No">')
    assert not used_products_hidden('<input aria-label="Mostra prodotti usati: Sì">'.encode())


@pytest.mark.parametrize(
    "total, pages", [(None, 0), (0, 0), (1, 1), (36, 1), (37, 2), (569, 14), (3440, 14)]
)
def test_pages_for_is_the_listing_size_in_pages_up_to_the_cap(total, pages):
    assert pages_for(total) == pages

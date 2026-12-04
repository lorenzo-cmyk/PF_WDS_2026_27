"""One tile of a listing page, and the page's list of tiles (tiles.py)."""

# pylint: disable=missing-function-docstring  # the test names say what they check

import pytest

from src.parsers.tiles import is_sponsored, page_product_ids, parse_tile, split_tiles
from tests.parsers.fixtures import listing, sponsored_tile, tile


def test_a_full_tile():
    doc = parse_tile(
        tile(
            rating=("4.5", "347", "9", "90"),
            energy="A",
            bestseller=True,
            black_friday=True,
            discount=15,
        )
    )
    assert doc["id"] == 207643424
    assert doc["name"] == "Lenovo V15 G5"
    assert doc["url"] == "https://www.idealo.it/confronta-prezzi/207643424/lenovo-v15-g5.html"
    assert doc["price"] == {"amount": 835.9, "currency": "EUR", "from_price": True}
    assert doc["offers"] == 341
    assert doc["rating"] == {"stars": 4.5, "count": 347, "score_10": 9}
    assert doc["energy_class"] == "A"
    assert doc["badges"] == [
        {"type": "bestseller"},
        {"type": "black_friday"},
        {"type": "discount", "discount_percent": 15},
    ]
    assert doc["image"]["url"].endswith("mittelgross/lenovo-v15-g5.jpg")
    assert doc["image"]["url_2x"].endswith("gross/lenovo-v15-g5.jpg")
    assert doc["specs"]["weight_kg"] == 2.1
    assert "warnings" not in doc


def test_description_is_the_two_spans_joined():
    assert parse_tile(tile())["description"].startswith(
        "Notebook AI, 16 Pollici, WUXGA, Formato immagine 16:10, Processore AMD Ryzen AI 7 350"
    )


def test_a_tile_linking_through_a_form_has_no_url():
    assert "url" not in parse_tile(tile(link=False))


def test_a_single_offer_has_no_from_price():
    doc = parse_tile(tile(offers=1, price="€ 69,37"))
    assert doc["offers"] == 1
    assert "from_price" not in doc["price"]
    assert doc["price"]["amount"] == 69.37


def test_thousands_in_the_price():
    assert parse_tile(tile(price="€ 1.299,99"))["price"]["amount"] == 1299.99


def test_rating_without_reviews_or_score():
    doc = parse_tile(tile(rating=("5", None, None, "100")))
    assert doc["rating"] == {"stars": 5}


def test_a_rating_bar_that_disagrees_with_the_stars_is_a_warning():
    doc = parse_tile(tile(rating=("4.5", "3", None, "50")))
    assert any("rating bar" in w for w in doc["warnings"])


def test_a_discount_without_black_friday():
    doc = parse_tile(tile(discount=14))
    assert doc["badges"] == [{"type": "discount", "discount_percent": 14}]
    assert "warnings" not in doc


def test_a_discount_label_that_disagrees_with_what_is_shown_is_a_warning():
    html = tile(discount=14).replace("-<!-- -->14", "-<!-- -->20")
    doc = parse_tile(html)
    assert doc["badges"] == [{"type": "discount", "discount_percent": 14}]
    assert any("discount label" in w for w in doc["warnings"])


def test_a_picture_that_does_not_say_the_name_is_a_warning():
    doc = parse_tile(tile(alt="Something else"))
    assert any("title or alt" in w for w in doc["warnings"])


def test_a_srcset_that_disagrees_with_the_src_is_a_warning():
    html = tile().replace(".jpg 1x", ".png 1x")
    assert any("srcset 1x" in w for w in parse_tile(html)["warnings"])


def test_a_description_that_is_not_understood_is_a_warning():
    doc = parse_tile(tile(description="Notebook AI, 14 Pollici, Mystery item, 1,4 kg"))
    assert doc["specs"]["other"] == ["Mystery item"]
    assert any("not recognized" in w for w in doc["warnings"])
    assert any("not what its fields say" in w for w in doc["warnings"])


def test_an_energy_label_whose_alt_differs_is_a_warning():
    html = tile(energy="B").replace('alt="B"', 'alt="C"')
    assert any("energy label" in w for w in parse_tile(html)["warnings"])


def test_a_price_that_is_not_two_decimals_is_not_a_tile():
    with pytest.raises(ValueError):
        parse_tile(tile(price="€ 12"))


def test_a_tile_without_its_parts_is_an_error():
    with pytest.raises(ValueError, match="tile without"):
        parse_tile('<div data-testid="result-item" class="x"></div>')
    with pytest.raises(ValueError, match="picture"):
        parse_tile(tile().replace('data-testid="result-item-image"', ""))


def test_stars_missing_from_a_rating_block_is_a_warning():
    html = tile(rating=("4.5", "3", None, "90")).replace('role="meter"', "")
    doc = parse_tile(html)
    assert "rating" not in doc
    assert any("without stars" in w for w in doc["warnings"])


def test_split_tiles_keeps_the_page_order_and_cuts_the_last_one_at_the_page_tail():
    page = listing([tile(1, "One"), tile(2, "Two"), tile(3, "Three")]).decode()
    tiles = split_tiles(page)
    assert len(tiles) == 3
    assert [parse_tile(t)["id"] for t in tiles] == [1, 2, 3]
    assert "bestseller-badge" not in tiles[-1]  # that is after the pagination
    assert "badges" not in parse_tile(tiles[-1])


def test_split_tiles_without_a_tail_runs_to_the_end():
    assert len(split_tiles(tile())) == 1


def test_page_product_ids():
    page = listing([tile(1, "One"), tile(2, "Two")]).decode()
    assert page_product_ids(page) == [1, 2]
    assert page_product_ids("<html></html>") is None


def test_the_sponsored_tile_is_told_from_a_product():
    assert is_sponsored(sponsored_tile())
    assert not is_sponsored(tile())
    with pytest.raises(ValueError, match="tile without"):
        parse_tile(sponsored_tile())  # no id, no description, no offers: not a product


def test_a_tile_marked_sponsored_that_has_a_product_id_is_a_product_with_a_warning():
    html = tile().replace(
        '<div data-testid="unit-product-summary">',
        '<span data-testid="sponsored-badge">Sponsorizzato</span>'
        '<div data-testid="unit-product-summary">',
    )
    assert not is_sponsored(html)
    assert parse_tile(html)["warnings"] == ["the tile is marked as sponsored"]


def test_split_tiles_gives_the_sponsored_tile_its_place():
    page = listing([tile(1, "One"), sponsored_tile(), tile(2, "Two")]).decode()
    tiles = split_tiles(page)
    assert [is_sponsored(t) for t in tiles] == [False, True, False]
    assert page_product_ids(page) == [1, 2]  # the data layer lists the products only


def test_an_element_the_parser_does_not_read_is_a_warning():
    html = tile().replace(
        '<div data-testid="unit-product-summary">',
        '<div data-testid="new-promo-badge"></div><div data-testid="unit-product-summary">',
    )
    assert any("new-promo-badge" in w for w in parse_tile(html)["warnings"])
    assert "warnings" not in parse_tile(tile(rating=("4", "3", "8", "80"), energy="A"))


def test_a_tile_with_neither_a_link_nor_a_form_is_a_warning():
    html = tile(link=False).replace('data-testid="form"', "").replace('data-testid="button"', "")
    assert any("no link" in w for w in parse_tile(html)["warnings"])
    assert "warnings" not in parse_tile(tile(link=False))


def test_a_picture_without_a_2x_has_no_url_2x():
    html = tile().replace(
        ", https://cdn.idealo.com/folder/Product/207643424/s10_produktbild_gross/"
        "lenovo-v15-g5.jpg 2x",
        "",
    )
    assert "url_2x" not in parse_tile(html)["image"]


def test_a_price_that_does_not_read_as_a_number_is_a_warning():
    doc = parse_tile(tile(price="€ 1.23,50"))
    assert any("is not what its number says" in w for w in doc["warnings"])

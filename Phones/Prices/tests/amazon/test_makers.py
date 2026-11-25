"""The maker of a listing, in GSMArena's words (makers.py)."""

# pylint: disable=missing-function-docstring  # the test names say what they check

from src.amazon.makers import Makers
from tests.matching.fixtures import device

POOL = [
    device(1, "Xiaomi Redmi Note 14", brand="Xiaomi"),
    device(2, "Xiaomi Redmi Note 14 Pro", brand="Xiaomi"),
    device(3, "Xiaomi Redmi 15C", brand="Xiaomi"),
    device(4, "Xiaomi Poco X7", brand="Xiaomi"),
    device(5, "Xiaomi Poco X8", brand="Xiaomi"),
    device(6, "Xiaomi Poco F6", brand="Xiaomi"),
    device(7, "Google Pixel 10", brand="Google"),
    device(8, "Google Pixel 10 Pro", brand="Google"),
    device(9, "Google Pixel 11", brand="Google"),
    device(10, "ZTE nubia Neo 5", brand="ZTE"),
    device(16, "ZTE nubia Neo 6", brand="ZTE"),
    device(17, "ZTE nubia Flip 3", brand="ZTE"),
    device(18, "ZTE nubia Air", brand="ZTE"),
    device(11, "Infinix Note 30", brand="Infinix"),
    device(12, "Infinix Note 40", brand="Infinix"),
    device(13, "Tecno Note 50", brand="Tecno"),
    device(14, "Tecno Note 60", brand="Tecno"),
    device(15, "Oppo Reno15", brand="Oppo"),
]


def test_a_name_that_opens_with_a_maker_is_that_makers():
    makers = Makers(POOL)
    assert makers.of("Xiaomi Redmi 15C", "Smartphone") == "Xiaomi"
    assert makers.of("OPPO Reno15 F 5G", "x") == "Oppo"  # as GSMArena writes it, not the seller
    assert makers.of("Google Pixel 11", "Pixel") == "Google"


def test_a_line_only_one_maker_has_is_that_makers():
    makers = Makers(POOL)
    assert makers.of("POCO C95 Pro", "POCO") == "Xiaomi"
    assert makers.of("Redmi Note 17 5G", "Redmi") == "Xiaomi"
    assert makers.of("Pixel 10a", "Pixel") == "Google"
    assert makers.of("nubia Air", "nubia") == "ZTE"


def test_a_word_several_makers_use_is_no_line():
    assert Makers(POOL).of("Note 23", "Note") == "Note"  # Infinix's and Tecno's: whose?


def test_a_line_needs_a_few_phones_to_be_one():
    pool = [device(1, "Acme Odd 1", brand="Acme"), device(2, "Acme Odd 2", brand="Acme")]
    assert Makers(pool).of("Odd 3", "scraper") == "scraper"


def test_what_names_no_maker_keeps_the_scrapers_brand():
    makers = Makers(POOL)
    assert makers.of("Neow SAFE", "Neow") == "Neow"
    assert makers.of("", "Neow") == "Neow"
    assert Makers([]).of("Xiaomi Redmi 15C", "Xiaomi") == "Xiaomi"

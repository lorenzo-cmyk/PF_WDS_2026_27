"""The description under a title: parsed into fields and rebuilt from them (specs.py, text.py)."""

# pylint: disable=missing-function-docstring  # the test names say what they check

import pytest

from src.parsers.specs import parse_specs, rebuild, split_items
from src.common.documents import prune
from src.parsers.text import it_format, it_number, squash

DESCRIPTIONS = [
    "Smartphone 5G, 6,3 pollici, 120 Hz, 48 MP, RAM 8 GB, A19, iOS 26, 3.692 mAh",
    "Smartphone 4G, 6,56 pollici, HD, 90 Hz, RAM 4 GB, 128 GB, T606, Android 13, 4.900 mAh, "
    "Memoria espandibile",
    "Smartphone Dual Sim, Mercato EU-Version, 6,7 pollici, Full HD, 120 Hz, 50 MP, RAM 12 GB, "
    "1 TB, Dimensity 9400, Android 16 Go, 5.000 mAh",
    "Cellulare per anziani, 2,4 pollici, 1.000 mAh, Memoria espandibile",
    "Dumb Phone, 1,77 pollici, Nokia Series 30+, 1.450 mAh",
    "Smartphone Dual Sim",
    "Smartphone 4G, 6 pollici, Android Go",
    "Smartphone 4G, 6,0 pollici, HarmonyOS 5.0",
    "Smartphone 5G, Mercato EU-Version, 6,7 pollici, Full HD, 120 Hz, RAM 8 GB, 256 GB, "
    "Exynos 1680, Android 16, 5.000 mAh, Memoria espandibile",
    "Smartphone cinese, 6,68 pollici, HD, 8 MP, Android 4.2 Jelly Bean, 2.100 mAh",
    "Smartphone 4G, 2,8 pollici, KaiOS Smart Feature, 1.400 mAh",
    "Smartphone Dual Sim, 1,77 pollici, Nucleus OS, 800 mAh",
]


@pytest.mark.parametrize("description", DESCRIPTIONS)
def test_rebuild_gives_the_description_back(description):
    assert rebuild(parse_specs(description)) == description


def test_all_the_items_become_fields():
    assert parse_specs(DESCRIPTIONS[1]) == {
        "category": "Smartphone 4G",
        "network": "4G",
        "display": {"inches": 6.56, "resolution": "HD", "hz": 90},
        "ram": {"amount": 4, "unit": "GB"},
        "storage": {"amount": 128, "unit": "GB"},
        "chipset": "T606",
        "os": {"name": "Android", "version": "13"},
        "battery_mah": 4900,
        "expandable_memory": True,
    }


def test_thousands_and_units():
    specs = parse_specs(DESCRIPTIONS[2])
    assert specs["storage"] == {"amount": 1, "unit": "TB"}
    assert specs["os"] == {"name": "Android", "version": "16", "edition": "Go"}
    assert specs["market"] == "EU-Version"
    assert parse_specs(DESCRIPTIONS[0])["battery_mah"] == 3692


def test_os_without_version_and_with_a_plus():
    assert parse_specs(DESCRIPTIONS[6])["os"] == {"name": "Android", "edition": "Go"}
    assert parse_specs(DESCRIPTIONS[4])["os"] == {"name": "Nokia Series", "version": "30+"}


def test_a_float_written_with_a_zero_stays_a_float():
    assert parse_specs(DESCRIPTIONS[7])["display"]["inches"] == 6.0
    assert isinstance(parse_specs(DESCRIPTIONS[7])["display"]["inches"], float)


def test_category_alone_and_network_only_when_it_ends_with_a_generation():
    specs = parse_specs("Smartphone Dual Sim")
    assert specs == {"category": "Smartphone Dual Sim"}


def test_the_first_unlabelled_item_is_the_chipset_the_next_ones_are_not_understood():
    specs = parse_specs("Smartphone 4G, 6 pollici, Zeta 1, Mystery OS, 5.000 mAh")
    assert specs["chipset"] == "Zeta 1"
    assert specs["other"] == ["Mystery OS"]
    assert rebuild(specs) != "Smartphone 4G, 6 pollici, Zeta 1, Mystery OS, 5.000 mAh"


def test_a_description_starting_with_a_labelled_item_has_no_category():
    assert "category" not in parse_specs("6 pollici, 5.000 mAh")


def test_an_item_out_of_order_shows_up_in_the_rebuild():
    text = "Smartphone 4G, 5.000 mAh, 6 pollici"
    assert rebuild(parse_specs(text)) != text


def test_split_items_ignores_empty_items():
    assert split_items("a, , b") == ["a", "b"]


def test_italian_numbers():
    assert it_number("3.692") == 3692
    assert it_number("4,96") == 4.96
    assert it_number("1.299,99") == 1299.99
    assert it_format(3692) == "3.692"
    assert it_format(1299.99, 2) == "1.299,99"
    assert it_format(4.96) == "4,96"


def test_squash_collapses_non_breaking_spaces():
    assert squash("a\xa0 b\n c") == "a b c"


def test_prune_drops_what_the_page_does_not_give():
    doc = {"a": None, "b": [], "c": {"d": None}, "flag": False, "kept": [{"x": 1, "y": None}]}
    assert prune(doc, {"flag"}) == {"kept": [{"x": 1}]}
    assert prune({"flag": True}, {"flag"}) == {"flag": True}


def test_the_market_comes_right_after_the_category():
    specs = parse_specs(DESCRIPTIONS[8])
    assert specs["market"] == "EU-Version"
    assert "other" not in specs


def test_os_editions_and_codenames():
    assert parse_specs(DESCRIPTIONS[9])["os"] == {
        "name": "Android",
        "version": "4.2",
        "edition": "Jelly Bean",
    }
    assert parse_specs(DESCRIPTIONS[10])["os"] == {"name": "KaiOS", "edition": "Smart Feature"}
    assert parse_specs(DESCRIPTIONS[11])["os"] == {"name": "Nucleus OS"}
    assert "chipset" not in parse_specs(DESCRIPTIONS[11])

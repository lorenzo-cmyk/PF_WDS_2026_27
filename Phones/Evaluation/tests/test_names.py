import json

import pytest
from src.decision import cli, names

from .conftest import catalogue, phone

K = names.Known
DATASET = [
    K("Apple", "Apple iPhone 16", "iphone16", True),
    K("Samsung", "Samsung Galaxy A17 4G", "a17", False),
    K("Samsung", "Samsung Galaxy A17", "a17_5g", True),
    K("Xiaomi", "Xiaomi Redmi Note 14 Pro+ 5G (Global)", "rn14pp", True),
    K("Xiaomi", "Xiaomi Redmi Note 14 Pro 5G", "rn14p", True),
    K("Xiaomi", "Xiaomi Redmi Note 14 Pro 5G (India)", "rn14p_in", True),
    K("Xiaomi", "Xiaomi 15", "x15", True),
    K("OnePlus", "OnePlus 15", "op15", True),
    K("Cubot", "Cubot Note 50", "cubot_n50", False),
    K("Realme", "Realme Note 50", "realme_n50", False),
    K("Honor", "Honor Magic7 Lite", "magic7lite", True),
    K("Nokia", "Nokia 3210", "n3210", False),
    K("Fairphone", "Fairphone 5", "fp5", True),
]
PRICES = {
    "iphone16": 700.0,
    "a17": 150.0,
    "a17_5g": 180.0,
    "rn14pp": 300.0,
    "rn14p": 250.0,
    "rn14p_in": 240.0,
    "x15": 600.0,
    "op15": 650.0,
    "cubot_n50": 90.0,
    "realme_n50": 80.0,
    "magic7lite": 250.0,
    "fp5": 400.0,
}


@pytest.fixture
def matcher():
    return names.Matcher(DATASET, PRICES)


def test_words_and_generation():
    assert names.words("Redmi Note 14 Pro+ 5G (Global) 12 GB/256 GB") == ["redmi", "note", "14", "pro", "plus", "5g"]
    assert names.words("Pixel 9 8/256GB") == ["pixel", "9"]
    assert names.generation("Galaxy A16 5G") == "5g" and names.generation("Galaxy A16") is None


def test_brand_decides(matcher):
    assert matcher.match("Xiaomi 15").slugs == ["x15"]
    assert matcher.match("OnePlus 15").slugs == ["op15"]
    assert matcher.match("15").where == "unknown"  # a bare key of two brands is ambiguous
    assert matcher.match("Note 50").where == "unknown"
    assert matcher.match("Realme Note 50").slugs == ["realme_n50"]
    assert matcher.match("Magic7 Lite").slugs == ["magic7lite"]  # one brand owns the key
    assert matcher.match("Honor Magic 7 Lite").slugs == ["magic7lite"]
    assert matcher.match("Fairphone 5").slugs == ["fp5"]  # the brand is the whole name
    assert matcher.match("iPhone 16").slugs == ["iphone16"] and matcher.match("Apple iPhone 16 128GB").slugs


def test_version_by_the_5g_fact(matcher):
    assert matcher.match("Galaxy A17 5G").slugs == ["a17_5g"]  # its name has no '5G': the fact decides
    assert matcher.match("Samsung Galaxy A17 4G").slugs == ["a17"]
    assert matcher.match("Galaxy A17 LTE").slugs == ["a17"]
    assert matcher.match("Galaxy A17").slugs == ["a17_5g"]  # no generation said: the plain name
    assert matcher.match("Redmi Note 14 Pro+").slugs == ["rn14pp"]
    assert matcher.match("Xiaomi Redmi Note 14 Pro 5G").slugs == ["rn14p_in"]  # regional versions: the cheapest


def test_a_version_of_a_phone_is_that_phone(matcher):
    # an interface names the version the user buys: its memory and colour do not make it another phone
    assert matcher.match("Samsung Galaxy A17 (6 GB RAM / 128 GB)").slugs == ["a17_5g"]
    assert matcher.match("Samsung Galaxy A17 4G, Forest Green, 128 GB, 6 GB RAM").slugs == ["a17"]
    assert matcher.match("Honor Magic7 Lite 256 GB with 8 GB RAM").slugs == ["magic7lite"]
    assert matcher.match("Fairphone 5 (256 GB, 8 GB RAM)").slugs == ["fp5"]
    assert matcher.match("iPhone 13, Midnight, 128 GB").where == "unknown"  # still not a phone of ours
    assert names.Matcher.phone_part("Fairphone 5") == "Fairphone 5"
    assert names.Matcher.phone_part("256 GB phone") == "256 GB phone"  # nothing before the version: left as is
    # the word that joins the version to the name goes with it
    assert matcher.match("Fairphone 5 with 256 GB").slugs == ["fp5"]
    assert matcher.match("Samsung Galaxy A17 5G in 128 GB").slugs == ["a17_5g"]
    assert names.Matcher.phone_part("Honor Magic7 Lite with 8 GB RAM and 256 GB storage") == "Honor Magic7 Lite"


def test_places(matcher):
    assert matcher.match("Nokia 3210 4G").where == "dataset"
    assert matcher.match("iPhone 13").where == "unknown" and not matcher.match("iPhone 13").slugs
    assert matcher.match("").where == "unknown"
    assert names.Matcher.version("Galaxy A17 5G", [DATASET[1]]) == [DATASET[1]]  # nothing better: keep what there is


def test_load_matcher_command_helper(tmp_path):
    (tmp_path / "parsed").mkdir()
    row = {"brand": "Apple", "name": "Apple iPhone 16", "slug": "iphone16", "network": {"technologies": ["5G"]}}
    (tmp_path / "parsed" / "datasheets.jsonl").write_text(json.dumps(row) + "\n")
    cat = catalogue([phone("iphone16", brand="Apple")])
    m = cli.load_matcher(cat, {"data_dir": str(tmp_path)})
    assert m.match("iPhone 16").slugs == ["iphone16"]


def test_load(tmp_path):
    (tmp_path / "parsed").mkdir()
    rows = [
        {
            "brand": k.brand,
            "name": k.name,
            "slug": k.slug,
            **({"network": {"technologies": ["LTE", "5G"]}} if k.has_5g else {}),
        }
        for k in DATASET
    ]
    (tmp_path / "parsed" / "datasheets.jsonl").write_text("\n".join(map(json.dumps, rows)) + "\n\n")
    m = names.load(tmp_path, {"iphone16": 700.0})
    assert m.match("iPhone 16").where == "catalogue" and m.match("Galaxy A17").where == "dataset"
    assert m.match("Galaxy A17 5G").where == "dataset"


def test_a_match_knows_the_brand_whatever_its_place(matcher):
    assert matcher.match("Galaxy A17 5G").brand == "Samsung"  # a phone of the catalogue
    assert matcher.match("Nokia 3210").brand == "Nokia" and matcher.match("Nokia 3210").where == "dataset"
    assert (
        matcher.match("Samsung Galaxy S3").brand == "Samsung" and matcher.match("Samsung Galaxy S3").where == "unknown"
    )
    assert matcher.match("Pixel 2").brand is None  # a brand the dataset does not hold, and none written


def test_an_idealo_product_is_the_phone_it_is_a_version_of():
    m = names.Matcher(
        DATASET, PRICES, products=[("Fairphone 5 Eco Green", "fp5"), ("Shared Name", "a17"), ("Shared Name", "x15")]
    )
    assert m.match("Fairphone 5 Eco Green").slugs == ["fp5"]  # no phone has that name: the product's
    assert m.match("Shared Name").where == "unknown"  # a name two phones share does not say which
    assert names.Matcher(DATASET, PRICES).match("Fairphone 5 Eco Green").where == "unknown"


@pytest.mark.parametrize(
    "name",
    [
        "Motorola",
        "Poco",
        "Moto",
        "Honor",
        "8/256 GB in green",
        "8 GB RAM / 512 GB White",
        "12 GB / 512 GB White",
        "Lavender",
    ],
)
def test_not_a_phone(matcher, name):
    assert matcher.not_a_phone(name)


@pytest.mark.parametrize(
    "name",
    [
        "Xiaomi 15",
        "Samsung Galaxy A17 (6 GB RAM / 128 GB)",
        "Nothing Phone (2a) 128 GB",
        "Galaxy S23 Ultra Lavender",
        "Poco X7 Pro",
    ],
)
def test_a_phone_is_a_phone(matcher, name):
    assert not matcher.not_a_phone(name)


def test_a_name_without_its_sub_brand_is_the_phone(matcher):
    # "Samsung A17" for "Samsung Galaxy A17"; the sub-brand word is not needed when the brand is written
    assert matcher.match("Samsung A17 5G").slugs == ["a17_5g"]
    assert matcher.match("Honor Magic7 Lite").slugs == ["magic7lite"]


def test_a_year_an_interface_adds_is_dropped_only_when_nothing_matches_with_it(matcher):
    assert matcher.match("Xiaomi 15 (2025)").slugs == ["x15"]
    assert matcher.match("Fairphone 5 (2023)").slugs == ["fp5"]
    ph = names.Matcher(DATASET + [K("Motorola", "Motorola Moto G (2025)", "g25", False)], {**PRICES, "g25": 100.0})
    assert ph.match("Motorola Moto G (2025)").slugs == ["g25"]  # the year is part of the name: kept


@pytest.mark.parametrize("name", ["Samsung Galaxy A-series", "Apple iPhone series", "Fairphone 5-type model"])
def test_a_family_is_no_phone(matcher, name):
    assert matcher.not_a_phone(name)


def test_a_short_name_is_the_one_shown_phone_it_can_mean(matcher):
    assert matcher.match("Honor Lite").where == "unknown"  # on its own it is nothing
    assert matcher.among("Honor Lite", ["magic7lite"]).slug == "magic7lite"  # the brand and words of the name
    assert matcher.match("Honor Lite", ["magic7lite"]).slugs == ["magic7lite"]
    assert matcher.among("Honor Lite", ["x15"]) is None  # only what the conversation showed
    assert matcher.among("Honor", ["magic7lite"]) is None  # a brand alone
    assert matcher.among("Samsung A17", ["a17", "a17_5g"]) is None  # either
    assert matcher.among("Samsung A17", ["a17_5g"]).slug == "a17_5g"
    assert matcher.among("Xiaomi 15", ["op15"]) is None  # another brand's


VERSIONS = {
    "type": "versions",
    "slug": "x15",
    "versions": [
        {"label": "256 GB · 12 GB RAM", "listings": [{"name": "Xiaomi 15 Verde Salvia"}]},
        {"label": "Xiaomi 15 Nero", "listings": []},
    ],
}


def test_a_listing_of_the_versions_shown_is_their_phone(matcher):
    assert names.version_of("Verde Salvia", VERSIONS) == "x15"
    assert names.version_of("Nero", VERSIONS) == "x15"
    assert names.version_of("Rosso", VERSIONS) is None  # words no listing has
    assert names.version_of("Nero", None) is None
    assert matcher.match("Verde Salvia", versions=VERSIONS).slugs == ["x15"]
    assert matcher.match("Verde Salvia").where == "unknown"

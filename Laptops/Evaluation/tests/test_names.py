import json

import pytest
from src.decision import cli, names

from .conftest import catalogue, laptop

K = names.Known
CATALOGUE = [
    K("ASUS", "ASUS ROG Strix G16 G614JV", "strix_g16_jv"),
    K("ASUS", "ASUS ROG Strix G16 G615LP", "strix_g16_lp"),
    K("ASUS", "ASUS ROG Strix G16 G615LP, RTX 5070", "strix_g16_lp_5070"),
    K("Apple", "Apple MacBook Air 13 M4", "air13_m4"),
    K("Apple", "Apple MacBook Air 15 M4", "air15_m4"),
    K("Lenovo", "Lenovo ThinkPad X1 Carbon G12", "x1c_g12"),
    K("Lenovo", "Lenovo ThinkPad X1 Carbon G13", "x1c_g13"),
    K("Dell", "Dell XPS 13 (2026) DX13260", "xps13"),
    K("HP", "HP EliteBook 840 G11", "eb840"),
    K("HP", "HP 255 G8, R5 5500U", "hp255"),
]
PRICES = {
    "strix_g16_jv": 1500.0,
    "strix_g16_lp": 2000.0,
    "strix_g16_lp_5070": 2200.0,
    "air13_m4": 1100.0,
    "air15_m4": 1400.0,
    "x1c_g12": 2500.0,
    "x1c_g13": 1900.0,
    "xps13": 1100.0,
    "eb840": 1300.0,
    "hp255": 500.0,
}
LIBRARY = [("ASUS", "ASUS ROG Strix G14 G401"), ("Acemagic", "Acemagic AX15"), ("Dell", "Latitude 7440")]


@pytest.fixture
def matcher():
    return names.Matcher(CATALOGUE, PRICES, LIBRARY)


def test_words():
    assert names.words("ThinkPad X1 Carbon Gen 12 (16 GB/512 GB)") == ["thinkpad", "x1", "carbon", "g12"]
    assert names.words("Lenovo Yoga 7 14-inch laptop") == ["lenovo", "yoga", "7", "14"]
    assert names.words('MacBook Air 13" M4') == ["macbook", "air", "13", "m4"]
    assert names.words("MSI Prestige A16 AI+") == ["msi", "prestige", "a16", "ai", "plus"]
    assert names.forms("Zenbook 14 (Core Ultra 7, 32 GB)") == ["Zenbook 14 (Core Ultra 7, 32 GB)", "Zenbook 14"]
    assert names.forms("Zenbook 14") == ["Zenbook 14"]


def test_the_whole_name_is_that_laptop(matcher):
    assert matcher.match("ASUS ROG Strix G16 G614JV").slugs == ["strix_g16_jv"]
    assert matcher.match("rog strix g16 g614jv asus").slugs == ["strix_g16_jv"]  # the words, in any order
    assert matcher.match("Dell XPS 13 (2026) DX13260").where == "catalogue"


def test_a_shorter_name_is_the_closest_laptop_then_the_cheapest(matcher):
    assert matcher.match("Dell XPS 13").slugs == ["xps13"]
    assert matcher.match("Apple MacBook Air M4").slugs == ["air13_m4"]  # two sizes: the cheaper
    assert matcher.match("MacBook Air 15 M4").slugs == ["air15_m4"]
    assert matcher.match("ThinkPad X1 Carbon Gen 13").slugs == ["x1c_g13"]
    assert matcher.match("ASUS ROG Strix G16 G615LP").slugs == ["strix_g16_lp"]  # the closest: the fewest words more
    assert matcher.match("HP 255 G8").slugs == ["hp255"]


def test_the_brand_written_is_one_of_the_words(matcher):
    assert matcher.match("HP XPS 13").where == "unknown"
    assert matcher.match("Lenovo ThinkPad X1 Carbon Gen 12").slugs == ["x1c_g12"]
    assert matcher.match("Dell ThinkPad X1 Carbon Gen 12").where == "unknown"


def test_a_name_with_more_than_the_laptop_says(matcher):
    assert matcher.match("Apple MacBook Air 13 M4 (16 GB, 512 GB, silver)").slugs == ["air13_m4"]
    assert matcher.match("Dell XPS 13 (2026) DX13260 Core Ultra 7").slugs == ["xps13"]  # an addition: a processor
    assert matcher.match("ASUS ROG Strix G16 G614JV RTX 5070").slugs == ["strix_g16_jv"]
    # a model code the laptop does not have is another laptop, not an addition
    assert matcher.match("ASUS ROG Strix G16 G999XX").where == "unknown"
    assert matcher.match("ThinkPad X1 Carbon Gen 14").where == "unknown"  # another generation


def test_names_too_short_to_say_which_land_nowhere(matcher):
    assert matcher.match("").where == "unknown" and matcher.match("MacBook").where == "unknown"
    assert matcher.match("Laptop").where == "unknown"


def test_places(matcher):
    assert (
        matcher.match("ASUS ROG Strix G14 G401").where == "dataset"
    )  # Notebookcheck lists it, idealo does not sell it
    assert matcher.match("Acemagic AX15").where == "dataset"  # the library's name already has the maker
    assert matcher.match("Latitude 7440").where == "dataset" and matcher.match("Latitude 7440").brand == "Dell"
    assert matcher.match("Acme Laptop 3000").where == "unknown"


def test_a_match_knows_the_brand_whatever_its_place(matcher):
    assert matcher.match("MacBook Air 15 M4").brand == "Apple"
    assert matcher.match("Acemagic AX15").brand == "Acemagic"
    assert matcher.match("Apple MacBook Pro 99").brand == "Apple"  # a brand written: one of the dataset's
    assert matcher.match("Framework 13").brand is None


def test_load(tmp_path):
    lib = tmp_path / "library.jsonl"
    rows = [{"manufacturer": m, "name": n} for m, n in LIBRARY]
    lib.write_text("\n".join(map(json.dumps, rows)) + "\n\n")
    cat = catalogue([laptop("air", brand="Apple", price=1100.0)])
    cat.laptops[0].rec["full_name"] = "Apple MacBook Air 13 M4"
    m = names.load(cat, lib)
    assert m.match("MacBook Air 13 M4").slugs == ["air"] and m.match("Acemagic AX15").where == "dataset"
    assert names.load(cat, tmp_path / "missing.jsonl").match("Acemagic AX15").where == "unknown"  # no library: none
    assert names.load(cat).match("MacBook Air 13 M4").where == "catalogue"


def test_load_matcher_command_helper():
    cat = catalogue([laptop("air", brand="Apple", price=1100.0)])
    cat.laptops[0].rec["full_name"] = "Apple MacBook Air 13 M4"
    assert cli.load_matcher(cat, {}).match("MacBook Air 13 M4").slugs == ["air"]

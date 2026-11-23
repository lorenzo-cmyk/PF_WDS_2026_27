"""Names, the GSMArena pool and the learned variant words (names.py, pool.py, variants.py)."""

# pylint: disable=missing-function-docstring  # the test names say what they check

from src.matching.names import compact, split_region, strip_leading, tokens
from src.matching.pool import chipset_tokens, device_from, load_pool, size_mb
from src.matching.variants import is_variant_word, learn_lexicon, same_hardware
from tests.matching.fixtures import listing, product, write_jsonl


def test_tokens():
    assert tokens("Xiaomi Redmi Note 14 Pro+ 5G") == [
        "xiaomi",
        "redmi",
        "note",
        "14",
        "pro",
        "plus",
        "5g",
    ]
    assert tokens("Nothing Phone (3a)") == ["nothing", "phone", "3a"]
    assert tokens("Café Ünico") == ["cafe", "unico"]


def test_brand_words_that_open_a_name_are_stripped():
    brands = frozenset({"zte", "nubia"})
    assert strip_leading(tokens("ZTE nubia Flip 2"), brands) == ["flip", "2"]
    assert strip_leading(tokens("nubia Flip 2"), brands) == ["flip", "2"]
    assert strip_leading(tokens("Flip nubia"), brands) == ["flip", "nubia"]  # only the opening


def test_compact_joins_the_words():
    assert compact(["magic", "7"]) == compact(["magic7"]) == "magic7"


def test_a_region_suffix_is_split_but_other_parentheses_are_the_name():
    assert split_region("Xiaomi Redmi Note 14 (China)") == ("Xiaomi Redmi Note 14", "china")
    assert split_region("Nothing Phone (3a)") == ("Nothing Phone (3a)", None)
    assert split_region("Alcatel 3 (2025)") == ("Alcatel 3 (2025)", None)
    assert split_region("Plain Name") == ("Plain Name", None)


def test_sizes_and_chipsets():
    assert size_mb({"amount": 8, "unit": "GB"}) == 8192
    assert size_mb({"amount": 1, "unit": "TB"}) == 1048576
    assert size_mb(None) is None
    assert chipset_tokens("Qualcomm SM8750 Snapdragon 8 Elite") == frozenset(
        {"sm8750", "snapdragon", "8", "elite"}
    )
    assert chipset_tokens(None) is None
    # the same chipset written two ways, and 'for Galaxy' is not part of its name
    assert chipset_tokens("Snapdragon 6s Gen 1") == chipset_tokens("Snapdragon 6s Gen1")
    assert chipset_tokens("Snapdragon 8 Gen 2 for Galaxy") == frozenset({"snapdragon", "8", "gen2"})


def test_a_device_from_a_listing_alone():
    doc = listing(
        7,
        "Acme Phone (China)",
        display={"inches": 6.5},
        battery={"mah": 5000},
        chipset={"name": "Alpha 1"},
        primary_camera={"mp": 50},
        ram={"amount": 8, "unit": "GB"},
        storage={"amount": 256, "unit": "GB"},
    )
    found = device_from(doc, None)
    assert (found.full_name, found.region, found.year) == ("Acme Phone", "china", 2025)
    assert (found.inches, found.battery_mah, found.camera_mp) == (6.5, 5000, 50)
    assert found.memory == frozenset({(8192, 262144)})
    assert found.has_5g is None and not found.has_datasheet


def test_a_datasheet_with_several_chipsets_keeps_them_all():
    sheet = {
        "platform": {
            "chipset": [
                {"name": "Exynos 1330"},
                {"name": "Dimensity 700"},
                {"name": "Exynos  1330"},
            ]
        }
    }
    found = device_from(listing(9, "Acme Phone"), sheet)
    assert found.chipset == frozenset({"exynos", "1330"})
    assert found.other_chipsets == (frozenset({"dimensity", "700"}),)  # no repeats
    one = device_from(listing(10, "Acme Two"), {"platform": {"chipset": [{"name": "Beta 2"}]}})
    assert not one.other_chipsets


def test_a_chipset_entry_with_or_is_two_chipsets_and_keeps_its_line():
    sheet = {
        "platform": {
            "chipset": [
                {"vendor": "Exynos", "name": "1330 (5 nm) or Mediatek Dimensity 6300"},
                {"name": "MT8788V/WA"},  # a slash is one chipset with its variants
            ]
        }
    }
    found = device_from(listing(11, "Acme Phone"), sheet)
    assert found.chipset == frozenset({"exynos", "1330", "5", "nm"})
    assert found.other_chipsets == (
        frozenset({"dimensity", "6300"}),
        frozenset({"mt8788v", "wa"}),
    )


def test_the_datasheet_says_more_than_the_listing():
    sheet = {
        "display": {"size": {"inches": 6.7}},
        "battery": {"type": [{"mah": 5100}]},
        "platform": {"chipset": [{"name": "Beta 2"}]},
        "main_camera": {"modules": [{"mp": 64}]},
        "memory": {
            "internal": [
                {"ram": {"amount": 12, "unit": "GB"}, "storage": {"amount": 512, "unit": "GB"}},
                {"storage": {}},
            ]
        },
        "network": {"technologies": ["GSM", "LTE", "5G"]},
    }
    found = device_from(listing(7, "Acme Phone", display={"inches": 6.5}), sheet)
    assert (found.inches, found.battery_mah, found.camera_mp) == (6.7, 5100, 64)
    assert found.chipset == frozenset({"beta", "2"})
    assert found.memory == frozenset({(12288, 524288)})
    assert found.has_5g is True and found.has_datasheet
    assert (
        device_from(listing(8, "Acme Two"), {"network": {"technologies": ["LTE"]}}).has_5g is False
    )


def test_load_pool_keeps_phones_and_reads_the_datasheets(tmp_path):
    write_jsonl(
        tmp_path / "devices.jsonl",
        [listing(1, "Acme One"), listing(2, "Acme Tab", kind="tablet"), listing(3, "Acme Three")],
    )
    assert [d.gsmarena_id for d in load_pool(tmp_path)] == [1, 3]  # no datasheets.jsonl: fine
    write_jsonl(
        tmp_path / "datasheets.jsonl", [{"slug": "acme_one-1", "network": {"technologies": ["5G"]}}]
    )
    assert [d.has_datasheet for d in load_pool(tmp_path)] == [True, False]


def test_variant_words_are_learned_from_products_that_extend_a_shorter_name():
    products = [
        product("Acme Phone 1", pid=1),
        product("Acme Phone 1 Red", pid=2),
        product("Acme Phone 1 256GB Red", pid=3),
        product("Acme Phone 1 Blue", pid=4),
        product("Acme Phone 1 Blue 128GB", pid=5),
        product("Acme Phone 1 128GB Blue", pid=8),
        product("Acme Phone 1 Pro", pid=6, battery_mah=6000, chipset="Beta 2"),  # another phone
        product("Acme Phone 1 Pro Max", pid=7, battery_mah=6000, chipset="Beta 2"),
    ]
    lexicon = learn_lexicon(products)
    assert {"red", "blue"} <= lexicon
    assert "pro" not in lexicon  # different hardware
    assert "red" not in learn_lexicon(products, frozenset({"red"}))
    assert all(not w.isdigit() for w in lexicon)


def test_same_hardware_needs_two_shared_facts_and_no_disagreement():
    base = product("A")
    assert same_hardware(base, product("B"))
    assert not same_hardware(base, product("B", battery_mah=4000))
    bare = {"specs": {"battery_mah": 5000}}
    assert not same_hardware(base, bare)  # only one shared fact


def test_what_counts_as_a_variant_word():
    lexicon = frozenset({"red"})
    assert all(is_variant_word(w, lexicon) for w in ("256gb", "1tb", "5g", "lte", "red"))
    assert not is_variant_word("pro", lexicon)

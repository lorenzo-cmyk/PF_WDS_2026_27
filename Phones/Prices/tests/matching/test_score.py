"""How a phone's name and facts score against a product (score.py)."""

# pylint: disable=missing-function-docstring  # the test names say what they check

import pytest

from src.matching.score import (
    NAME_CONFLICT,
    NAME_POINTS,
    Candidate,
    Fact,
    Vocabulary,
    compare,
    idealo_storage_mb,
    name_part,
    score_candidate,
)
from tests.matching.fixtures import device, product

VOCABULARY = Vocabulary(frozenset({"black", "red"}), frozenset({"pro", "ultra"}))


def names(product_name: str, device_name: str):
    return name_part(product_name.split(), device_name.split(), VOCABULARY)


def verdicts(product_doc: dict, phone, words=()):
    return {f.name: f.agrees for f in compare(product_doc, phone, words)}


def test_a_name_the_product_holds_whole_is_the_full_points():
    assert names("phone 1", "phone 1") == (NAME_POINTS, [], [])
    points, left, missing = names("phone 1 256gb black", "phone 1")
    assert (points, left, missing) == (NAME_POINTS, ["black"], [])  # memory and colour are free


def test_what_is_left_over_costs_by_what_it_is():
    plain = names("phone 1 zorp", "phone 1")[0]
    model_word = names("phone 1 pro", "phone 1")[0]
    numbered = names("phone 1 2", "phone 1")[0]
    assert NAME_POINTS > plain > model_word  # 'Pro' says another model
    assert numbered == 1.0 and model_word == 0.5  # 3 - 2.0 and 3 - 2.5


def test_the_same_name_with_other_spaces_is_the_same_name():
    assert names("red magic 10 pro", "redmagic 10 pro")[0] == NAME_POINTS
    assert names("redmagic 10 pro", "red magic 10 pro")[0] == NAME_POINTS


def test_another_model_number_is_a_conflict():
    assert names("galaxy a14", "galaxy m13")[0] == NAME_CONFLICT
    assert names("razr 70", "razr 60")[0] == NAME_CONFLICT


def test_a_phone_with_an_extra_word_is_a_partial_fit():
    points, left, missing = names("moto g57", "moto g57 power")
    assert missing == ["power"] and left == []
    assert 0 < points < NAME_POINTS


def test_storage_and_generation_words_are_not_part_of_a_name():
    assert names("phone 1 5g 256gb", "phone 1 5g")[0] == NAME_POINTS


def test_display_and_battery_tolerances():
    doc = product()
    assert verdicts(doc, device(inches=6.6, battery_mah=4900))["inches"]
    assert not verdicts(doc, device(inches=6.9))["inches"]
    assert verdicts(doc, device(battery_mah=4800))["battery_mah"]  # 4% off: the same phone
    assert not verdicts(doc, device(battery_mah=4000))["battery_mah"]
    assert "battery_mah" not in verdicts(doc, device(battery_mah=4600))  # 8% off: neither


def test_chipsets_agree_when_one_holds_the_other():
    doc = product(chipset="Snapdragon 8 Elite")
    assert verdicts(doc, device(chipset=frozenset({"sm8750", "snapdragon", "8", "elite"})))[
        "chipset"
    ]
    assert not verdicts(doc, device(chipset=frozenset({"dimensity", "9400"})))["chipset"]


def test_a_phone_sold_with_two_chipsets_agrees_with_either():
    both = device(
        chipset=frozenset({"exynos", "1330"}), other_chipsets=(frozenset({"dimensity", "700"}),)
    )
    assert verdicts(product(chipset="Dimensity 700"), both)["chipset"]
    assert verdicts(product(chipset="Exynos 1330"), both)["chipset"]
    assert not verdicts(product(chipset="Helio G80"), both)["chipset"]
    fact = [f for f in compare(product(chipset="Dimensity 700"), both) if f.name == "chipset"][0]
    assert fact.gsmarena == "700 dimensity"  # the one that fits, not the first


def test_facts_one_side_does_not_give_are_not_counted():
    bare = device(
        inches=None,
        battery_mah=None,
        chipset=None,
        camera_mp=None,
        memory=frozenset(),
        has_5g=None,
        year=None,
    )
    assert verdicts(product(), bare) == {}


def test_memory_with_idealos_thousand_gigabytes():
    phone = device(memory=frozenset({(12288, 1048576)}))
    assert idealo_storage_mb({"amount": 1000, "unit": "GB"}) == 1048576
    assert idealo_storage_mb({"amount": 2000, "unit": "GB"}) == 2097152
    assert idealo_storage_mb(None) is None
    doc = product(ram={"amount": 12, "unit": "GB"}, storage={"amount": 1000, "unit": "GB"})
    assert verdicts(doc, phone)["memory"]
    assert not verdicts(
        product(ram={"amount": 4, "unit": "GB"}, storage={"amount": 64, "unit": "GB"}), phone
    )["memory"]
    storage_only = product(storage={"amount": 1, "unit": "TB"})
    assert verdicts(storage_only, phone)["memory"]


def test_the_network_generation_comes_from_the_products_name_not_its_category():
    five, four = device(has_5g=True), device(has_5g=False)
    assert verdicts(product("Acme Phone 1 5G", network=None), five)["generation"]
    assert not verdicts(product("Acme Phone 1 5G", network=None), four)["generation"]
    assert verdicts(product("Acme Phone 1 4G", network=None), four)["generation"]
    assert verdicts(product("Acme Phone 1 LTE", network=None), four)["generation"]
    # idealo's category calls an iPhone 16e a '4G smartphone': it says nothing
    assert "generation" not in verdicts(product("Acme Phone 1", network="4G"), five)
    assert "generation" not in verdicts(product("Acme Phone 1", network="5G"), four)
    # the phone's own name wins over its datasheet
    assert verdicts(product("Acme Phone 1 4G"), device(has_5g=None), words=["phone", "4g"])[
        "generation"
    ]
    assert verdicts(product("Acme Phone 1 5G"), device(has_5g=None), words=["phone", "5g"])[
        "generation"
    ]
    assert "generation" not in verdicts(product("Acme Phone 1 4G"), device(has_5g=None))


def test_years():
    assert verdicts(product(year=2025), device(year=2025))["year"]
    assert not verdicts(product(year=2025), device(year=2019))["year"]
    assert verdicts(product(), device(year=2023))["year"]  # no year given: 2020-2026
    assert not verdicts(product(), device(year=2012))["year"]
    # idealo's year can be a year early: announced in January 2024, listed as 2023
    assert verdicts(product(year=2023), device(year=2024))["year"]
    assert not verdicts(product(year=2023), device(year=2025))["year"]


def test_region_only_counts_when_the_product_says_one():
    doc = product(market="China-Version")
    assert verdicts(doc, device(region="china"))["region"]
    assert not verdicts(doc, device(region="india"))["region"]
    assert "region" not in verdicts(product(), device(region="china"))


def test_the_score_weighs_conflicts_more_than_agreements():
    phone = device()
    agree = Candidate(phone, 3.0, [], [], [Fact("inches", 6.5, 6.5, True)])
    conflict = Candidate(phone, 3.0, [], [], [Fact("inches", 6.5, 7.5, False)])
    assert agree.score == 5.0 and conflict.score == 0.0  # 3 + 2, 3 - 2 * 1.5
    soft = Candidate(phone, 3.0, [], [], [Fact("memory", "a", "b", False)])
    assert soft.score == 2.5  # memory combinations are only partly listed: half a point
    assert agree.agreements == 1 and conflict.agreements == 0


def test_a_whole_candidate():
    candidate = score_candidate(product(), ["phone", "1"], device(), ["phone", "1"], VOCABULARY)
    assert candidate.name_points == NAME_POINTS and candidate.score > 8


@pytest.mark.parametrize("words", [[], ["x"]])
def test_an_empty_device_name_never_fits(words):
    assert names("phone 1", " ".join(words))[0] <= 0.0


def test_what_is_not_the_model_nor_a_variant_is_unexplained():
    candidate = score_candidate(
        product(),
        ["phone", "1", "zorp", "red", "256gb"],
        device(),
        ["phone", "1"],
        VOCABULARY,
    )
    assert candidate.left_over == ["zorp", "red"]  # a memory size is a fact, not a name
    assert candidate.unexplained == ["zorp"]


def test_the_same_words_in_another_order_are_the_same_name():
    assert names("1 phone", "phone 1")[0] == NAME_POINTS


def test_colour_only_is_what_is_left_when_it_is_plain_words_and_no_model_word():
    def left_over(*words):
        return Candidate(device(), 3.0, list(words), [], [], VOCABULARY)

    assert left_over().colour_only and left_over("frozen", "white").colour_only
    assert not left_over("pro").colour_only  # a model word
    assert not left_over("frozen", "2").colour_only  # a model number
    assert not left_over("80w").colour_only

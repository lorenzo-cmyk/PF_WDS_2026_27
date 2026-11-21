"""Deciding what a product is: match, ambiguous or unmatched (match.py)."""

# pylint: disable=missing-function-docstring  # the test names say what they check

from src.matching.match import Matcher
from src.matching.score import Candidate, Fact
from tests.matching.fixtures import device, product

HARDWARE = {"chipset": frozenset({"beta", "2"})}


def matcher(*devices, products=None):
    return Matcher(list(devices), products or [product()])


def test_a_product_that_is_the_phone_is_a_high_confidence_match():
    phones = [device(1, "Acme Phone 1"), device(2, "Acme Phone 2")]
    found = matcher(*phones).decide(product("Acme Phone 1 256GB"))
    assert found.status == "matched" and found.confidence == "high"
    assert found.best.device.gsmarena_id == 1
    unknown_colour = matcher(*phones).decide(product("Acme Phone 1 Zorp"))
    assert unknown_colour.best.left_over == ["zorp"] and unknown_colour.confidence == "medium"


def test_the_pro_does_not_become_the_base_model():
    phones = [
        device(1, "Acme Phone 1"),
        device(2, "Acme Phone 1 Pro", battery_mah=6000, chipset=frozenset({"beta", "2"})),
    ]
    pro = product("Acme Phone 1 Pro", battery_mah=6000, chipset="Beta 2")
    assert matcher(*phones, products=[pro]).decide(pro).best.device.gsmarena_id == 2
    base = product("Acme Phone 1 Pro")  # called Pro, but with the base model's hardware
    found = matcher(*phones, products=[base]).decide(base)
    assert found.status == "matched" and found.best.device.gsmarena_id == 1  # the facts say so
    assert found.confidence == "medium"  # ... but 'Pro' is left over: a person may look


def test_another_model_number_is_never_a_match_but_stays_in_the_review():
    found = matcher(device(1, "Acme Phone 60")).decide(product("Acme Phone 70"))
    assert found.status == "unmatched"  # the same hardware, but 60 is not 70
    assert found.others[0].device.gsmarena_id == 1  # ... and it is the closest, for a person


def test_a_renamed_phone_is_found_by_its_facts():
    found = matcher(device(1, "Acme Phone 1 Air")).decide(product("Acme Phone Air"))
    assert found.status == "matched" and found.best.device.gsmarena_id == 1
    assert found.confidence == "medium"  # the name is not the whole name: 'one' is missing


def test_two_equal_phones_are_ambiguous():
    found = matcher(device(1, "Acme Phone 1"), device(2, "Acme Phone 1 Plus", year=2025)).decide(
        product("Acme Phone 1 Plus Black")
    )
    assert found.best.device.gsmarena_id == 2  # the exact name wins
    twin = matcher(device(1, "Acme Zed"), device(2, "Acme Zed")).decide(product("Acme Zed"))
    assert twin.status == "matched"  # the same name is one model
    tied = matcher(device(1, "Acme Zed One"), device(2, "Acme Zed Two")).decide(product("Acme Zed"))
    assert tied.status == "ambiguous" and tied.margin == 0 and len(tied.others) == 1


def test_regional_versions_are_one_model_and_the_plain_one_wins():
    phones = [device(1, "Acme Phone 1", region="china"), device(2, "Acme Phone 1")]
    found = matcher(*phones).decide(product("Acme Phone 1"))
    assert found.status == "matched" and found.best.device.gsmarena_id == 2
    assert not found.others  # one model, not two phones
    china = product("Acme Phone 1", market="China-Version")
    assert matcher(*phones).decide(china).best.device.gsmarena_id == 1


def test_a_year_early_does_not_make_the_regional_version_win():
    phones = [
        device(1, "Acme Phone 1", region="china", year=2023),
        device(2, "Acme Phone 1", year=2024),
    ]
    found = matcher(*phones).decide(product("Acme Phone 1", year=2023))
    assert found.status == "matched" and found.best.device.gsmarena_id == 2


def test_a_name_written_with_other_spaces_is_still_a_candidate():
    phones = [device(1, "Acme Fort 1"), device(2, "Acme Fort 5")]
    found = matcher(*phones).decide(product("Acme Fort1 256GB Black"))
    assert found.status == "matched" and found.best.device.gsmarena_id == 1
    reverse = matcher(device(1, "Acme Color8")).decide(product("Acme Color 8"))
    assert reverse.status == "matched" and reverse.best.device.gsmarena_id == 1


def test_the_version_sold_in_italy_wins_over_an_unmarked_one():
    phones = [
        device(1, "Acme Phone 1"),
        device(2, "Acme Phone 1", region="global"),
        device(3, "Acme Phone 1", region="china"),
    ]
    found = matcher(*phones).decide(product("Acme Phone 1"))
    assert found.status == "matched" and found.best.device.gsmarena_id == 2
    assert not found.others
    # not at a clearly worse score: a Global version whose display is another one's loses
    worse = [device(1, "Acme Phone 1"), device(2, "Acme Phone 1", region="global", inches=9.0)]
    assert matcher(*worse).decide(product("Acme Phone 1")).best.device.gsmarena_id == 1
    # and not when the product says its market
    china = product("Acme Phone 1", market="China-Version")
    assert matcher(*phones).decide(china).best.device.gsmarena_id == 3


def test_a_brand_the_two_sites_name_differently_is_found_by_its_alias():
    cat = device(1, "Cat S75", brand="Cat")
    found = Matcher([cat], [product("Caterpillar S75", brand="Caterpillar")]).decide(
        product("Caterpillar S75", brand="Caterpillar")
    )
    assert found.status == "matched" and found.best.device.gsmarena_id == 1


def test_a_brand_with_no_phones_has_no_candidates():
    found = matcher(device(1, "Acme Phone 1")).decide(product("Other Thing 1", brand="Other"))
    assert found.status == "unmatched" and found.best is None and not found.others


def test_brand_words_meet_across_the_two_sites():
    phone = device(1, "ZTE nubia Flip 2", brand="ZTE")
    found = matcher(phone, products=[product("nubia Flip 2", brand="nubia")]).decide(
        product("nubia Flip 2", brand="nubia")
    )
    assert found.status == "matched" and found.best.device.gsmarena_id == 1


def test_a_low_score_is_unmatched_with_what_came_closest():
    phone = device(1, "Acme Phone 1", inches=9.0, battery_mah=9000, chipset=frozenset({"zz"}))
    found = matcher(phone).decide(product("Acme Phone 1"))
    assert found.status == "unmatched" and found.best is None
    assert found.others and found.others[0].device.gsmarena_id == 1


def test_score_one_scores_a_given_phone():
    chosen = device(5, "Acme Phone 1")
    scored = matcher(chosen).score_one(product("Acme Phone 1 Black"), chosen)
    assert scored.device.gsmarena_id == 5 and scored.score > 8


def test_the_phone_with_the_products_name_wins_over_a_look_alike_with_better_facts():
    reno_f = device(1, "Acme Reno F", camera_mp=108, year=2015)  # a few small facts are off
    reno_fs = device(2, "Acme Reno FS")  # ... and this one's are all right
    target = product("Acme Reno F")
    found = matcher(reno_f, reno_fs, products=[target]).decide(target)
    assert found.status == "matched" and found.best.device.gsmarena_id == 1
    assert found.margin < 0 and found.confidence == "medium"


def test_a_name_that_is_the_phones_with_a_colour_after_it_still_wins():
    phones = [device(1, "Acme Phone 1"), device(2, "Acme Phone 1 Pro", inches=6.5)]
    found = matcher(*phones).decide(product("Acme Phone 1 Frozen White"))
    assert found.status == "matched" and found.best.device.gsmarena_id == 1
    assert found.best.left_over == ["frozen", "white"] and found.confidence == "medium"


def test_the_name_wins_only_when_the_hardware_does_not_contradict_it():
    wrong = device(1, "Acme Phone 1", inches=9.0, battery_mah=9000, chipset=frozenset({"zz"}))
    other = device(2, "Acme Phone 2", inches=9.0, battery_mah=9000, chipset=frozenset({"zz"}))
    found = matcher(wrong, other).decide(product("Acme Phone 1"))
    assert found.status != "matched"


def test_two_phones_with_the_products_name_are_a_close_call_not_a_pick():
    # a 4G and a 5G phone with the same name and the same facts: the name cannot choose
    found = matcher(device(1, "Acme Phone 1"), device(2, "Acme Phone 1 5G")).decide(
        product("Acme Phone 1 256GB")
    )
    assert found.status == "ambiguous" and found.margin == 0


def test_what_is_sold_with_a_phone_is_not_part_of_its_name():
    found = matcher(device(1, "Acme Phone 1")).decide(
        product("Acme Phone 1 Black + Charger + Headphones")
    )
    assert found.status == "matched" and found.best.device.gsmarena_id == 1
    assert "charger" not in found.best.left_over


def test_a_phone_far_ahead_of_all_others_wins_even_with_little_to_compare():
    clean = Candidate(device(), 3.0, [], [], [Fact("year", None, 2025, True)])
    assert clean.score == 4.0
    assert Matcher._accepted(clean, 5.0)  # pylint: disable=protected-access
    assert not Matcher._accepted(clean, 2.0)  # pylint: disable=protected-access
    assert not Matcher._accepted(clean, None)  # pylint: disable=protected-access
    stray = Candidate(device(), 3.0, ["zorp"], [], [Fact("year", None, 2025, True)])
    assert not Matcher._accepted(stray, 5.0)  # pylint: disable=protected-access

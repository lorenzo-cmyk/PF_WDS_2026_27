"""The decision: matched, ambiguous or unmatched (match.py)."""

# pylint: disable=missing-function-docstring  # the test names say what they check

from src.matching import match
from src.matching.match import Matcher
from .fixtures import notebook, product

E14 = notebook(100, "Lenovo ThinkPad E14 G6")
E14_COPY = notebook(101, "Lenovo ThinkPad E14 G6", date="2024-02-01")  # a second review of it
E14_G5 = notebook(102, "Lenovo ThinkPad E14 G5")
YOGA = notebook(103, "Lenovo Yoga Slim 7 14 G9", cpu="Meteor Lake-U Ultra 7 155U")


def decide(prod, *pool):
    return Matcher(list(pool), [prod]).decide(prod)


def test_a_clear_winner_is_a_match_with_a_confidence():
    decision = decide(product(name="Lenovo ThinkPad E14 G6 21M3002BGE"), E14, E14_G5, YOGA)
    assert decision.status == "matched" and decision.best.notebook.nbc_id == 100
    assert decision.margin is None  # an older generation and another line are not rivals
    assert decision.confidence == "high"


def test_the_whole_name_everything_agreeing_and_a_far_second_is_high_confidence():
    prod = product(name="Lenovo ThinkPad E14 G6 21M3002BGE", graphics=None)
    coded = notebook(100, "Lenovo ThinkPad E14 G6 21M3002BGE")
    decision = decide(prod, coded, E14_G5)
    assert decision.status == "matched" and decision.confidence == "high"


def test_a_word_of_the_entry_that_the_product_lacks_keeps_a_match_at_medium():
    prod = product(name="Lenovo V15 G4 83GW00A4GE", processor=None)
    decision = decide(
        prod, notebook(5, "Lenovo V15 G4 IRU", cpu=None), notebook(6, "Lenovo V15 G5")
    )
    assert decision.status == "matched" and decision.best.missing == ["iru"]
    assert decision.confidence == "medium"


def test_a_second_review_of_the_same_model_is_not_a_rival():
    decision = decide(product(), E14, E14_COPY, E14_G5)
    assert decision.status == "matched"
    assert {c.notebook.nbc_id for c in decision.others} >= {101}
    assert decision.best.notebook.nbc_id == 100  # of two equal ones the newer is the pick


def test_two_different_models_close_together_are_ambiguous():
    first = notebook(1, "Lenovo ThinkPad E14 G6 IAX")
    second = notebook(2, "Lenovo ThinkPad E14 G6 IML")  # two Intel platforms: only a person knows
    decision = decide(product(name="Lenovo ThinkPad E14 G6"), first, second)
    assert decision.status == "ambiguous" and decision.margin < match.MARGIN
    assert len(decision.others) >= 1 and decision.confidence is None


def test_an_ambiguous_product_is_offered_the_other_model_before_a_copy_of_the_best():
    first = notebook(1, "Lenovo ThinkPad E14 G6 IAX")
    copy = notebook(3, "Lenovo ThinkPad E14 G6 IAX, i5")  # a second review of the first
    other = notebook(2, "Lenovo ThinkPad E14 G6 IML")
    decision = decide(product(name="Lenovo ThinkPad E14 G6"), first, copy, other)
    assert decision.status == "ambiguous"
    assert decision.others[0].notebook.nbc_id == 2  # the one a person has to choose it from


def test_a_good_score_with_a_poor_name_is_not_a_match():
    """The facts choose between names; they do not make one: every fact of a Legion agrees with a
    Yoga (screen, processor, weight), and the name has a word that is the other's."""
    fillers = [notebook(10 + i, f"Lenovo Legion {i + 1}") for i in range(4)]
    fillers += [notebook(20 + i, f"Lenovo Yoga {i + 1}") for i in range(4)]
    prod = product(name="Lenovo Legion Slim 5 16", inches=16, weight=1.9)
    yoga = notebook(7, "Lenovo Yoga Slim 5 16", inches=16.0, weight_kg=1.9)
    matcher = Matcher([yoga, *fillers], [prod])
    candidate = matcher.score_one(prod, yoga)
    assert candidate.name_points < match.NAME_MATCH
    # 'Legion' and 'Yoga' are two lines, which is a hard conflict, not a cost the facts outweigh
    assert [f.name for f in candidate.hard_conflicts] == ["line"]
    assert matcher.decide(prod).status != "matched"


def test_nothing_of_the_brand_or_nothing_that_fits_is_unmatched():
    nothing = decide(product(name="Medion Akoya E14", brand="Medion"), E14)
    assert nothing.status == "unmatched" and not nothing.others
    different = decide(product(name="Lenovo IdeaPad Gaming 3 16"), YOGA)
    assert different.status == "unmatched"


def test_the_manufacturers_of_one_brand_are_the_entries_under_any_of_its_headings():
    giga = notebook(1, "Gigabyte G5 KF", "Gigabyte")
    aorus = notebook(2, "Aorus 15 XE5", "Aorus")
    matcher = Matcher([giga, aorus], [product(name="GigaByte G5 KF", brand="GigaByte")])
    assert {n.nbc_id for n in matcher.pool_of(product(brand="GigaByte"))} == {1, 2}
    assert [n.nbc_id for n in matcher.pool_of(product(brand="Lenovo"))] == []


def test_score_one_scores_a_given_entry_even_when_it_is_not_the_best():
    matcher = Matcher([E14, E14_G5], [product()])
    assert matcher.score_one(product(), E14_G5).score < matcher.score_one(product(), E14).score


def test_the_vocabulary_is_the_words_that_name_many_models():
    pool = [notebook(i, f"Lenovo Legion {i} G6") for i in range(1, 6)] + [
        notebook(9, "Lenovo Rare G6")
    ]
    matcher = Matcher(pool, [product()])
    assert "legion" in matcher.vocabulary and "rare" not in matcher.vocabulary


def test_an_entry_that_is_another_model_is_never_offered():
    """Whatever else fits: a different generation, and AMD's platform for an Intel product."""
    prod = product(name="Lenovo V15 G4 83GW00A4GE", processor="Intel Core i5-12500H")
    amd = notebook(5, "Lenovo V15 G4 AMN", cpu="Ryzen 5 7520U")
    intel = notebook(6, "Lenovo V15 G4 IRU", cpu="Raptor Lake-U i5-1335U")
    decision = decide(prod, amd, intel)
    assert decision.status == "matched" and decision.best.notebook.nbc_id == 6
    assert not decision.others  # the AMD one is not a candidate at all
    assert decide(prod, amd).status == "unmatched"  # and is listed for a person, not offered


def test_entries_that_differ_only_in_their_configuration_are_one_model():
    plain = notebook(1, "Asus Zenbook S 14 UX5406", "Asus")
    coded = notebook(2, "Asus Zenbook S 14 UX5406 Core Ultra 9", "Asus")
    other = notebook(3, "Asus Zenbook S 16 UM5606", "Asus")
    matcher = Matcher(
        [plain, coded, other], [product(name="ASUS Zenbook S14 OLED UX5406", brand="Asus")]
    )
    decision = matcher.decide(product(name="ASUS Zenbook S14 OLED UX5406", brand="Asus"))
    ranked = matcher.candidates(product(name="ASUS Zenbook S14 OLED UX5406", brand="Asus"))
    by_id = {c.notebook.nbc_id: c for c in ranked}
    assert matcher.same_model(by_id[1], by_id[2]) and not matcher.same_model(by_id[1], by_id[3])
    assert decision.status == "matched"  # the second review does not make it a close call


def test_an_exact_name_is_a_match_even_when_the_processor_is_another_one():
    """Notebookcheck reviewed another configuration of the Latitude 5550: still that notebook."""
    prod = product(
        name="Dell Latitude 5550 YH62F",
        brand="Dell",
        processor="Intel Core Ultra 5 125U",
        inches=15.6,
    )
    nb = notebook(8, "Dell Latitude 5550", "Dell", inches=15.6, cpu="Meteor Lake-H Ultra 7 155H")
    decision = decide(prod, nb)
    assert decision.status == "matched" and decision.confidence == "medium"
    assert match.exact(decision.best)


def test_a_single_word_name_that_is_the_whole_entry_is_a_match():
    decision = decide(
        product(name="Medion E15443 30037189", brand="Medion"),
        notebook(9, "Medion E15443", "Medion"),
    )
    assert decision.status == "matched"


def test_a_product_with_a_hard_conflict_everywhere_is_unmatched_with_its_candidates_kept():
    prod = product(name="Apple MacBook Pro 14 M6 2026", brand="Apple", processor="Apple M6")
    nb = notebook(4, "Apple MacBook Pro 14 2026 M5 Pro", "Apple", cpu="M5 M5 Pro", inches=14.2)
    decision = decide(prod, nb)
    assert decision.status == "unmatched" and decision.best is None
    assert [c.notebook.nbc_id for c in decision.others] == [4]  # kept, for the review list


def test_a_family_entry_and_a_model_of_it_are_one_model():
    family = notebook(1, "Asus Vivobook S 14 OLED S5406", "Asus")
    model = notebook(2, "Asus Vivobook S 14 OLED S5406SA, Ultra 7 256V", "Asus")
    prod = product(name="ASUS Vivobook S 14 OLED S5406SA-QD227W", brand="Asus")
    matcher = Matcher([family, model], [prod])
    ranked = {c.notebook.nbc_id: c for c in matcher.candidates(prod)}
    assert matcher.same_model(ranked[1], ranked[2])
    assert matcher.decide(prod).status == "matched"


def test_exact_allows_a_code_or_a_platform_of_the_entry_but_not_a_word_or_a_left_over():
    base = notebook(1, "Lenovo V15 G4 IRU")  # 'iru' is a platform
    candidate = Matcher([base], [product(name="Lenovo V15 G4 83A100KEIX")]).candidates(
        product(name="Lenovo V15 G4 83A100KEIX")
    )[0]
    assert candidate.missing == ["iru"] and match.exact(candidate)
    worded = Matcher([notebook(2, "Lenovo V15 G4 Gaming")], [product()]).candidates(
        product(name="Lenovo V15 G4")
    )[0]
    assert worded.missing == ["gaming"] and not match.exact(worded)


def test_an_entry_with_a_much_worse_name_is_no_rival_however_well_its_facts_fit():
    """A ThinkBook 14 with the same chip and weight is not a close call for a ThinkPad E14."""
    prod = product(name="Lenovo ThinkPad E14 G7 21Y6000FGE", processor="Intel Core Ultra 5 125U")
    pad = notebook(1, "Lenovo ThinkPad E14 G7", cpu="Meteor Lake-U Ultra 5 125U")
    book = notebook(
        2, "Lenovo ThinkBook 14 G7 IML", cpu="Meteor Lake-U Ultra 5 125U", weight_kg=1.4
    )
    matcher = Matcher([pad, book], [prod])
    ranked = {c.notebook.nbc_id: c for c in matcher.candidates(prod)}
    assert ranked[2].name_quality < ranked[1].name_quality - match.RIVAL_NAME_GAP
    decision = matcher.decide(prod)
    assert decision.status == "matched" and decision.margin is None


# --- platform words are other hardware; lines of a family are other models ----------------------


def lenovo(nbc_id, name, **kwargs):
    return notebook(nbc_id, name, cpu=None, weight_kg=None, **kwargs)


def test_config_words_do_not_include_the_platform_with_the_screen_size():
    for word in ("16ahp9", "15irx10", "14q8x9", "15abr8", "iru", "amn"):
        assert not match.config_word(word)
    for word in ("83dk006bge", "21m3002kge", "2025", "16gb", "i7", "ultra"):
        assert match.config_word(word)  # an order code, a year, a size, a chip


def test_two_platforms_of_one_lenovo_model_are_rivals_and_the_product_is_ambiguous():
    first = lenovo(1, "Lenovo IdeaPad Slim 3 15ABR8", inches=15.6)
    second = lenovo(2, "Lenovo IdeaPad Slim 3 15IRH10", inches=15.6, date="2026-03-01")
    prod = product(name="Lenovo IdeaPad Slim 3 15 (2023)", processor=None, inches=15.6, weight=None)
    matcher = Matcher([first, second], [prod])
    ranked = matcher.candidates(prod)
    assert not matcher.same_model(ranked[0], ranked[1])
    decision = matcher.decide(prod)
    assert (
        decision.status == "ambiguous" and decision.margin == 0
    )  # not the newest, not the lowest id
    assert {c.notebook.nbc_id for c in [decision.best, *decision.others]} == {1, 2}


def test_the_screen_size_of_the_product_picks_between_the_platforms():
    fourteen = lenovo(1, "Lenovo Yoga 7 14APH9", inches=14.0)
    sixteen = lenovo(2, "Lenovo Yoga 7 16AHP9", inches=14.0)  # Notebookcheck lists 14" for it
    prod = product(name="Lenovo Yoga 7 14 83DK006BGE", processor=None, inches=14, weight=None)
    decision = decide(prod, sixteen, fourteen)
    assert decision.status == "matched" and decision.best.notebook.nbc_id == 1
    assert decision.margin is None  # the 16" one is not even offered: its size says another model
    only = decide(prod, sixteen)
    assert only.status == "unmatched"


def test_a_second_review_of_the_same_platform_is_still_not_a_rival():
    old = lenovo(1, "Lenovo LOQ 15IRX10", inches=15.6)
    again = lenovo(2, "Lenovo LOQ 15IRX10 83JE0005FR", inches=15.6, date="2026-06-01")
    prod = product(name="Lenovo LOQ 15IRX10", processor=None, inches=15.6, weight=None)
    matcher = Matcher([old, again], [prod])
    ranked = matcher.candidates(prod)
    assert matcher.same_model(ranked[0], ranked[1])  # an order code is configuration
    assert matcher.decide(prod).status == "matched"


def test_the_pro_of_a_ryzen_pro_does_not_make_the_consumer_laptop_the_match():
    consumer = notebook(1, "Dell 16 Plus", "Dell", inches=16.0, cpu=None, weight_kg=None)
    business = notebook(
        2, "Dell Pro 16 Plus PB16250", "Dell", inches=16.0, cpu=None, weight_kg=None
    )
    other = [notebook(10 + i, f"Dell Pro {i + 14} Max", "Dell", inches=14.0 + i) for i in range(4)]
    prod = product(
        name="Dell Pro 16 Plus BTO601_PB16255_EMEA",
        brand="Dell",
        processor="AMD Ryzen 5 230 Pro",
        inches=16,
        weight=None,
    )
    decision = decide(prod, consumer, business, *other)
    assert decision.status == "matched" and decision.best.notebook.nbc_id == 2  # 16255 ~ 16250
    assert decide(prod, consumer, *other).status != "matched"


def test_zbook_fury_is_not_the_zbook_x_and_thin_is_not_katana():
    entries = [
        notebook(1, "HP ZBook X G1i 16", "HP", inches=16.0, cpu=None),
        notebook(2, "HP ZBook Fury G1i 18", "HP", inches=18.0, cpu=None),
        notebook(3, "HP ZBook Fury G1a 16", "HP", inches=16.0, cpu=None),
        notebook(4, "HP ZBook Fury 16 G11", "HP", inches=16.0, cpu=None),
        *[notebook(40 + i, f"HP ZBook Fury {i} G11", "HP", cpu=None) for i in range(3)],
    ]  # 'fury' names models in the library: it is a line word
    fury = product(name="HP ZBook Fury G1i 16", brand="HP", processor=None, inches=16, weight=None)
    assert decide(fury, *entries).status == "unmatched"  # no Fury G1i 16 on Notebookcheck
    msi = [
        notebook(10, "MSI Katana 15 B12VEK", "MSI", inches=15.6, cpu=None),
        notebook(11, "MSI Thin 15 B12VE", "MSI", inches=15.6, cpu=None),
        *[notebook(20 + i, f"MSI Katana {i + 15} B13V", "MSI", cpu=None) for i in range(4)],
        *[notebook(30 + i, f"MSI Thin {i + 15} B13V", "MSI", cpu=None) for i in range(4)],
    ]
    thin = product(name="MSI Thin 15 B12V", brand="MSI", processor=None, inches=15.6, weight=None)
    decision = decide(thin, *msi)
    assert decision.status == "matched" and decision.best.notebook.nbc_id == 11  # b12v ~ b12ve

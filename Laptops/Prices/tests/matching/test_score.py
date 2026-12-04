"""How well an entry fits a product: the name, then the facts (score.py)."""

# pylint: disable=missing-function-docstring  # the test names say what they check

import pytest

from src.matching import score
from src.matching.names import tokens
from .fixtures import notebook, product

BRANDS = frozenset({"lenovo", "hp", "asus", "apple", "acer", "dell"})
VOCABULARY = frozenset({"thinkpad", "thinkbook", "yoga", "slim", "elitebook", "probook", "legion"})


def fit(prod, nb, vocabulary=VOCABULARY):
    return score.score_candidate(
        score.words_of(prod["name"], BRANDS),
        score.own_words(prod),
        prod,
        nb,
        score.words_of(nb.name, BRANDS),
        vocabulary,
    )


def facts_of(candidate):
    return {f.name: f.agrees for f in candidate.facts}


def test_the_same_model_scores_well_and_a_retail_code_makes_it_better():
    plain = fit(product(), notebook())
    assert not (plain.missing or plain.left_over or plain.code)
    assert plain.name_points == 3.0  # thinkpad, e14, g6
    coded = fit(product(), notebook(name="Lenovo ThinkPad E14 G6 21M3002BGE"))
    assert coded.code == ["21m3002bge"]
    assert coded.score >= plain.score + score.CODE_POINTS  # and the code is a word that was found


def test_the_facts_of_a_notebook_that_is_the_same_model():
    facts = facts_of(fit(product(), notebook()))
    assert facts == {"inches": True, "cpu": True, "weight": True, "generation": True, "model": True}


def test_another_generation_is_a_conflict_that_outweighs_the_rest():
    wrong = fit(product(), notebook(name="Lenovo ThinkPad E14 G5"))
    assert facts_of(wrong)["generation"] is False
    assert wrong.missing == ["g5"] and wrong.left_over == ["g6"]
    assert wrong.score < fit(product(), notebook()).score - 4


@pytest.mark.parametrize(
    "ours, theirs",
    [
        ("HP ProBook 4 G1i 16", "HP ProBook 4 G1a 16"),  # HP writes the platform after the number
        ("Lenovo ThinkPad L14 G7", "Lenovo ThinkPad T14 G7"),
        ("Apple MacBook Pro 14 M6", "Apple MacBook Pro 14 M5"),
        ("Microsoft Surface Laptop 6", "Microsoft Surface Laptop 7"),
    ],
)
def test_two_models_that_differ_in_a_short_word_conflict(ours, theirs):
    brand = ours.split()[0]
    brands = BRANDS | {"microsoft"}
    prod = product(name=ours, brand=brand, processor=None, inches=None, weight=None)
    nb = notebook(name=theirs, manufacturer=brand, cpu=None, inches=None, weight_kg=None)
    candidate = score.score_candidate(
        score.words_of(ours, brands),
        score.own_words(prod),
        prod,
        nb,
        score.words_of(theirs, brands),
        VOCABULARY,
    )
    assert any(not f.agrees and f.name in ("model", "generation") for f in candidate.facts)


def test_a_product_line_that_differs_is_a_conflict_even_with_a_number_stuck_to_it():
    """'EliteBook 6' and 'ProBook 4' are tokens 'elitebook6' and 'probook4'."""
    ours = product(name="HP EliteBook 6 G1i 16", brand="HP", processor=None, inches=16, weight=None)
    theirs = notebook(
        name="HP ProBook 4 G1i 16", manufacturer="HP", cpu=None, inches=16.0, weight_kg=None
    )
    candidate = fit(ours, theirs)
    assert candidate.left_over == ["elitebook6"] and candidate.missing == ["probook4"]
    assert facts_of(candidate)["model"] is False and candidate.name_points < 1.5


def test_a_screen_size_that_differs_is_a_conflict_a_rounded_one_is_not():
    assert facts_of(fit(product(inches=13), notebook(inches=13.3)))["inches"] is True
    assert facts_of(fit(product(inches=14), notebook(inches=16.0)))["inches"] is False


@pytest.mark.parametrize(
    "mine, theirs, agrees",
    [(1.4, 1.5, True), (1.4, 1.9, False), (1.4, 1.6, None)],  # in between: neither
)
def test_weight_agrees_conflicts_or_is_not_counted(mine, theirs, agrees):
    facts = facts_of(fit(product(weight=mine), notebook(weight_kg=theirs)))
    assert facts.get("weight") is agrees


def test_a_processor_the_notebook_does_not_have_is_a_soft_conflict():
    candidate = fit(product(processor="Intel Core Ultra 5 125H"), notebook())
    assert facts_of(candidate)["cpu"] is False
    assert score.POINTS["cpu"][1] > score.POINTS["inches"][1]  # milder than a screen size


@pytest.mark.parametrize(
    "ours, theirs, agrees",
    [
        ("Intel Core i7-13620H", "Raptor Lake-H i7-13620H", True),
        ("Intel Core i5-13420H", "Raptor Lake-H i7-13620H", False),  # 'i7' is in too many to count
        ("AMD Ryzen 7 7840HS", "Phoenix (Zen 4) R7 7840HS", True),
        ("AMD Ryzen AI 7 350", "Strix / Gorgon Point Ryzen AI 7 350", True),
        ("Intel Core Ultra 7 155H", "Meteor Lake-H Ultra 7 155H", True),
        ("Apple M5", "M5 M5", True),
        ("Apple M6", "M5 M5 Pro", False),
        ("Apple M5 Pro", "M5 M5 Max", False),  # both name a variant: it must be the same
        ("Apple M5", "M5 M5 Max", False),  # the plain M5 is not the Max
        ("Apple M5", "M5 M5", True),
        ("NVIDIA GeForce RTX 5070 Ti", "GeForce RTX 5070 Ti Laptop", True),
        ("NVIDIA GeForce RTX 5070", "GeForce RTX 5060 Laptop", False),
    ],
)
def test_chip_fact(ours, theirs, agrees):
    assert score.chip_fact("cpu", ours, theirs).agrees is agrees


def test_a_graphics_chip_with_a_variant_is_another_chip():
    assert (
        score.chip_fact("gpu", "NVIDIA GeForce RTX 5070", "GeForce RTX 5070 Ti Laptop").agrees
        is False
    )
    assert (
        score.chip_fact("gpu", "NVIDIA GeForce RTX 5070 Ti", "GeForce RTX 5070 Laptop").agrees
        is False
    )
    assert (
        score.chip_fact("gpu", "NVIDIA GeForce RTX 5070 Ti", "GeForce RTX 5070 Ti Laptop").agrees
        is True
    )


@pytest.mark.parametrize(
    "ours, theirs", [("Intel Graphics", "Arc 140V"), (None, "Arc 140V"), ("RTX 5070", None)]
)
def test_a_chip_that_one_side_does_not_name_is_not_compared(ours, theirs):
    assert score.chip_fact("gpu", ours, theirs) is None


def test_what_the_specs_account_for_is_not_a_left_over_word():
    prod = product(
        name="Lenovo ThinkPad E14 G6 16GB 512GB SSD Core Ultra 7 155U 2025",
        graphics="Intel Arc 140V",
    )
    candidate = fit(prod, notebook())
    assert not candidate.left_over


def test_a_year_a_platform_word_and_a_memory_size_cost_nothing_when_the_entry_has_them():
    nb = notebook(name="Lenovo ThinkPad E14 G6 Intel 2025 256 GB")
    candidate = fit(product(), nb)
    assert not candidate.missing


def test_an_order_code_or_a_platform_code_the_product_lacks_costs_little():
    cheap = fit(product(), notebook(name="Lenovo ThinkPad E14 G6 15amn7"))
    dear = fit(product(), notebook(name="Lenovo ThinkPad E14 G6 slim"))
    assert cheap.name_points > dear.name_points and cheap.missing == ["15amn7"]


def test_the_years_of_two_names_must_agree():
    ours = product(
        name="Apple MacBook Air 13 2024", brand="Apple", processor=None, inches=None, weight=None
    )
    agree = facts_of(
        fit(
            ours,
            notebook(
                name="Apple MacBook Air 13 2024",
                manufacturer="Apple",
                cpu=None,
                inches=None,
                weight_kg=None,
            ),
        )
    )
    assert agree["year"] is True
    differ = facts_of(
        fit(
            ours,
            notebook(
                name="Apple MacBook Air 13 2025",
                manufacturer="Apple",
                cpu=None,
                inches=None,
                weight_kg=None,
            ),
        )
    )
    assert differ["year"] is False


def test_size_words_and_the_words_of_a_name():
    assert score.size_words({"amount": 16, "unit": "GB"}) == ["16gb", "16", "gb"]
    assert not score.size_words(None)
    assert score.words_of("Lenovo ThinkPad E14 + Bag", frozenset({"lenovo"})) == ["thinkpad", "e14"]
    assert tokens("x") == ["x"]  # the helpers share names.tokens


def test_weights_of_words():
    assert score.weight("g6") == 1.0 and score.weight("yoga", VOCABULARY) == 1.0
    assert score.weight("yoga") == 0.5


def test_codes_that_are_the_start_of_one_another_are_the_same_word():
    ours = product(
        name="ASUS ROG Zephyrus G16 GU605 2025",
        brand="Asus",
        processor=None,
        inches=16,
        weight=None,
    )
    theirs = notebook(
        1, "Asus ROG Zephyrus G16 GU605CW", "Asus", cpu=None, inches=16.0, weight_kg=None
    )
    brands = BRANDS | {"asus"}
    candidate = score.score_candidate(
        score.words_of(ours["name"], brands), score.own_words(ours), ours, theirs,
        score.words_of(theirs.name, brands), VOCABULARY,
    )  # fmt: skip
    assert not candidate.missing and not candidate.left_over
    assert candidate.code == ["gu605cw"] and candidate.code_points == score.CODE_POINTS / 2
    assert candidate.name_quality == candidate.name_points + candidate.code_points


def test_align_codes_wants_digits_letters_and_four_characters():
    assert score.align_codes({"gu605"}, {"gu605cw"})[2] == ["gu605cw"]
    assert not score.align_codes({"g16"}, {"g165x"})[2]  # too short
    assert not score.align_codes({"1234"}, {"12345"})[2]  # no letters
    assert not score.align_codes({"phn16"}, {"phn16s"})[2]  # one letter more is another model


@pytest.mark.parametrize(
    "words, brand, vendor",
    [
        ({"15irx10"}, "lenovo", "intel"),
        ({"14akp10"}, "lenovo", "amd"),
        ({"14q8x9"}, "lenovo", "qualcomm"),
        ({"v15", "g4", "amn"}, "lenovo", "amd"),
        ({"g4", "iru"}, "lenovo", "intel"),
        ({"g1a"}, "hp", "amd"),
        ({"g1i"}, "hp", "intel"),
        ({"g1q"}, "hp", "qualcomm"),
        ({"air", "qhd", "ips"}, "lenovo", None),  # words that only look like a platform
        ({"amn"}, "dell", None),  # bare codes are Lenovo's
        ({"g6"}, "hp", None),
    ],
)
def test_the_platform_in_a_name_says_whose_chip_it_is(words, brand, vendor):
    assert score.platform_vendor(words, brand) == vendor


def test_a_platform_code_ends_with_its_generation():
    assert score.derived_generations({"15irx10", "legion5"}, "lenovo") == {"g10"}
    assert score.derived_generations({"14ahp9"}, "hp") == {"g9"}
    assert score.derived_generations({"15alc05"}, "lenovo") == {"g5"}
    assert score.derived_generations({"arp9"}, "lenovo") == {"g9"}
    assert not score.derived_generations({"arp9"}, "asus")  # bare codes are Lenovo's
    assert not score.derived_generations({"loq15", "yoga7"}, "lenovo")


def test_the_generation_of_a_platform_code_is_compared_with_the_gen_in_the_other_name():
    ours = product(name="Lenovo IdeaPad 5 16 Gen 10", processor=None, inches=16, weight=None)
    same = notebook(1, "Lenovo IdeaPad 5 16IAH10", cpu=None, inches=16.0, weight_kg=None)
    other = notebook(2, "Lenovo IdeaPad 5 16AHP9", cpu=None, inches=16.0, weight_kg=None)
    assert facts_of(fit(ours, same))["generation"] is True
    assert facts_of(fit(ours, other))["generation"] is False


def test_the_vendor_of_the_processor_must_be_the_platforms():
    prod = product(name="Lenovo V15 G4", processor="AMD Ryzen 5 5625U", inches=None, weight=None)
    amd = fit(prod, notebook(1, "Lenovo V15 G4 AMN", cpu=None, inches=None, weight_kg=None))
    intel = fit(prod, notebook(2, "Lenovo V15 G4 IRU", cpu=None, inches=None, weight_kg=None))
    assert facts_of(amd)["vendor"] is True and facts_of(intel)["vendor"] is False
    assert intel.hard_conflicts and not amd.hard_conflicts


def test_two_model_numbers_that_differ_are_a_conflict_a_chip_number_is_not_one():
    ours = product(name="HP ProBook 460 G11", brand="HP", processor=None, inches=None, weight=None)
    other = notebook(1, "HP ProBook 465 G11", "HP", cpu=None, inches=None, weight_kg=None)
    assert facts_of(fit(ours, other))["number"] is False
    gpu = notebook(
        2,
        "HP ProBook 460 G11 5070",
        "HP",
        gpu="GeForce RTX 5070",
        cpu=None,
        inches=None,
        weight_kg=None,
    )
    assert (
        "number" not in facts_of(fit(ours, gpu)) or facts_of(fit(ours, gpu))["number"]
    )  # 5070 is the gpu's


def test_a_year_is_not_a_model_number():
    ours = product(
        name="Razer Blade 18 2026", brand="Razer", processor=None, inches=None, weight=None
    )
    other = notebook(1, "Razer Blade 18 2023", "Razer", cpu=None, inches=None, weight_kg=None)
    facts = facts_of(fit(ours, other))
    assert facts["year"] is False and "number" not in facts


def test_the_hard_conflicts_are_the_facts_a_model_does_not_change():
    assert score.HARD == {
        "inches", "generation", "model", "number", "code", "variant", "vendor", "year",
        "line", "platform", "size",
    }  # fmt: skip
    candidate = fit(product(), notebook(inches=16.0, cpu="Raptor Lake-H i7-13620H"))
    assert [f.name for f in candidate.conflicts] == ["inches", "cpu"]
    assert [f.name for f in candidate.hard_conflicts] == ["inches"]  # the processor is soft


def test_pieces_of_an_order_code_and_chips_are_not_model_words():
    for word in ("e14", "t14s", "m5", "laptop7", "slim5", "16p", "v16"):
        assert score.is_model_word(word), word
    for word in (
        "53wx",  # the end of an Acer order code ('TMP216-51-G3-TCO-53WX')
        "rz09",
        "r3w1",
        "ultra9",
        "g6",
        "g1i",
        "05818wn3",
        "16",
        "thinkpad",
        "16gb",
        "32gb",
    ):
        assert not score.is_model_word(word), word


def test_a_word_with_its_number_is_a_model_word_not_a_code():
    from src.matching.names import is_code, is_merged  # pylint: disable=import-outside-toplevel

    for word in ("precision7", "laptop7", "elitebook8", "ideapad3"):
        assert is_merged(word) and not is_code(word), word
    for word in ("a3xwhg", "21m3002kge", "fx608jpr"):
        assert is_code(word) and not is_merged(word), word


def test_a_model_word_the_entry_lacks_is_left_over_even_when_the_word_is_a_stop_word():
    """'Surface Laptop 6' is not 'Surface Laptop 13': 'laptop' is a stop word, 'laptop6' is not."""
    ours = product(
        name="Microsoft Surface Laptop 6 13.5",
        brand="Microsoft",
        processor=None,
        inches=13.5,
        weight=None,
    )
    theirs = notebook(
        1, "Microsoft Surface Laptop 13", "Microsoft", cpu=None, inches=13.0, weight_kg=None
    )
    brands = BRANDS | {"microsoft"}
    candidate = score.score_candidate(
        score.words_of(ours["name"], brands), score.own_words(ours), ours, theirs,
        score.words_of(theirs.name, brands), VOCABULARY,
    )  # fmt: skip
    assert "laptop6" in candidate.left_over and candidate.name_points < 1.5


@pytest.mark.parametrize(
    "ours, theirs, agrees",
    [
        ("ASUS ExpertBook B5 B5605", "Asus ExpertBook B5 B5602CBA", False),
        ("ASUS ExpertBook P3 P3606CCA", "Asus ExpertBook P3 P3605CVA", False),
        ("Acer TravelMate P2 TMP216-51", "Acer TravelMate P2 TMP215-75", False),
        ("HP 15-fd0001nf", "HP 15-fc0000", False),
        (
            "ASUS Zenbook S 14 UX5406SA-PV050W",
            "Asus Zenbook S 14 UX5406",
            True,
        ),  # the model's start
        ("ASUS ROG Zephyrus G16 GU605", "Asus ROG Zephyrus G16 GU605CW", True),
    ],
)
def test_the_model_codes_of_two_names_must_name_one_model(ours, theirs, agrees):
    brand = ours.split()[0]
    brands = BRANDS | {"asus"}
    prod = product(name=ours, brand=brand, processor=None, inches=None, weight=None)
    nb = notebook(1, theirs, brand, cpu=None, inches=None, weight_kg=None)
    candidate = score.score_candidate(
        score.words_of(ours, brands), score.own_words(prod), prod, nb,
        score.words_of(theirs, brands), VOCABULARY,
    )  # fmt: skip
    assert facts_of(candidate)["code"] is agrees


def test_an_order_code_is_not_a_model_code():
    """A Lenovo 21M3002BGE and a 21M3002KGE are two configurations of one model."""
    ours = product(
        name="Lenovo ThinkPad E14 G6 21M3002BGE", processor=None, inches=None, weight=None
    )
    theirs = notebook(1, "Lenovo ThinkPad E14 G6 21M3002KGE", cpu=None, inches=None, weight_kg=None)
    assert "code" not in facts_of(fit(ours, theirs))


def test_intel_or_amd_in_the_entrys_name_says_whose_platform_it_is():
    assert score.platform_vendor({"p14s", "g7", "intel"}, "lenovo") == "intel"
    ours = product(
        name="Lenovo ThinkPad P14s G7", processor="AMD Ryzen AI 7 350", inches=None, weight=None
    )
    intel = notebook(1, "Lenovo ThinkPad P14s G7 (Intel)", cpu=None, inches=None, weight_kg=None)
    assert facts_of(fit(ours, intel))["vendor"] is False


@pytest.mark.parametrize(
    "mine, theirs, agrees",
    [
        ({("p", "416")}, {("tmp", "416")}, True),  # Acer writes TMP for TravelMate P
        ({("pm", "1403")}, {("p", "1403")}, True),
        ({("tuf", "608")}, {("fa", "608")}, True),
        ({("v", "5405")}, {("p", "5405")}, True),
        ({("ak", "1002")}, {("ak", "0000")}, True),  # '...000' writes a whole family
        ({("ah", "1003")}, {("ah", "1000")}, True),
        ({("fb", "3000")}, {("bf", "3042")}, False),  # another family
        ({("b", "5605")}, {("b", "5602")}, False),
        ({("tmp", "216")}, {("tmp", "215")}, False),
        ({("gu", "606")}, {("gu", "606"), ("cp", "605")}, True),  # any pair will do
    ],
)
def test_codes_agree(mine, theirs, agrees):
    assert score.codes_agree(mine, theirs) is agrees


def test_a_sku_of_five_characters_is_not_a_model_word():
    """'mxnw9' is a Dell order code; 'laptop6' is a word with its number."""
    from src.matching.names import is_merged  # pylint: disable=import-outside-toplevel

    assert not is_merged("mxnw9") and not is_merged("slim5") and is_merged("laptop6")
    ours = product(
        name="Dell Precision 7780 MXNW9", brand="Dell", processor=None, inches=17, weight=None
    )
    theirs = notebook(1, "Dell Precision 7780", "Dell", cpu=None, inches=17.0, weight_kg=None)
    brands = BRANDS | {"dell"}
    candidate = score.score_candidate(
        score.words_of(ours["name"], brands), score.own_words(ours), ours, theirs,
        score.words_of(theirs.name, brands), VOCABULARY,
    )  # fmt: skip
    assert not candidate.left_over


def test_the_number_after_the_dash_of_a_code_tells_the_variant_of_the_family():
    assert score.variants("Acer TravelMate P2 TMP215-75-G2-TCO-56WH") == {"215-75"}
    assert score.variants("Acer Aspire Go 16 AG16-71P") == {"16-71"}  # a letter after is no variant
    assert score.variants("Acer Predator Triton 14 PT14-52T-985F") == {"14-52"}
    assert score.variants("Acer Nitro V 16 ANV16-42, i7") == {"16-42"}  # not what follows a comma
    assert score.variants("Lenovo ThinkPad E16 G3-21SSS00F00") == set()
    assert score.variants("HP Pavilion 15-fd0260ns") == set()


def _acer(name: str, code: str):
    ours = product(name=f"Acer {name}", brand="Acer", processor=None, inches=None, weight=None)
    other = notebook(1, f"Acer {code}", "Acer", cpu=None, inches=None, weight_kg=None)
    return {f.name: f.agrees for f in fit(ours, other).facts}


def test_another_variant_of_the_family_is_another_model():
    assert _acer("TravelMate P2 TMP215-75-G2", "TravelMate P2 TMP215-55")["variant"] is False
    assert _acer("Aspire Go 14 AG14-32", "Aspire Go 14 AG14-21P")["variant"] is False


def test_the_letters_round_a_variant_do_not_make_another_one():
    assert _acer("TravelMate P4 (P416-52)", "TravelMate P4 TMP416-52")["variant"] is True
    assert _acer("Aspire Go 16 AG16-71", "Aspire Go 16 AG16-71P")["variant"] is True
    assert "variant" not in _acer("Aspire 3", "Aspire 3 A315-59")  # a name without one says nothing


# --- the platform, the product line, the screen size a platform code carries -----------------


def conflicts_of(candidate):
    return {f.name for f in candidate.hard_conflicts}


@pytest.mark.parametrize(
    "cpu, tokens_",
    [
        ("Raptor Lake-HX i9-14900HX", "intel"),
        ("Meteor Lake-U Ultra 7 155U", "intel"),
        ("Lunar Lake Core Ultra 7 256V", "intel"),
        ("Hawk Point (Zen 4/4c) R7 260", "amd"),
        ("Strix / Gorgon Point Ryzen AI 9 HX PRO 475", "amd"),
        ("Snapdragon X SD X1-26-100", "qualcomm"),
        ("Snapdragon X2 X2E-78-100", "qualcomm"),
        ("Apple M5", None),
        (None, None),
    ],
)
def test_whose_processor_notebookchecks_cpu_names(cpu, tokens_):
    assert score.cpu_vendor(cpu) == tokens_


@pytest.mark.parametrize(
    "name, processor, entry, cpu",
    [
        (  # an AMD ROG Strix is not the Intel one that has another code
            "ASUS ROG Strix G18 G814PM-S9012W", "AMD Ryzen 9 7945HX",
            "Asus ROG Strix G18 G814JZR", "Raptor Lake-HX i9-14900HX",
        ),
        (  # a Snapdragon Zenbook and an Intel one
            "ASUS Zenbook 14 OLED UX3480AA-U1008W", "Intel Core Ultra 5 226V",
            "Asus Zenbook 14 UX3480QA", "Snapdragon X SD X1-26-100",
        ),
        (  # Vivobook S16: M3607 is AMD's, S3607 Snapdragon's
            "ASUS Vivobook S16 M3607GA-OLED012WZ", "AMD Ryzen 7 260",
            "Asus Vivobook S16 S3607QA", "Snapdragon X SD X1-26-100",
        ),
        (  # the ExpertBook the other way round
            "ASUS ExpertBook B1 BM1503CDA-NJ0033X", "AMD Ryzen 5 7535U",
            "Asus ExpertBook B1 B1503CVA", "Raptor Lake-U i5-1335U",
        ),
        (  # Acer writes the platform after the dash
            "Acer Swift Spin 14 AI SFSP14-I51", "Intel Core Ultra 5 226V",
            "Acer Swift Spin 14 AI SFSP14-Q51T", "Snapdragon X2 X2E-78-100",
        ),
    ],
)  # fmt: skip
def test_a_product_of_one_platform_is_not_the_notebook_of_another_with_a_code_of_its_own(
    name, processor, entry, cpu
):
    brand = name.split()[0]
    prod = product(name=name, brand=brand, processor=processor, inches=None, weight=None)
    candidate = fit(prod, notebook(name=entry, manufacturer=brand, cpu=cpu, inches=None))
    assert "platform" in conflicts_of(candidate)
    assert candidate.hard_conflicts  # not an entry to offer, whatever else fits


def test_the_same_code_or_a_family_of_codes_is_no_platform_conflict():
    prod = product(name="ASUS ROG Strix G18 G814JZR-S6082W", brand="Asus", processor="AMD Ryzen 9")
    same = fit(prod, notebook(name="Asus ROG Strix G18 G814JZR", cpu="Raptor Lake-HX i9-14900HX"))
    assert "platform" not in conflicts_of(same)  # the code is there: the processor is soft
    # Dell's PB16255 (AMD) and PB16250 (Intel) are one chassis: last digit only
    dell = product(
        name="Dell Pro 16 Plus BTO601_PB16255_EMEA", brand="Dell", processor="AMD Ryzen 5 230"
    )
    entry = notebook(name="Dell Pro 16 Plus PB16250", manufacturer="Dell", cpu="Arrow Lake Ultra 7")
    candidate = fit(dell, entry)
    assert "platform" not in conflicts_of(candidate) and facts_of(candidate)["code"] is True
    assert score.same_family("pb16255", "pb16250")
    assert not score.same_family("pb16255", "pb16265")  # another model
    assert not score.same_family("tmp416", "tmp415")  # three digits: a model number


def test_a_marketing_name_without_codes_sold_on_two_platforms_stays_soft():
    """Dell Pro 15 Essential comes with Intel and with AMD: the processor is not a hard fact."""
    prod = product(
        name="Dell Pro 15 Essential F5TCW", brand="Dell", processor="Intel Core 5 120U", weight=None
    )
    entry = notebook(name="Dell Pro 15 Essential", manufacturer="Dell", cpu="Mendocino (Zen 2) R5")
    candidate = fit(prod, entry)
    assert facts_of(candidate)["cpu"] is False or "cpu" not in facts_of(candidate)
    assert not candidate.hard_conflicts


@pytest.mark.parametrize(
    "ours, theirs",
    [
        ("HP ZBook Fury G1i 16", "HP ZBook X G1i 16"),
        ("MSI Thin 15 B12V", "MSI Katana 15 B12VEK"),
        ("MSI Vector 16 HX AI A2XWJG-885IT", "MSI Raider 16 HX AI A2XWJG"),
        ("Dell Pro Max 14 Premium TVY31", "Dell Pro 14 Premium"),
        ("Samsung Galaxy Book 3 15", "Samsung Galaxy Book3 360 15"),
        ("Lenovo Legion 5 Pro 16", "Lenovo Legion 5 16"),
    ],
)
def test_two_lines_of_one_family_conflict_however_well_the_rest_fits(ours, theirs):
    brand = ours.split()[0]
    vocabulary = VOCABULARY | {"fury", "thin", "katana", "vector", "raider", "zbook", "max"}
    prod = product(name=ours, brand=brand, processor=None, inches=None, weight=None)
    candidate = fit(prod, notebook(name=theirs, manufacturer=brand, cpu=None), vocabulary)
    assert "line" in conflicts_of(candidate)


def test_a_line_word_is_the_chips_after_the_processor_and_a_shared_code_says_one_notebook():
    base = product(name="Lenovo ThinkPad T14s G6 Ryzen AI 7 PRO 360 14", processor=None)
    assert score.model_part(score.words_of(base["name"], BRANDS)) == ["thinkpad", "t14s", "g6"]
    entry = notebook(name="Lenovo ThinkPad T14s G6", cpu=None)
    assert "line" not in conflicts_of(fit(base, entry))  # 'PRO' belongs to the Ryzen
    # Acer's Chromebook Plus 514 CB514-3H is the Chromebook 514 CB514-3H: the code is the same
    prod = product(name="Acer Chromebook 514 CB514-3H", brand="Acer", processor=None)
    plus = notebook(name="Acer Chromebook Plus 514 CB514-3H", manufacturer="Acer", cpu=None)
    assert "line" not in conflicts_of(fit(prod, plus))
    # but Gram and Gram Pro do not share a code, only the start of one
    gram = product(name="LG Gram 17Z90S-G.AD7CG", brand="LG", processor=None)
    pro = notebook(name="LG gram Pro 17Z90SP", manufacturer="LG", cpu=None)
    assert "line" in conflicts_of(fit(gram, pro, VOCABULARY | {"gram"}))


def test_the_pro_of_the_processor_does_not_hide_the_pro_of_the_model():
    """'Dell Pro 16 Plus' with a 'Ryzen 5 230 Pro': the Pro is in the name before any chip."""
    prod = product(
        name="Dell Pro 16 Plus BTO601_PB16255_EMEA", brand="Dell", processor="AMD Ryzen 5 230 Pro"
    )
    own = score.own_words(prod)
    assert "pro" in own  # the processor says it ...
    assert "pro" not in score.model_own(
        own, score.words_of(prod["name"], BRANDS)
    )  # ... not the name
    vocabulary = VOCABULARY | {"pro", "plus"}
    consumer = fit(
        prod, notebook(name="Dell 16 Plus", manufacturer="Dell", cpu=None, inches=None), vocabulary
    )
    assert "pro" in consumer.left_over and "line" in conflicts_of(consumer)
    business = fit(
        prod,
        notebook(name="Dell Pro 16 Plus PB16250", manufacturer="Dell", cpu=None, inches=None),
        vocabulary,
    )
    assert not business.hard_conflicts and business.score > consumer.score
    chip_name = product(
        name="Lenovo ThinkPad P16s Gen 4 Ryzen AI 9 HX PRO 370",
        processor="AMD Ryzen AI 9 HX PRO 370",
    )
    assert "pro" in score.model_own(
        score.own_words(chip_name), score.words_of(chip_name["name"], BRANDS)
    )


def test_a_lenovo_platform_code_carries_the_screen_size():
    prod = product(name="Lenovo Yoga 7 14 83DK006BGE", processor=None, inches=14, weight=None)
    sixteen = fit(prod, notebook(name="Lenovo Yoga 7 16AHP9", inches=14.0, cpu=None))
    assert "size" in conflicts_of(sixteen)  # Notebookcheck lists 14" for it: the name says 16
    fourteen = fit(prod, notebook(name="Lenovo Yoga 7 14APH9", inches=14.0, cpu=None))
    assert "size" not in conflicts_of(fourteen)
    big = product(name="Lenovo IdeaPad Slim 3 15", processor=None, inches=15.6, weight=None)
    assert "size" not in conflicts_of(
        fit(big, notebook(name="Lenovo IdeaPad Slim 3 15ABR8", cpu=None))
    )


def test_codes_that_are_the_start_of_one_another_msi_style():
    ours, theirs, aligned = score.align_codes({"b12v"}, {"b12ve"})
    assert ours == theirs == {"b12ve"} and aligned == ["b12ve"]  # one letter more is enough ...
    assert score.align_codes({"phn16"}, {"phn16s"})[2] == []  # ... after letters only, not digits
    assert score.align_codes({"g835lx"}, {"g835lxg"})[2] == []  # two letters: another model
    exact = fit(
        product(name="ASUS Zephyrus G16 GU605MI-QR045", brand="Asus", processor=None),
        notebook(name="Asus ROG Zephyrus G16 GU605MI", cpu=None),
    )
    family = fit(
        product(name="ASUS Zephyrus G16 GU605MI-QR045", brand="Asus", processor=None),
        notebook(name="Asus ROG Zephyrus G16 GU605M", cpu=None),
    )
    assert exact.score > family.score  # the entry with the very code beats the family's


def test_a_memory_size_does_not_identify_a_graphics_chip():
    assert score.chip("RTX 4050 6GB")[0] == {"4050"}
    assert score.chip_fact("gpu", "RTX 4050 6GB", "RTX 4060 Laptop GPU 6GB").agrees is False

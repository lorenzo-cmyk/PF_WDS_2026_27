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
    K("Apple", "Apple MacBook Pro 14 2024 M4", "mbp14_m4"),
    K("Apple", "Apple MacBook Pro 14 2024 M4 Pro", "mbp14_m4pro"),
    K("Microsoft", "Microsoft Surface Laptop 7 13.8, Ultra 5 238V", "surf7"),
    K("Microsoft", "Microsoft Surface Laptop 8 13.8 (Core Ultra 5 335)", "surf8"),
    K("Acer", "Acer Aspire 17 A17-51M, Core 5 120U", "aspire17"),
    K("Lenovo", "Lenovo IdeaPad Duet 3", "duet3"),
    K("Lenovo", "Lenovo IdeaPad 3 15IRU8", "ideapad3"),
    K("ASUS", "ASUS Zenbook S16 UM5606GA", "zs16_a"),
    K("ASUS", "ASUS ZenBook S16 UM5606GA", "zs16_b"),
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
    "mbp14_m4": 1900.0,
    "mbp14_m4pro": 2000.0,
    "surf7": 800.0,
    "surf8": 1900.0,
    "aspire17": 700.0,
    "duet3": 300.0,
    "ideapad3": 500.0,
    "zs16_a": 2900.0,
    "zs16_b": 2000.0,
}
LIBRARY = [("Asus", "Asus ROG Strix G14 G401"), ("Acemagic", "Acemagic AX15"), ("Dell", "Latitude 7440")]


@pytest.fixture
def matcher():
    return names.Matcher(CATALOGUE, PRICES, LIBRARY)


def test_words():
    assert names.words("ThinkPad X1 Carbon Gen 12 (16 GB/512 GB)") == ["thinkpad", "x1", "carbon", "g12"]
    assert names.words("Lenovo Yoga 7 14-inch laptop") == ["lenovo", "yoga", "7", "14"]
    assert names.words('MacBook Air 13" M4') == ["macbook", "air", "13", "m4"]
    assert names.words("Surface Laptop 13.8") == ["surface", "13.8"]
    assert names.words("MacBook Pro 14 2024 M4 Pro", years=False) == ["macbook", "pro", "14", "m4", "pro"]
    assert names.words("Galaxy Book3 360") == names.words("Galaxy Book 3 360") == ["galaxy", "book", "3", "360"]
    assert names.words("Legion5 RTX5070 G16 UX3405 M4 A16") == ["legion", "5", "rtx5070", "g16", "ux3405", "m4", "a16"]
    assert names.words("MSI Prestige A16 AI+") == ["msi", "prestige", "a16", "ai", "plus"]
    assert names.forms("Zenbook 14 (Core Ultra 7, 32 GB)") == ["Zenbook 14 (Core Ultra 7, 32 GB)", "Zenbook 14"]
    assert names.forms("Zenbook 14") == ["Zenbook 14"]


def test_the_whole_name_is_that_laptop(matcher):
    assert matcher.match("ASUS ROG Strix G16 G614JV").slugs == ["strix_g16_jv"]
    assert matcher.match("rog strix g16 g614jv asus").slugs == ["strix_g16_jv"]  # the words, in any order
    assert matcher.match("Apple MacBook Pro 14 M4 Pro 2024").slugs == ["mbp14_m4pro"]  # a repeated word counts
    assert matcher.match("MacBook Pro 14 2024 M4").slugs == ["mbp14_m4"]
    assert matcher.match("ASUS Zenbook S16 UM5606GA").slugs == ["zs16_b"]  # one page twice: the cheaper
    assert matcher.match("Dell XPS 13 (2026) DX13260").where == "catalogue"


def test_a_shorter_name_is_the_closest_laptop_then_the_cheapest(matcher):
    assert matcher.match("Dell XPS 13").slugs == ["xps13"]
    assert matcher.match("Apple MacBook Air M4").where == "unknown"  # two sizes: the name does not say which
    assert matcher.match("MacBook Air 15 M4").slugs == ["air15_m4"]
    assert matcher.match("ThinkPad X1 Carbon Gen 13").slugs == ["x1c_g13"]
    assert matcher.match("ASUS ROG Strix G16 G615LP").slugs == ["strix_g16_lp"]  # the closest: the fewest words more
    assert matcher.match("HP 255 G8").slugs == ["hp255"]


def test_a_name_is_a_run_of_words_and_decimals_stay_whole(matcher):
    assert matcher.match("Surface Laptop 8 13.8").slugs == ["surf8"]  # not the Laptop 7, whose 13.8 has no 8
    assert matcher.match("Microsoft Surface Laptop 7").slugs == ["surf7"]
    assert matcher.match("Acer Aspire 5").where == "unknown"  # the 5 of "Core 5" is not the Aspire 5
    assert matcher.match("Lenovo IdeaPad 3").slugs == ["ideapad3"]  # not the IdeaPad Duet 3
    assert matcher.match("MacBook Pro 14 M4 Pro").slugs == ["mbp14_m4pro"]


def test_a_year_in_the_name_does_not_hide_the_rest(matcher):
    assert matcher.match("MacBook Air 13-inch (M4, 2025)").slugs == ["air13_m4"]
    assert matcher.match("Apple MacBook Air 15 (2025, M4)").slugs == ["air15_m4"]
    assert matcher.match("MacBook Pro 14 (2026, M4)").slugs == ["mbp14_m4"]  # the line and chip, whatever the year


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


def test_a_tier_after_the_name_is_another_laptop_but_a_processors_is_an_addition(matcher):
    assert matcher.match("Apple MacBook Pro 14 2024 M4 Ultra").where == "unknown"  # a tier the laptop does not have
    assert matcher.match("Apple MacBook Air 13 M4 Plus").where == "unknown"
    assert matcher.match("Dell XPS 13 (2026) DX13260 Core Ultra 7").slugs == ["xps13"]  # "Ultra" in a processor's name


def test_a_trimmed_name_may_not_drop_a_model_code(matcher):
    assert matcher.match("Dell XPS 13 (2026)").slugs == ["xps13"]  # a year in parentheses: left out
    assert matcher.match("ASUS ROG Strix G16 (G999XX)").where == "unknown"  # a code the laptops lack: another laptop
    assert matcher.match("ASUS ROG Strix G16 G615LP (RTX 5070)").slugs == ["strix_g16_lp_5070"]  # a processor: left out
    assert matcher.match("ASUS ROG Strix G16 (G614JV)").slugs == ["strix_g16_jv"]  # the code the laptop has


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


def test_a_version_after_the_name_is_that_laptop(matcher):
    assert matcher.match("Lenovo ThinkPad X1 Carbon G13 with 32 GB of RAM and 1 TB SSD").slugs == ["x1c_g13"]
    assert matcher.match("Apple MacBook Pro 14 2024 M4 with 16 GB and 512 GB").slugs == ["mbp14_m4"]  # not the Pro
    assert matcher.match("Asus ROG Strix G14 G401 with 16 GB").where == "dataset"
    assert names.without_version("Lenovo ThinkPad X1 Carbon G13 in 1 TB") == "Lenovo ThinkPad X1 Carbon G13"
    assert names.without_version("Lenovo ThinkPad X1 Carbon G13") is None


def test_an_idealo_product_is_the_laptop_it_is_a_version_of():
    m = names.Matcher(
        CATALOGUE,
        PRICES,
        products=[
            ("Dell XPS 13 J5NMC", "xps13"),
            ("Acer TravelMate P6 TMP614-53-TCO-557Y", "aspire17"),
            ("Shared", "a"),
            ("Shared", "b"),
        ],
    )
    assert m.match("Dell XPS 13 J5NMC").slugs == ["xps13"]
    assert m.match("Dell J5NMC").slugs == ["xps13"]  # a product's part number alone: by its code
    assert m.match("Acer TravelMate P6 TMP614-53-TCO-557Y").slugs == ["aspire17"]
    assert m.match("Acer TravelMate P6 TMP614-53-TCO-557Y (16 GB)").slugs == ["aspire17"]
    assert m.match("Shared").where == "unknown"  # a name two laptops share does not say which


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


def test_every_name_of_the_real_catalogue_lands_on_a_laptop_with_the_same_words():
    from laptopfinder import config

    if config.missing_dataset():
        pytest.skip("no dataset in this checkout")
    cat, meta = cli.load_catalogue()
    m = cli.load_matcher(cat, meta)
    wrong = []
    for lp in cat.laptops:
        got = m.match(lp.rec["full_name"]).slugs
        if not got or sorted(names.words(cat.by_slug[got[0]].rec["full_name"])) != sorted(
            names.words(lp.rec["full_name"])
        ):
            wrong.append(lp.rec["full_name"])
    assert not wrong
    # a named chip is not another chip of the line, and the real laptops a bare line name does not pin down land nowhere
    assert m.match("Apple MacBook Pro 14 M4 Pro").slugs == ["apple-macbook-pro-14-2024-m4-pro-917501"]
    assert m.match("Acer TravelMate P6 TMP614-53-TCO-557Y").slugs == ["acer-travelmate-p6-tmp614-53-i5-1335u-851734"]
    assert m.match("MacBook Air").where != "catalogue"


@pytest.mark.parametrize(
    "name",
    [
        "Lenovo",
        "ASUS",
        "ThinkPad",
        "Silver",
        "16/512 GB in silver",
        "16 GB RAM / 512 GB Grey",
        "32 GB / 1 TB",
        "Lenovo ThinkPad X1 series",
        "ASUS Zenbook line",
        "MacBook Air family",
    ],
)
def test_not_a_laptop(matcher, name):
    assert matcher.not_a_laptop(name)


@pytest.mark.parametrize(
    "name",
    [
        "Dell XPS 13",
        "MacBook Air 13 M4 (16 GB / 512 GB)",
        "Lenovo ThinkPad X1 Carbon Gen 13 32 GB",
        "HP EliteBook 840 G11 Silver",
        "ASUS ROG Strix G16 G614JV",
        "Latitude 7440",
        "Latitude 7440 32 GB",
    ],
)
def test_a_laptop_is_a_laptop(matcher, name):
    assert not matcher.not_a_laptop(name)


def test_a_memory_size_does_not_hide_a_laptop_without_a_model_number():
    m = names.Matcher(CATALOGUE + [K("HP", "HP OmniBook Ultra Flip", "ouf")], {**PRICES, "ouf": 1500.0}, LIBRARY)
    assert not m.not_a_laptop("HP OmniBook Ultra Flip 32 GB") and m.match("HP OmniBook Ultra Flip 32 GB").slugs == [
        "ouf"
    ]
    assert m.not_a_laptop("32 GB / 1 TB in silver")


CODED = [
    K("ASUS", "ASUS Zephyrus Duo 16 GX650PY-NM006W", "duo_py"),
    K("ASUS", "ASUS ROG Zephyrus Duo 16 GX650PZ", "duo_pz"),
    K("ASUS", "ASUS ZenBook Duo OLED UX8406CA", "zduo_ca"),
    K("ASUS", "ASUS Zenbook Duo OLED UX8406MA, Ultra 7", "zduo_ma"),
    K("ASUS", "ASUS Zenbook 14 OLED UX3405CA, Ultra 9 285H", "z14_u9"),
    K("ASUS", "ASUS ZenBook 14 OLED UX3405CA, Ultra 7 255H", "z14_u7"),
    K("LG", "LG gram Pro 16Z90TP", "gram_pro"),
    K("Acer", "Acer Chromebook 315 CB315-8H", "cb315"),
    K("Acer", "Acer Swift Go 14 SFG14-72, Ultra 5 125H", "swift72"),
    K("Apple", "Apple MacBook Pro 14 2024 M4", "mbp14_m4"),
    K("Apple", "Apple MacBook Pro 14 2024 M4 Pro", "mbp14_m4pro"),
    K("Apple", "Apple MacBook Pro 16 2024 M4 Max", "mbp16_m4max"),
    K("Samsung", "Samsung Galaxy Book3 360 13, i7-1360P", "book3_13"),
    K("Samsung", "Samsung Galaxy Book4 Pro 360, Ultra 7 155H", "book4_16"),
    K("Lenovo", "Lenovo Legion 7 16IAX10", "legion7"),
    K("Lenovo", "Lenovo Legion Pro 5 16IAX10", "legion_pro5"),
    K("Lenovo", "Lenovo IdeaPad Pro 5 14AKP10", "ideapad_pro5"),
    K("Lenovo", "Lenovo Yoga Book 9 14IAH10", "yogabook9"),
]


@pytest.fixture
def coded():
    return names.Matcher(
        CODED,
        {"z14_u9": 1300.0, "z14_u7": 1000.0},
        products=[
            ("Acer Chromebook 315 CB315-8H-824U", "cb315"),
            ("ASUS ROG Zephyrus Duo GX650", "duo_pz"),
            ("Lenovo IdeaPad Pro 5 G10 83JL0018IX", "cb315"),
        ],
        chips=["Intel Core Ultra 7 155H", "Intel Core i7-1360P", "Intel Core Ultra 5 125H"],
        inches={"book3_13": 13.3, "book4_16": 16.0},
    )


@pytest.mark.parametrize(
    "name, slug",
    [
        ("ASUS ROG Zephyrus Duo 16 GX650PY", "duo_py"),  # a word added, a version left out
        ("ASUS Zenbook Duo UX8406CA", "zduo_ca"),  # a word left out
        ("LG gram 16Z90TP", "gram_pro"),  # a tier left out, the code says which
        ("Acer Chromebook 315 -824U", "cb315"),  # the last part of one of its products' codes
        ("ASUS 83JL0018IX", None),  # a product's part number, but of another brand's laptop
        ("Acer 83JL0018IX", "cb315"),  # a product's part number
        ("ASUS Zenbook 14 UX3405CA", "z14_u7"),  # one page twice: the cheapest
        ("ASUS Zenbook Duo UX8406", None),  # the CA or the MA
        ("ASUS ROG Zephyrus Duo 16 GX650", None),  # the PY or the PZ: a product's code that says less is not enough
        ("Acer Swift Go 14 SFG14-73", None),  # another model
        ("Samsung Galaxy Book i7-1360P", None),  # a processor's code is no laptop's
        ("Acer Zephyrus GX650PY", None),  # another brand
        ("ASUS ROG Zephyrus Duo 16 GX650PY-XS97", "duo_py"),  # the same model, another retail suffix
        ("Lenovo Legion 7 16IAX10", "legion7"),
        ("Lenovo Legion Pro 7 16IAX10", None),  # a platform code two models share: a 7 and a Pro, neither has both
        ("Lenovo IdeaPad Pro 7 14AKP10", None),  # the code is the Pro 5's, the name says 7
        ("Lenovo 16IAX10 with Windows 11", None),  # two laptops; what follows the code is not the model's
        ("Samsung Galaxy Book4 Edge 14", None),  # "Book4" is a series, not a code
    ],
)
def test_a_model_code_places_a_name_whose_words_do_not_line_up(coded, name, slug):
    got = coded.match(name)
    assert (got.slugs[0] if got.slugs else None) == slug


@pytest.mark.parametrize(
    "name, slug",
    [
        ('Apple 14" MacBook Pro with the M4 Pro chip and 24 GB of memory (512 GB)', "mbp14_m4pro"),
        ('Apple 14" MacBook Pro M4 with 16 GB and 512 GB', "mbp14_m4"),
        ("Apple MacBook Pro 16 with M4 Max", "mbp16_m4max"),
        ('Apple MacBook Pro 14" M4 Max with 128 GB', None),  # the M4 Max is a 16" here
        ("Apple MacBook Pro M4", "mbp14_m4"),  # no size, but one MacBook Pro has the plain M4
        ("Apple MacBook Pro M4 Pro 24 GB", "mbp14_m4pro"),
        ("Apple MacBook Pro 14 M4 Plus", None),  # a tier no MacBook's chip has
    ],
)
def test_a_macbook_by_its_family_size_and_chip(coded, name, slug):
    got = coded.match(name)
    assert (got.slugs[0] if got.slugs else None) == slug


def test_a_short_name_is_the_one_shown_laptop_it_can_mean(coded):
    shown = ["book3_13", "book4_16", "gram_pro"]
    assert coded.among('Samsung 13.3"', shown).slug == "book3_13"  # the size is the laptop's screen
    assert coded.among("Samsung 16-inch", shown).slug == "book4_16"
    assert coded.among("LG gram", shown).slug == "gram_pro"
    assert coded.among("Samsung Galaxy Book", shown) is None  # either
    assert coded.among("Samsung 14", shown) is None  # neither
    assert coded.among("Samsung", shown) is None  # a brand alone
    assert coded.among('Samsung 13.3"', ["book4_16"]) is None  # only what the conversation showed
    assert coded.among("Apple M4 Pro", ["mbp14_m4"]) is None  # the M4 Pro chip is not the MacBook Pro's M4
    assert coded.among("Apple M4 Pro", ["mbp14_m4", "mbp14_m4pro"]).slug == "mbp14_m4pro"


def test_a_whole_number_is_the_class_of_a_screen(coded):
    m = names.Matcher(CODED, {}, inches={"book3_13": 13.3, "book4_16": 16.0, "gram_pro": 15.6})
    assert m.among("LG gram 15", ["gram_pro"]).slug == "gram_pro"  # 15 for a 15.6"
    assert m.among("Samsung 13", ["book3_13", "book4_16"]).slug == "book3_13"
    assert m.among("LG gram 16", ["gram_pro"]) is None  # a 15.6" is no 16"
    assert m.among("Samsung 13.6", ["book3_13"]) is None  # a decimal is the size itself


VERSIONS = {
    "type": "versions",
    "slug": "mbp14_m4pro",
    "versions": [
        {"label": 'Apple MacBook Pro 14" M4 Pro MX2H3T/A Nero siderale', "listings": []},
        {
            "label": "Apple MacBook Pro 14 M4 Pro",
            "listings": [{"name": "Apple MacBook Pro 14 M4 Pro Argento MX2E3T/A"}],
        },
    ],
}


def test_a_listing_of_the_versions_shown_is_their_laptop(coded):
    assert names.version_of("Nero siderale", VERSIONS) == "mbp14_m4pro"
    assert names.version_of("the Argento one", VERSIONS) is None  # words no listing has
    assert names.version_of("Argento", VERSIONS) == "mbp14_m4pro"  # a listing's, in its products
    assert names.version_of("Nero siderale", None) is None
    assert coded.match("Nero siderale", versions=VERSIONS).slugs == ["mbp14_m4pro"]
    assert coded.match("Nero siderale").where == "unknown"


def test_lenovos_i_after_a_number_is_intels(coded):
    assert coded.match("Lenovo Yoga Book 9i").slugs == ["yogabook9"]
    assert names.forms("Yoga Book 9i (2025)") == [
        "Yoga Book 9i (2025)",
        "Yoga Book 9i",
        "Yoga Book 9 (2025)",
        "Yoga Book 9",
    ]


def test_a_brand_the_catalogue_sells_is_spelled_as_the_catalogue_spells_it(matcher):
    m = matcher.match("Asus Vivobook 99 Imaginary")
    assert m.where != "catalogue" and m.brand == "ASUS"  # not the library's "Asus"

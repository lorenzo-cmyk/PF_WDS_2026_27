"""Combos list units: cells, capabilities, name matching (src/parsers/combos.py)."""

# pylint: disable=missing-function-docstring  # the test names say what they check

import pytest

from src.parsers import combos
from tests.parsers.listing_fixtures import (
    point_combos_at,
    write_devices,
)


def endc(value, op="fet"):
    """combos.endc() -> (result, problems)."""
    problems = []
    return combos.endc(value, op, problems, "w"), problems


class TestSupport:
    """The list's words for support."""

    @pytest.mark.parametrize(
        "text, expected",
        [
            ("支援", "yes"),
            ("有支援", "yes"),
            ("V", "yes"),
            ("v", "yes"),
            ("不支援", "no"),
            ("X", "no"),
            ("x", "no"),
            ("半支援", "partial"),
            ("待確認", "to_check"),
            ("等待分析", "to_check"),
            (" 支援 ", "yes"),
        ],
    )
    def test_known_values(self, text, expected):
        problems = []
        assert combos.support(text, problems, "w") == expected
        assert not problems

    @pytest.mark.parametrize("text", ["", "   "])
    def test_empty_is_not_given(self, text):
        problems = []
        assert combos.support(text, problems, "w") is None
        assert not problems

    def test_unknown_value_is_lost_and_reported(self):
        problems = []
        assert combos.support("也許", problems, "row 3 x nrNsa cht") is None
        assert problems == ["row 3 x nrNsa cht: unknown value '也許'"]


class TestLteCa:
    """'4CA' is the most carriers; anything else is a support word."""

    @pytest.mark.parametrize("n", [2, 4, 5, 10])
    def test_carriers(self, n):
        problems = []
        assert combos.lte_ca(f"{n}CA", problems, "w") == {"lte_ca": "yes", "lte_ca_max": n}
        assert not problems

    def test_one_carrier_is_not_aggregation(self):
        problems = []
        assert combos.lte_ca("1CA", problems, "w") == {"lte_ca": None}
        assert problems == ["w: unknown value '1CA'"]

    def test_falls_back_to_support_words(self):
        problems = []
        assert combos.lte_ca("不支援", problems, "w") == {"lte_ca": "no"}
        assert combos.lte_ca("V", problems, "w") == {"lte_ca": "yes"}
        assert combos.lte_ca("", problems, "w") == {"lte_ca": None}
        assert not problems

    def test_surrounding_spaces(self):
        assert combos.lte_ca(" 3CA ", [], "w") == {"lte_ca": "yes", "lte_ca_max": 3}


class TestEndc:
    """The EN-DC column: a support word, or one item per line / per '、'."""

    @pytest.mark.parametrize(
        "text, expected",
        [("待確認", "to_check"), ("不支援", "no"), ("支援", "yes"), ("", None), ("  ", None)],
    )
    def test_a_bare_word_or_nothing(self, text, expected):
        out, problems = endc(text)
        assert out == {"endc": expected}
        assert not problems

    def test_combos_one_per_line(self):
        out, problems = endc("n78+LTE 5CA\nn1+LTE 5CA")
        assert out == {
            "endc_combos": [
                {"nr": [78], "supported": True, "lte_cc": 5},
                {"nr": [1], "supported": True, "lte_cc": 5},
            ],
            "endc_other": [],
        }
        assert not problems

    def test_separator_and_spelling_variants(self):
        # '、' between items, spaces anywhere, '+' before LTE optional, 'CC' for 'CA'
        out, problems = endc("n78 + n28 LTE 3CC、n1+LTE 2CA")
        assert out["endc_combos"] == [
            {"nr": [78, 28], "supported": True, "lte_cc": 3},
            {"nr": [1], "supported": True, "lte_cc": 2},
        ]
        assert not problems

    def test_unknown_carrier_count_gives_no_lte_cc(self):
        out, _ = endc("n78+LTE?CA\nn28+LTE")
        assert out["endc_combos"] == [
            {"nr": [78], "supported": True},
            {"nr": [28], "supported": True},
        ]

    def test_intra_band_nr_ca_keeps_the_repeated_band(self):
        out, _ = endc("n78+n78+LTE 4CA", "twm")
        assert out["endc_combos"][0]["nr"] == [78, 78]

    def test_unsupported_combo(self):
        out, problems = endc("不支援n78+n1+LTE")
        assert out["endc_combos"] == [{"nr": [78, 1], "supported": False}]
        assert not problems

    def test_unsupported_combo_with_carriers_is_reported_but_kept(self):
        out, problems = endc("不支援n78+LTE 3CA")
        assert out["endc_combos"] == [{"nr": [78], "supported": False, "lte_cc": 3}]
        assert problems == ["w: unsupported combo with carriers: '不支援n78+LTE3CA'"]

    def test_bare_unsupported_is_the_combo_at_that_position_of_the_checklist(self):
        # FET: n78, n28, n78+n28, n78+n38, n78+n41
        out, problems = endc("n78+LTE 4CA\n不支援\nn78+n28+LTE 3CA\n不支援\n不支援")
        assert [(c["nr"], c["supported"]) for c in out["endc_combos"]] == [
            ([78], True),
            ([28], False),
            ([78, 28], True),
            ([78, 38], False),
            ([78, 41], False),
        ]
        assert out["endc_other"] == [] and not problems

    @pytest.mark.parametrize(
        "op, expected",
        [
            ("cht", [[78], [1], [78, 1], [78, 8]]),
            ("fet", [[78], [28], [78, 28], [78, 38], [78, 41]]),
            ("twm", [[78], [28], [78, 78], [28, 78]]),
        ],
    )
    def test_each_operators_checklist(self, op, expected):
        out, _ = endc("\n".join(["不支援"] * len(expected)), op)
        assert [c["nr"] for c in out["endc_combos"]] == expected
        assert not any(c["supported"] for c in out["endc_combos"])

    def test_bare_unsupported_off_the_checklist_is_not_understood(self):
        # position 1, but the first combo is not the checklist's first (n78)
        out, problems = endc("n1+LTE 2CA\n不支援")
        assert out["endc_other"] == ["不支援"]
        assert problems == ["w: EN-DC item not understood: '不支援'"]

    def test_bare_unsupported_past_the_end_of_the_checklist(self):
        out, problems = endc("\n".join(["不支援"] * 6), "cht")
        assert len(out["endc_combos"]) == 4
        assert out["endc_other"] == ["不支援", "不支援"]
        assert len(problems) == 2

    def test_remark_in_parentheses_is_kept_without_a_problem(self):
        out, problems = endc("n78+LTE 4CA\n(訊號差才觸發組合)")
        assert out["endc_other"] == ["(訊號差才觸發組合)"]
        assert not problems

    def test_anything_else_is_kept_and_reported(self):
        out, problems = endc("n78+LTE 4CA\nwhat is this")
        assert out["endc_other"] == ["whatisthis"]  # whitespace is removed from every item
        assert problems == ["w: EN-DC item not understood: 'whatisthis'"]

    def test_checklist_position(self):
        assert combos.checklist_position([], "fet", 0)
        assert combos.checklist_position([{"nr": [78]}], "fet", 1)
        assert not combos.checklist_position([{"nr": [1]}], "fet", 1)  # off the checklist
        assert not combos.checklist_position([], "fet", 1)  # position and length disagree
        assert not combos.checklist_position([{"nr": [78]}] * 2, "fet", 1)
        full = [{"nr": n} for n in combos.CHECKLIST["fet"]]
        assert not combos.checklist_position(full, "fet", len(full))  # past the end


def operator(**kw):
    """An operator entry of a document."""
    return kw


def combo(nr, supported=True, cc=None):
    """An EN-DC combo of a document."""
    out = {"nr": nr, "supported": supported}
    if cc is not None:
        out["lte_cc"] = cc
    return out


class TestCapabilities:
    """The best of the three operators; only what is supported."""

    def test_nothing_supported(self):
        assert combos.capabilities({"cht": operator(), "fet": operator(), "twm": operator()}) == {
            "lte_ca_max": None,
            "nr_nsa": None,
            "nr_bands": [],
            "nr_ca_intra": None,
            "nr_ca_inter": None,
            "endc_combos": [],
        }

    def test_lte_ca_max_is_the_best_operator(self):
        ops = {
            "cht": operator(lte_ca_max=5),
            "fet": operator(lte_ca_max=4),
            "twm": operator(lte_ca="no"),
        }
        assert combos.capabilities(ops)["lte_ca_max"] == 5

    @pytest.mark.parametrize(
        "ops, expected",
        [
            ({"cht": operator(nr_nsa="yes")}, "yes"),
            ({"cht": operator(nr_nsa="partial"), "fet": operator(nr_nsa="no")}, "partial"),
            ({"cht": operator(nr_nsa="partial"), "fet": operator(nr_nsa="yes")}, "yes"),
            ({"cht": operator(nr_nsa="no"), "fet": operator(nr_nsa="to_check")}, None),
            ({"cht": operator(endc="yes")}, "yes"),  # EN-DC marked supported means NR NSA
            ({"cht": operator(endc="partial")}, "partial"),
            (
                {"cht": operator(nr_nsa="no", endc_combos=[combo([78], cc=3)])},
                "yes",
            ),  # a combo does
            (
                {"cht": operator(nr_nsa="partial", endc_combos=[combo([78], False)])},
                "partial",
            ),
        ],
    )
    def test_nr_nsa(self, ops, expected):
        assert combos.capabilities(ops)["nr_nsa"] == expected

    def test_unsupported_combos_do_not_count(self):
        caps = combos.capabilities({"cht": operator(endc_combos=[combo([78, 1], False)])})
        assert caps["nr_bands"] == [] and caps["endc_combos"] == []
        assert caps["nr_ca_inter"] is None

    def test_bands_are_the_sorted_union_over_combos_and_operators(self):
        ops = {
            "cht": operator(endc_combos=[combo([78, 1], cc=4), combo([28], cc=3)]),
            "twm": operator(endc_combos=[combo([41], cc=2)]),
        }
        assert combos.capabilities(ops)["nr_bands"] == [1, 28, 41, 78]

    def test_intra_and_inter_band_nr_ca(self):
        intra = combos.capabilities({"twm": operator(endc_combos=[combo([78, 78], cc=4)])})
        assert (intra["nr_ca_intra"], intra["nr_ca_inter"]) == (True, None)
        inter = combos.capabilities({"twm": operator(endc_combos=[combo([28, 78], cc=3)])})
        assert (inter["nr_ca_intra"], inter["nr_ca_inter"]) == (None, True)
        both = combos.capabilities(
            {"twm": operator(endc_combos=[combo([78, 78]), combo([28, 78]), combo([1])])}
        )
        assert (both["nr_ca_intra"], both["nr_ca_inter"]) == (True, True)

    def test_single_band_combos_are_not_nr_ca(self):
        caps = combos.capabilities({"cht": operator(endc_combos=[combo([78], cc=5)])})
        assert (caps["nr_ca_intra"], caps["nr_ca_inter"]) == (None, None)

    def test_order_of_bands_in_a_combo_does_not_matter(self):
        ops = {
            "cht": operator(endc_combos=[combo([78, 28], cc=3)]),
            "fet": operator(endc_combos=[combo([28, 78], cc=4)]),
        }
        assert combos.capabilities(ops)["endc_combos"] == [{"nr": [28, 78], "lte_cc": 4}]

    def test_most_lte_carriers_seen_with_a_combo_over_the_operators(self):
        ops = {
            "cht": operator(endc_combos=[combo([78], cc=5)]),
            "fet": operator(endc_combos=[combo([78], cc=4)]),
            "twm": operator(endc_combos=[combo([78])]),  # carriers not given: does not lower it
        }
        assert combos.capabilities(ops)["endc_combos"] == [{"nr": [78], "lte_cc": 5}]

    def test_carriers_not_given_anywhere_gives_none(self):
        ops = {"cht": operator(endc_combos=[combo([78]), combo([78])])}
        assert combos.capabilities(ops)["endc_combos"] == [{"nr": [78], "lte_cc": None}]

    def test_combos_sorted_by_band_count_then_carriers_descending_then_bands(self):
        ops = {
            "cht": operator(
                endc_combos=[
                    combo([78, 1], cc=4),
                    combo([28], cc=3),
                    combo([1], cc=5),
                    combo([78]),
                    combo([41], cc=5),
                ]
            )
        }
        assert [(c["nr"], c["lte_cc"]) for c in combos.capabilities(ops)["endc_combos"]] == [
            ([1], 5),
            ([41], 5),
            ([28], 3),
            ([78], None),
            ([1, 78], 4),
        ]

    def test_columns_are_independent_of_the_lte_carriers_of_endc(self):
        # lte_ca_max comes from the LTE CA column only
        ops = {"cht": operator(lte_ca_max=2, endc_combos=[combo([78], cc=5)])}
        caps = combos.capabilities(ops)
        assert caps["lte_ca_max"] == 2
        assert caps["endc_combos"][0]["lte_cc"] == 5


class TestNames:
    """How the list's names become candidate GSMArena names."""

    @pytest.mark.parametrize(
        "text, expected",
        [
            ("Samsung Galaxy S26", "samsunggalaxys26"),
            ("Phone (3a) Pro", "phone3apro"),
            ("MI 10T+ ", "mi10t+"),
            ("中文", ""),
        ],
    )
    def test_key_keeps_lowercase_letters_digits_and_plus(self, text, expected):
        assert combos.key(text) == expected

    @pytest.mark.parametrize(
        "brand, model, expected",
        [
            ("SAMSUNG", "Galaxy S26 Ultra", ["SAMSUNG Galaxy S26 Ultra"]),
            ("SAMSUNG", "Galaxy Fold7", ["SAMSUNG Galaxy Z Fold7"]),
            ("POCO", "POCO F7", ["Xiaomi Poco F7"]),  # own name as a prefix is dropped
            ("POCO", "F7 Pro", ["Xiaomi Poco F7 Pro"]),
            ("Black Shark", "Black Shark 5", ["Xiaomi Black Shark 5"]),
            ("Xiaomi", "Poco X7", ["Xiaomi Poco X7"]),
            ("Nothing", "Nothing Phone 2", ["Nothing Phone 2"]),
            ("LG", "LG WING", ["LG WING"]),
            ("Motorola", "g84 5G", ["Motorola Moto g84 5G"]),
            ("Motorola", "pad 60", ["Motorola Moto pad 60"]),
            ("Motorola", "razr 60", ["Motorola razr 60"]),  # only g / pad get 'Moto'
            ("Fairphone", "Fairphone 5", ["Fairphone 5"]),
            ("FP", "Fairphone 6", ["Fairphone 6"]),  # a model that names its brand is the name
            ("Realme", "GT 7 with 5G", ["Realme GT 7 5G"]),
            ("Nothing", "Phone (3a) (未上市)", ["Nothing Phone (3a)"]),
            ("Realme", "Narzo 80 (CPH2765)", ["Realme Narzo 80"]),
            ("SONY", "Xperia 1 V XQ-DQ72", ["SONY Xperia 1 V"]),
            ("SONY", "Xperia 1 V XT-AB12", ["SONY Xperia 1 V"]),
            ("Realme", "  GT   8  ", ["Realme GT 8"]),
        ],
    )
    def test_list_names(self, brand, model, expected):
        assert combos.list_names(brand, model) == expected

    def test_xiaomi_mi_models_also_try_the_new_naming(self):
        assert combos.list_names("Xiaomi", "MI 15") == ["Xiaomi 15", "Xiaomi MI 15"]
        assert combos.list_names("Xiaomi", "MI 10T") == ["Xiaomi 10T", "Xiaomi MI 10T"]
        assert combos.list_names("Xiaomi", "Mix Flip") == ["Xiaomi Mix Flip"]

    def test_a_name_with_chinese_words_needs_an_alias(self):
        assert not combos.list_names("Realme", "GT7大師")

    def test_documented_aliases(self):
        assert combos.list_names("Apple", "iPhone Air") == ["Apple iPhone 17 Air"]
        assert combos.list_names("Realme", "GT大師版") == ["Realme GT Master"]
        assert combos.list_names("Realme", "GT 7") == ["Realme GT 7 5G"]
        assert combos.list_names("VIVO", "Y55s") == ["vivo Y55s (2023)"]
        assert combos.list_names("SAMSUNG", "Galaxy Z Fold8") == ["Samsung Galaxy Z Fold Wide 5G"]
        assert combos.list_names("Lenovo", "Legion Phone Duel") == ["Lenovo Legion Duel"]

    def test_alias_applies_after_the_name_is_cleaned_up(self):
        assert combos.list_names("Apple", "iPhone  Air (未上市)") == ["Apple iPhone 17 Air"]


DEVICES = [
    ("acme_x1_5g-1", "Acme X1 5G"),
    ("acme_y2-2", "Acme Y2"),
    ("acme_g_global-3", "Acme G (Global)"),
    ("acme_g_india-4", "Acme G (India)"),
    ("acme_h_intl-5", "Acme H (International)"),
    ("acme_h_india-6", "Acme H (India)"),
    ("acme_i_china-7", "Acme I (China)"),
    ("acme_j_2023-8", "Acme J (2023)"),
    ("acme_k_china-9", "Acme K (China)"),
    ("acme_k_india-10", "Acme K (India)"),
    ("acme_gt7-11", "Acme GT7 5G"),
    ("acme_gt_7-12", "Acme GT 7 5G"),
    ("acme_p-13", "Acme P"),
    ("acme_p_global-14", "Acme P (Global)"),
]


@pytest.fixture(name="idx")
def idx_fixture(monkeypatch, tmp_path):
    """The name index of the synthetic GSMArena devices above."""
    data = point_combos_at(monkeypatch, tmp_path)
    write_devices(data, DEVICES)
    return combos.device_index()


class TestDeviceIndex:
    """Name key -> [(variant, slug, full name)]."""

    def test_whole_name_and_name_without_a_final_parenthesis(self, idx):
        assert idx["acmeg"] == [
            ("global", "acme_g_global-3", "Acme G (Global)"),
            ("india", "acme_g_india-4", "Acme G (India)"),
        ]
        assert idx["acmegglobal"] == [("", "acme_g_global-3", "Acme G (Global)")]

    def test_variant_is_lowercased(self, idx):
        assert ("international", "acme_h_intl-5", "Acme H (International)") in idx["acmeh"]

    def test_plain_names_have_an_empty_variant(self, idx):
        assert idx["acmey2"] == [("", "acme_y2-2", "Acme Y2")]


class TestMatch:
    """A list name -> (slug, full name), or the candidates when ambiguous, or None."""

    def test_plain_name(self, idx):
        assert combos.match("Acme Y2", idx) == ("acme_y2-2", "Acme Y2")

    def test_case_and_punctuation_do_not_matter(self, idx):
        assert combos.match("ACME  y-2", idx) == ("acme_y2-2", "Acme Y2")

    def test_unknown_name(self, idx):
        assert combos.match("Acme Nothing", idx) is None

    def test_toggled_5g_both_ways(self, idx):
        assert combos.match("Acme X1", idx) == ("acme_x1_5g-1", "Acme X1 5G")
        assert combos.match("Acme Y2 5G", idx) == ("acme_y2-2", "Acme Y2")

    def test_exact_name_wins_over_a_spelling_that_has_the_same_key(self, idx):
        # 'Acme GT 7 5G' and 'Acme GT7 5G' are different phones with the same key
        assert combos.match("Acme GT 7 5G", idx) == ("acme_gt_7-12", "Acme GT 7 5G")
        assert combos.match("Acme GT7 5G", idx) == ("acme_gt7-11", "Acme GT7 5G")

    def test_same_key_without_an_exact_name_is_ambiguous(self, idx):
        assert combos.match("Acme GT-7 5G", idx) == ["Acme GT7 5G", "Acme GT 7 5G"]

    def test_the_global_variant_is_preferred(self, idx):
        assert combos.match("Acme G", idx) == ("acme_g_global-3", "Acme G (Global)")

    def test_international_comes_before_the_plain_name_and_other_markets(self, idx):
        assert combos.match("Acme H", idx) == ("acme_h_intl-5", "Acme H (International)")

    def test_plain_name_is_the_exact_match_even_when_a_global_exists(self, idx):
        assert combos.match("Acme P", idx) == ("acme_p-13", "Acme P")

    def test_a_single_market_variant_is_taken(self, idx):
        assert combos.match("Acme I", idx) == ("acme_i_china-7", "Acme I (China)")

    def test_a_single_other_variant_is_not_the_same_phone(self, idx):
        assert combos.match("Acme J", idx) == ["Acme J (2023)"]

    def test_two_market_variants_are_ambiguous(self, idx):
        assert combos.match("Acme K", idx) == ["Acme K (China)", "Acme K (India)"]

    def test_variant_name_itself_is_exact(self, idx):
        assert combos.match("Acme J (2023)", idx) == ("acme_j_2023-8", "Acme J (2023)")


class TestGsmarenaMatch:
    """The match of one row, and why a row is not matched."""

    def match(self, idx, brand, model):
        unmatched = []
        return combos.gsmarena_match(brand, model, idx, unmatched), unmatched

    def test_matched(self, idx):
        hit, unmatched = self.match(idx, "Acme", "Y2")
        assert hit == ("acme_y2-2", "Acme Y2") and not unmatched
        assert not combos.TOGGLED

    def test_matched_by_toggling_5g_is_recorded(self, idx):
        hit, _ = self.match(idx, "Acme", "X1")
        assert hit == ("acme_x1_5g-1", "Acme X1 5G")
        assert combos.TOGGLED == ["Acme X1 -> Acme X1 5G"]

    def test_not_found(self, idx):
        hit, unmatched = self.match(idx, "Acme", "Zzz")
        assert hit is None and unmatched == ["Acme Zzz -> not found"]

    def test_name_that_cannot_be_looked_up(self, idx):
        hit, unmatched = self.match(idx, "Realme", "某某")
        assert hit is None and unmatched == ["Realme 某某 -> not found"]

    def test_only_a_market_variant(self, idx):
        _, unmatched = self.match(idx, "Acme", "J")
        assert unmatched == [
            "Acme J -> only a market variant on GSMArena: Acme J (2023) "
            "(an alias if it is the same phone)"
        ]

    def test_ambiguous(self, idx):
        _, unmatched = self.match(idx, "Acme", "K")
        assert unmatched == ["Acme K -> ambiguous: Acme K (China), Acme K (India)"]

    @pytest.mark.usefixtures("idx")
    def test_second_candidate_name_is_tried(self):
        # 'MI 15' is tried as 'Xiaomi 15' first, then as 'Xiaomi MI 15'
        write_devices(combos.DEVICES.parent.parent, [("xiaomi_mi_15-1", "Xiaomi MI 15")])
        hit, _ = self.match(combos.device_index(), "Xiaomi", "MI 15")
        assert hit == ("xiaomi_mi_15-1", "Xiaomi MI 15")

    def test_duplicate_rows_are_reported_and_not_matched(self, idx):
        hit, unmatched = self.match(idx, "SONY", "Xperia 1 II XQ-AT52")
        assert hit is None
        assert unmatched == ["SONY Xperia 1 II XQ-AT52 -> same phone as 'Xperia 1 II XT-AT52'"]

    def test_hand_made_tables_are_what_the_readme_says(self):
        assert combos.DUPLICATE_ROWS[("VIVO", "Y52")] == "Y52 5G"
        assert combos.ALIASES["Apple iPhone Air"] == "Apple iPhone 17 Air"
        assert combos.BRANDS == {"POCO": "Xiaomi Poco", "Black Shark": "Xiaomi Black Shark"}


def doc(row, model, slug=None):
    """A document as one_row_per_phone() sees it."""
    out = {"brand": "Acme", "model": model, "source": {"row": row}}
    if slug:
        out.update(gsmarena_slug=slug, gsmarena_name="Acme " + model)
    return out


class TestOneRowPerPhone:
    """Where several rows match the same phone, the plain name keeps the match."""

    def run(self, models, slugs):
        rows = [{"model": m} for m in models]
        docs = [doc(i, m, s) for i, (m, s) in enumerate(zip(models, slugs), 1)]
        unmatched = []
        combos.one_row_per_phone(docs, rows, unmatched)
        return docs, unmatched

    def test_model_code_variant_loses_to_the_plain_name(self):
        docs, unmatched = self.run(["Xperia 1 V XQ-DQ72", "Xperia 1 V"], ["x-1", "x-1"])
        assert "gsmarena_slug" not in docs[0] and "gsmarena_name" not in docs[0]
        assert docs[1]["gsmarena_slug"] == "x-1"
        assert unmatched == ["Acme Xperia 1 V XQ-DQ72 -> same phone as row 2"]

    def test_chinese_remark_variant_loses(self):
        docs, _ = self.run(["Phone(3a) Pro(未上市)", "Phone(3a) Pro"], ["p-1", "p-1"])
        assert "gsmarena_slug" not in docs[0] and "gsmarena_slug" in docs[1]

    def test_cph_code_variant_loses(self):
        docs, _ = self.run(["Narzo 80", "Narzo 80 (CPH2765)"], ["n-1", "n-1"])
        assert "gsmarena_slug" in docs[0] and "gsmarena_slug" not in docs[1]

    def test_unique_matches_are_untouched(self):
        docs, unmatched = self.run(["A", "B"], ["a-1", "b-2"])
        assert all("gsmarena_slug" in d for d in docs) and not unmatched

    def test_no_single_plain_name_leaves_it_to_validation(self):
        docs, unmatched = self.run(["A XQ-AB12", "A XT-AB12"], ["a-1", "a-1"])
        assert all("gsmarena_slug" in d for d in docs) and not unmatched
        docs, unmatched = self.run(["A", "A "], ["a-1", "a-1"])  # two plain names
        assert all("gsmarena_slug" in d for d in docs) and not unmatched

    def test_rows_without_a_match_are_ignored(self):
        docs, unmatched = self.run(["A", "A XQ-AB12"], ["a-1", None])
        assert "gsmarena_slug" in docs[0] and not unmatched


class TestStaleEntries:
    """A hand-made table entry that no longer fits the list or GSMArena is an error."""

    def test_entries_that_fit_give_nothing(self, monkeypatch, idx):
        monkeypatch.setattr(combos, "DUPLICATE_ROWS", {("Acme", "Y2 Pro"): "Y2"})
        monkeypatch.setattr(combos, "ALIASES", {"Acme Old": "Acme Y2"})
        rows = [{"brand": " Acme", "model": "Y2  Pro"}, {"brand": "Acme", "model": "Y2"}]
        assert not combos.stale_entries(rows, idx)

    def test_duplicate_row_or_its_partner_missing_from_the_list(self, monkeypatch, idx):
        monkeypatch.setattr(combos, "DUPLICATE_ROWS", {("Acme", "Y2 Pro"): "Y2"})
        monkeypatch.setattr(combos, "ALIASES", {})
        rows = [{"brand": "Acme", "model": "Y2"}]
        assert combos.stale_entries(rows, idx) == [
            "DUPLICATE_ROWS: Acme Y2 Pro is not in the list any more"
        ]
        assert combos.stale_entries([], idx) == [
            "DUPLICATE_ROWS: Acme Y2 Pro is not in the list any more",
            "DUPLICATE_ROWS: Acme Y2 is not in the list any more",
        ]

    def test_alias_target_that_is_not_a_gsmarena_name_any_more(self, monkeypatch, idx):
        monkeypatch.setattr(combos, "DUPLICATE_ROWS", {})
        monkeypatch.setattr(combos, "ALIASES", {"Acme Old": "Acme Gone", "Acme Ok": "Acme Y2"})
        assert combos.stale_entries([], idx) == [
            "ALIASES: 'Acme Old' -> 'Acme Gone', which is not a GSMArena name any more"
        ]

    def test_rows_that_are_not_even_text_are_skipped(self, monkeypatch, idx):
        monkeypatch.setattr(combos, "DUPLICATE_ROWS", {("Acme", "Y2"): "Y2"})
        monkeypatch.setattr(combos, "ALIASES", {})
        rows = [{"brand": None, "model": "Y2"}, {"model": "Y2"}, {"brand": "Acme", "model": 3}]
        assert len(combos.stale_entries(rows, idx)) == 2  # both names of the pair

"""Combos documents: the Pydantic models of combo_models.py."""

# pylint: disable=missing-function-docstring  # the test names say what they check

import copy

import pytest
from pydantic import ValidationError

from src.parsers.combo_models import Capabilities, Combo, Operator, PhoneCombos, SupportedCombo
from tests.parsers.listing_fixtures import DOWNLOADED_AT, OTHER_SHA

SOURCE = {
    "file": "combos/phone-combo-data.js",
    "url": "https://example.test/phone-combo-data.js",
    "sheet": "list.xlsx",
    "updated": "2026-11-11",
    "row": 1,
    "sha256": OTHER_SHA,
    "downloaded_at": DOWNLOADED_AT,
}
DOC = {"_schema": "phones.combos/2", "brand": "Acme", "model": "One", "source": SOURCE}


def doc(**changes):
    """A valid document with `changes` applied."""
    out = copy.deepcopy(DOC)
    out.update(changes)
    return out


def invalid(model, value, match=None):
    """Assert that `value` is rejected by `model`."""
    with pytest.raises(ValidationError, match=match):
        model.model_validate(value)


class TestPhoneCombos:
    """One phone of the list."""

    def test_minimal_document_round_trips(self):
        out = PhoneCombos.model_validate(DOC).model_dump(by_alias=True, exclude_none=True)
        assert out == DOC

    def test_full_document_round_trips(self):
        full = doc(
            gsmarena_slug="acme_one-1",
            gsmarena_name="Acme One",
            soc="Dimensity",
            note="n",
            nr_fr2="no",
            capabilities={
                "lte_ca_max": 5,
                "nr_nsa": "yes",
                "nr_bands": [1, 78],
                "nr_ca_intra": True,
                "nr_ca_inter": True,
                "endc_combos": [{"nr": [78], "lte_cc": 5}, {"nr": [1, 78]}],
            },
            operators={
                "cht": {
                    "lte_ca": "yes",
                    "lte_ca_max": 5,
                    "nr_nsa": "partial",
                    "endc": "to_check",
                    "endc_combos": [{"nr": [78, 78], "lte_cc": 4, "supported": False}],
                    "endc_other": ["(remark)"],
                },
                "fet": {},
            },
        )
        assert PhoneCombos.model_validate(full).model_dump(by_alias=True, exclude_none=True) == full

    def test_schema_version(self):
        invalid(PhoneCombos, doc(_schema="phones.combos/1"))
        invalid(PhoneCombos, {k: v for k, v in DOC.items() if k != "_schema"})

    @pytest.mark.parametrize(
        "changes",
        [
            {"brand": ""},
            {"model": ""},
            {"gsmarena_slug": "no-id-at-the-end"},
            {"gsmarena_slug": "../x-1"},
            {"nr_fr2": "maybe"},
            {"unexpected": 1},
            {"note": None},
            {"soc": ""},
        ],
    )
    def test_invalid(self, changes):
        invalid(PhoneCombos, doc(**changes))

    @pytest.mark.parametrize(
        "changes",
        [
            {"file": "combos/other.js"},
            {"updated": "2026/11/11"},
            {"row": 0},
            {"sha256": "abc"},
            {"downloaded_at": "2026-11-17"},
            {"url": ""},
        ],
    )
    def test_invalid_source(self, changes):
        invalid(PhoneCombos, doc(source={**SOURCE, **changes}))

    @pytest.mark.parametrize("word", ["yes", "no", "partial", "to_check"])
    def test_support_words(self, word):
        assert PhoneCombos.model_validate(doc(nr_fr2=word)).nr_fr2 == word


class TestCombo:
    """One EN-DC combo."""

    def test_valid(self):
        combo = Combo.model_validate({"nr": [78, 28], "lte_cc": 3, "supported": True})
        assert combo.nr == [78, 28]

    def test_repeated_band_is_intra_band_nr_ca(self):
        assert Combo.model_validate({"nr": [78, 78], "supported": True}).nr == [78, 78]

    @pytest.mark.parametrize(
        "value",
        [
            {"nr": [], "supported": True},
            {"nr": [0], "supported": True},
            {"nr": [513], "supported": True},
            {"nr": [78]},  # supported is required
            {"nr": [78], "supported": True, "lte_cc": 0},
            {"supported": True},
        ],
    )
    def test_invalid(self, value):
        invalid(Combo, value)

    def test_lte_cc_is_optional_and_never_null(self):
        assert Combo.model_validate({"nr": [78], "supported": False}).lte_cc is None
        invalid(Combo, {"nr": [78], "supported": False, "lte_cc": None}, "null not allowed")


class TestOperator:
    """What a phone does on one operator's network."""

    def test_everything_is_optional(self):
        assert Operator.model_validate({}).model_dump(exclude_none=True) == {}

    @pytest.mark.parametrize(
        "value",
        [
            {"lte_ca_max": 1},  # aggregation needs at least 2 carriers
            {"lte_ca": "sometimes"},
            {"endc_combos": []},  # absent, not empty
            {"endc_other": [""]},
            {"endc_combos": [{"nr": [78]}]},
        ],
    )
    def test_invalid(self, value):
        invalid(Operator, value)


class TestCapabilities:
    """The best of the three operators; only what is supported."""

    def test_everything_is_optional(self):
        assert Capabilities.model_validate({}).model_dump(exclude_none=True) == {}

    @pytest.mark.parametrize(
        "value",
        [
            {"nr_nsa": "no"},  # only what is supported is listed
            {"nr_nsa": "to_check"},
            {"nr_ca_intra": False},
            {"nr_ca_inter": False},
            {"nr_bands": []},
            {"lte_ca_max": 1},
            {"endc_combos": []},
        ],
    )
    def test_invalid(self, value):
        invalid(Capabilities, value)

    def test_partial_nsa(self):
        assert Capabilities.model_validate({"nr_nsa": "partial"}).nr_nsa == "partial"

    def test_supported_combo_has_no_supported_flag(self):
        assert SupportedCombo.model_validate({"nr": [78]}).lte_cc is None
        invalid(SupportedCombo, {"nr": [78], "supported": True})

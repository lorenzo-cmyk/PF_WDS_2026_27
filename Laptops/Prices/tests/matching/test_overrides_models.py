"""overrides.tsv, and the match document's model (overrides.py, models.py)."""

# pylint: disable=missing-function-docstring  # the test names say what they check

import copy

import pytest
from pydantic import ValidationError

from src.matching.models import Match
from src.matching.overrides import Override, OverridesError, load_overrides


def test_overrides_are_read_with_their_notes(tmp_path):
    path = tmp_path / "overrides.tsv"
    path.write_text(
        "# a comment\n\n12\t100\tchecked by hand\n13\tnone\t\n14\t200\n", encoding="utf-8"
    )
    assert load_overrides(path) == {
        12: Override(100, "checked by hand"),
        13: Override(None, ""),
        14: Override(200, ""),
    }


def test_no_file_is_no_overrides(tmp_path):
    assert not load_overrides(tmp_path / "missing.tsv")


@pytest.mark.parametrize(
    "line, words",
    [
        ("x\t100", "expected"),
        ("12", "expected"),
        ("12\tabc", "not a notebookcheck id"),
        ("12\t1\n12\t2", "twice"),
    ],
)
def test_a_malformed_overrides_file_names_the_line(tmp_path, line, words):
    path = tmp_path / "overrides.tsv"
    path.write_text(line + "\n", encoding="utf-8")
    with pytest.raises(OverridesError, match=words):
        load_overrides(path)


MATCH = {
    "_schema": "idealo.match/1",
    "snapshot": "2026-11-29",
    "idealo_id": 1,
    "name": "Lenovo ThinkPad E14 G6",
    "brand": "Lenovo",
    "status": "matched",
    "method": "algorithm",
    "nbc_id": 100,
    "url": "https://www.notebookcheck.net/Lenovo-ThinkPad-E14-G6.100.0.html",
    "nbc_name": "Lenovo ThinkPad E14 G6",
    "nbc_date": "2025-06-01",
    "confidence": "high",
    "score": 7.5,
    "facts": [{"name": "inches", "idealo": 14, "notebookcheck": 14.0, "agrees": True}],
}


def with_changes(**changes):
    doc = copy.deepcopy(MATCH)
    doc.update(changes)
    return doc


def test_a_valid_match_survives_the_model_unchanged():
    assert Match.model_validate(MATCH).model_dump(by_alias=True, exclude_none=True) == MATCH


@pytest.mark.parametrize(
    "changes",
    [
        {"nbc_id": None},  # matched without an id
        {"url": None},
        {"status": "ambiguous"},  # an id on a product that is not matched
        {"status": "ambiguous", "nbc_id": None, "url": None},  # ... and a confidence
        {"status": "unmatched", "nbc_id": None, "url": None, "confidence": None},  # no reason
        {"url": "https://example.com/x.1.0.html"},
        {"extra": 1},
        {"score": None},  # null is not "absent"
        {"facts": [{"name": "colour", "idealo": 1, "notebookcheck": 1, "agrees": True}]},
    ],
)
def test_an_invalid_match(changes):
    with pytest.raises(ValidationError):
        Match.model_validate(with_changes(**changes))


def test_an_unmatched_product_by_a_person_needs_no_reason():
    doc = with_changes(status="unmatched", method="override")
    for key in ("nbc_id", "url", "confidence", "nbc_name", "nbc_date", "score", "facts"):
        doc.pop(key)
    assert Match.model_validate(doc).status == "unmatched"

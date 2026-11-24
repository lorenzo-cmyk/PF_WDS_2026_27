"""overrides.tsv and the document of a match (overrides.py, models.py)."""

# pylint: disable=missing-function-docstring  # the test names say what they check

import copy

import pytest
from pydantic import ValidationError

from src.matching.models import Match
from src.matching.overrides import Override, OverridesError, load_overrides

MATCH = {
    "_schema": "idealo.match/1",
    "snapshot": "2026-11-20",
    "idealo_id": 100,
    "name": "Acme Phone 1",
    "brand": "Acme",
    "status": "matched",
    "method": "algorithm",
    "gsmarena_id": 1,
    "slug": "acme_phone_1-1",
    "gsmarena_name": "Acme Phone 1",
    "confidence": "high",
    "memory": {"ram_gb": 8, "storage_gb": 256},
    "score": 11.5,
}


def test_overrides_are_read_with_comments_and_notes(tmp_path):
    path = tmp_path / "overrides.tsv"
    path.write_text("# a comment\n\n100\t5\tthe same phone\n101\tnone\n102\t7\n", encoding="utf-8")
    assert load_overrides(path) == {
        100: Override(5, "the same phone"),
        101: Override(None, ""),
        102: Override(7, ""),
    }


def test_no_file_is_no_overrides(tmp_path):
    assert not load_overrides(tmp_path / "missing.tsv")


@pytest.mark.parametrize(
    "line, complaint",
    [
        ("abc\t5", "expected"),
        ("100", "expected"),
        ("100\tmaybe", "not a gsmarena id"),
        ("100\t5\n100\t6", "twice"),
    ],
)
def test_a_bad_overrides_file_says_where(tmp_path, line, complaint):
    path = tmp_path / "overrides.tsv"
    path.write_text(line + "\n", encoding="utf-8")
    with pytest.raises(OverridesError, match=complaint):
        load_overrides(path)


def test_a_valid_match_document():
    assert Match.model_validate(MATCH).model_dump(by_alias=True, exclude_none=True) == MATCH
    storage_only = {**MATCH, "memory": {"storage_gb": 0.00390625}}  # GSMArena gives no RAM
    assert (
        Match.model_validate(storage_only).model_dump(by_alias=True, exclude_none=True)
        == storage_only
    )


def change(*drop, **changes):
    """MATCH with the `drop` fields removed (null is not allowed) and `changes` applied."""
    doc = copy.deepcopy(MATCH)
    for key in drop:
        del doc[key]
    doc.update(changes)
    return doc


NO_PHONE = ("gsmarena_id", "slug", "gsmarena_name", "confidence", "memory")


@pytest.mark.parametrize(
    "doc",
    [
        change("gsmarena_id"),  # matched without a phone
        change("slug"),
        change(status="ambiguous"),  # a phone without being matched
        change(*NO_PHONE, status="unmatched"),  # an unmatched product says why
        change("gsmarena_id", "slug", status="ambiguous"),  # a confidence without a match
        change("gsmarena_id", "slug", "confidence", status="ambiguous"),  # a memory without one
        change(memory={"ram_gb": 8}),  # no storage
        change(memory={"ram_gb": 0, "storage_gb": 256}),
        change(extra=1),
        change(method="robot"),
        change(facts=[{"name": "colour", "gsmarena": 1, "agrees": True}]),
    ],
)
def test_an_inconsistent_match_document(doc):
    with pytest.raises(ValidationError):
        Match.model_validate(doc)


def test_an_unmatched_product_by_override_needs_no_reason():
    doc = copy.deepcopy(MATCH)
    for key in ("gsmarena_id", "slug", "gsmarena_name", "confidence", "memory", "score"):
        del doc[key]
    doc.update(status="unmatched", method="override", note="not on GSMArena")
    assert Match.model_validate(doc).note == "not on GSMArena"

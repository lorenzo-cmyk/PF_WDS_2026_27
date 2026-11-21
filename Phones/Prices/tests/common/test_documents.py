"""What every stage does to its documents (common/documents.py)."""

# pylint: disable=missing-function-docstring  # the test names say what they check

from pydantic import BaseModel

from src.common.documents import prune, report_validation, validate


class Thing(BaseModel):  # pylint: disable=missing-class-docstring
    id: int
    name: str


def test_prune_drops_nulls_empties_and_false_flags():
    doc = {"a": None, "b": [], "c": {}, "d": False, "e": 0, "f": {"g": None, "h": 1}, "i": [None]}
    assert prune(doc, {"d"}) == {"e": 0, "f": {"h": 1}, "i": [None]}
    assert prune({"d": False}, set()) == {"d": False}  # only the listed flags


def test_validate_keeps_the_valid_and_names_the_others():
    docs = [{"id": 1, "name": "a"}, {"id": "x", "name": "b"}, {"id": 3, "name": "c"}]
    valid, errors = validate(docs, Thing, "thing")
    assert [d["id"] for d in valid] == [1, 3]
    assert len(errors) == 1 and errors[0].startswith("thing x:")


def test_validate_refuses_a_document_the_model_would_change():
    valid, errors = validate([{"id": "7", "name": "a"}], Thing, "thing")  # "7" would become 7
    assert errors == ["thing 7: changed by the model (types coerced?)"]
    assert valid == [{"id": 7, "name": "a"}]


def test_report_validation_says_how_many_and_that_nothing_was_written(capsys):
    assert report_validation([], "models") is False
    assert "validation errors (models): 0" in capsys.readouterr().out
    assert report_validation([f"e{i}" for i in range(25)], "models") is True
    out = capsys.readouterr().out
    assert "e19" in out and "e20" not in out and "nothing written" in out

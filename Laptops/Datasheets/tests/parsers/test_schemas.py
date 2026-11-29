"""The JSON Schemas generated from the models (src/schemas.py)."""

# pylint: disable=missing-function-docstring  # the test names say what they check

from src import schemas
from src.parsers.library_models import DOCUMENTS


def test_every_document_has_a_schema_file_that_is_up_to_date():
    files = schemas.schema_files()
    assert {path.name for path in files} == {
        f"{name}.schema.json" for name, _ in DOCUMENTS.values()
    }
    for path, content in files.items():
        assert path.read_text(encoding="utf-8") == content, f"{path.name}: run src.schemas"


def test_schemas_main_writes_then_checks(monkeypatch, tmp_path, capsys):
    monkeypatch.setattr(schemas, "SCHEMA_DIR", tmp_path / "schema")
    monkeypatch.setattr(schemas, "ROOT", tmp_path)
    assert schemas.main(["--check"]) == 1  # nothing written yet
    assert "out of date" in capsys.readouterr().out
    assert schemas.main([]) == 0
    assert len(list((tmp_path / "schema").glob("*.json"))) == 1
    assert schemas.main(["--check"]) == 0
    monkeypatch.setattr("sys.argv", ["schemas", "--check"])
    assert schemas.main() == 0


def test_optional_fields_are_not_nullable_in_the_schema():
    schema = schemas.schema_files()
    text = next(iter(schema.values()))
    assert '"null"' not in text and '"default": null' not in text

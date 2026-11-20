"""schema/ is generated from the models (src/parsers/schemas.py)."""

# pylint: disable=missing-function-docstring  # the test names say what they check

import json
import runpy
import sys

import pytest
from pydantic import Field

from src.parsers import schemas
from src.parsers.base_models import Model
from src.parsers.combo_models import PhoneCombos
from src.parsers.listing_models import Brand, ListingDevice, ListingPage
from tests.parsers.listing_fixtures import copy_sources, run_module

EXPECTED_FILES = {
    "brand.schema.json",
    "datasheet.schema.json",
    "listing-device.schema.json",
    "listing-page.schema.json",
    "phone-combos.schema.json",
}


def run(monkeypatch, *args):
    """schemas.main() as `python -m src.parsers.schemas ARGS` would run it."""
    monkeypatch.setattr("sys.argv", ["schemas", *args])
    return schemas.main()


@pytest.fixture(name="sandbox")
def sandbox_fixture(monkeypatch, tmp_path):
    """schemas.py writing into an empty tmp_path/schema instead of the repository's."""
    monkeypatch.setattr(schemas, "ROOT", tmp_path)
    monkeypatch.setattr(schemas, "SCHEMA_DIR", tmp_path / "schema")
    return tmp_path / "schema"


class TestCommittedSchemas:
    """The real, committed schema/ directory is read, never written."""

    def test_check_passes(self, monkeypatch, capsys):
        assert run(monkeypatch, "--check") == 0
        assert capsys.readouterr().out == ""

    def test_committed_files_are_exactly_the_generated_ones(self):
        assert {p.name for p in schemas.SCHEMA_DIR.glob("*.json")} == EXPECTED_FILES
        assert {p.name for p in schemas.schema_files()} == EXPECTED_FILES

    def test_committed_files_are_the_generated_content(self):
        for path, content in schemas.schema_files().items():
            assert path.read_text(encoding="utf-8") == content


class TestAsAModule:
    """`python -m src.parsers.schemas --check` against the committed schema/ (read only)."""

    def test_check_exits_0(self, monkeypatch):
        monkeypatch.setattr("sys.argv", ["schemas", "--check"])
        monkeypatch.delitem(sys.modules, "src.parsers.schemas")  # runpy warns about a re-run
        with pytest.raises(SystemExit) as stop:
            runpy.run_module("src.parsers.schemas", run_name="__main__")
        assert stop.value.code == 0

    def test_check_exits_1_when_out_of_date(self, tmp_path):
        # a copy of the source tree with no schema/: every file is out of date
        project = copy_sources(tmp_path / "project")
        done = run_module(project, "src.parsers.schemas", "--check")
        assert done.returncode == 1
        assert done.stdout.count("is out of date") == len(EXPECTED_FILES)
        assert not (project / "schema").exists()

    def test_without_check_it_writes_schema_in_the_copy(self, tmp_path):
        project = copy_sources(tmp_path / "project")
        done = run_module(project, "src.parsers.schemas")
        assert done.returncode == 0
        written = {p.name: p.read_text(encoding="utf-8") for p in (project / "schema").iterdir()}
        committed = {p.name: p.read_text(encoding="utf-8") for p in schemas.SCHEMA_DIR.iterdir()}
        assert written == committed


class TestWriting:
    """Without --check the files are (re)written, and only when they differ."""

    def test_writes_every_schema_into_a_new_directory(self, monkeypatch, sandbox, capsys):
        assert run(monkeypatch) == 0
        assert {p.name for p in sandbox.iterdir()} == EXPECTED_FILES
        out = capsys.readouterr().out.splitlines()
        assert sorted(out) == sorted(f"wrote schema/{n}" for n in EXPECTED_FILES)
        for path in sandbox.iterdir():
            doc = json.loads(path.read_text(encoding="utf-8"))
            assert doc["$schema"] == "https://json-schema.org/draft/2020-12/schema"

    @pytest.mark.usefixtures("sandbox")
    def test_second_run_writes_nothing_and_check_then_passes(self, monkeypatch, capsys):
        run(monkeypatch)
        capsys.readouterr()
        assert run(monkeypatch) == 0
        assert capsys.readouterr().out == ""
        assert run(monkeypatch, "--check") == 0

    def test_rewrites_a_changed_file(self, monkeypatch, sandbox, capsys):
        run(monkeypatch)
        capsys.readouterr()
        brand = sandbox / "brand.schema.json"
        brand.write_text("{}\n", encoding="utf-8")
        assert run(monkeypatch) == 0
        assert capsys.readouterr().out == "wrote schema/brand.schema.json\n"
        assert (
            json.loads(brand.read_text(encoding="utf-8"))["$id"]
            == "urn:gsmarena-datasheets:brand:2"
        )


class TestCheck:
    """--check writes nothing and fails when schema/ is out of date."""

    def test_missing_files_are_out_of_date_and_not_created(self, monkeypatch, sandbox, capsys):
        assert run(monkeypatch, "--check") == 1
        out = capsys.readouterr().out.splitlines()
        assert len(out) == len(EXPECTED_FILES)
        assert all(
            line.endswith("is out of date: run python -m src.parsers.schemas") for line in out
        )
        assert not sandbox.exists()

    def test_names_only_the_stale_file(self, monkeypatch, sandbox, capsys):
        run(monkeypatch)
        capsys.readouterr()
        stale = sandbox / "phone-combos.schema.json"
        stale.write_text(stale.read_text(encoding="utf-8") + " ", encoding="utf-8")
        assert run(monkeypatch, "--check") == 1
        out = capsys.readouterr().out
        assert out.splitlines() == [
            "schema/phone-combos.schema.json is out of date: run python -m src.parsers.schemas"
        ]
        assert stale.read_text(encoding="utf-8").endswith(" ")  # --check does not repair


class TestJsonSchema:
    """The exported documents: optional means absent, never null."""

    @pytest.mark.parametrize(
        "model, title",
        [
            (Brand, "brand:2"),
            (ListingPage, "listing-page:1"),
            (ListingDevice, "listing-device:4"),
            (PhoneCombos, "phone-combos:2"),
        ],
    )
    def test_id_comes_from_the_model_title(self, model, title):
        doc = schemas.json_schema(model)
        assert doc["$id"] == f"urn:gsmarena-datasheets:{title}"
        assert doc["$schema"] == "https://json-schema.org/draft/2020-12/schema"
        assert "_schema" in doc["properties"]  # by_alias: the alias, not schema_

    def test_id_drops_the_gsmarena_prefix_and_turns_the_slash_into_a_colon(self):
        class Titled(Model):
            """Test."""

            model_config = {"title": "gsmarena.thing/9", "extra": "forbid"}

        assert schemas.json_schema(Titled)["$id"] == "urn:gsmarena-datasheets:thing:9"

    def test_no_null_branches_and_no_null_defaults_anywhere(self):
        for content in schemas.schema_files().values():
            assert '"null"' not in content
            assert '"default": null' not in content

    def test_optional_fields_are_not_required(self):
        doc = schemas.json_schema(PhoneCombos)
        assert "gsmarena_slug" not in doc["required"]
        assert {"_schema", "brand", "model", "source"} <= set(doc["required"])

    def test_no_generated_titles_on_fields(self):
        class Plain(Model):
            """Test."""

            model_config = {"title": "x/1", "extra": "forbid"}
            some_field: int | None = Field(None, description="d")

        prop = schemas.json_schema(Plain)["properties"]["some_field"]
        assert "title" not in prop
        assert prop == {"type": "integer", "description": "d"}

    def test_non_null_default_is_kept(self):
        class WithDefault(Model):
            """Test."""

            model_config = {"title": "x/1", "extra": "forbid"}
            n: int = 3

        assert schemas.json_schema(WithDefault)["properties"]["n"]["default"] == 3

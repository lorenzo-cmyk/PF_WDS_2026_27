"""`python -m src.parsers.combos`: documents, report, exit status (README, "Parsers":
validation failure or a row that cannot be read -> nothing written, exit 1; a value not
known -> exit 1; phones not matched -> listed, exit 0)."""

# pylint: disable=missing-function-docstring  # the test names say what they check

import json
import sys

import pytest

from src.parsers import combos
from tests.parsers.listing_fixtures import (
    DOWNLOADED_AT,
    OTHER_SHA,
    combo_row,
    copy_sources,
    point_combos_at,
    read_jsonl,
    run_module,
    write_combos,
    write_devices,
)

GSMARENA = [("acme_one-1", "Acme One"), ("acme_two_5g-2", "Acme Two 5G")]
META = {"url": "https://example.test/x.js", "downloaded_at": DOWNLOADED_AT, "sha256": OTHER_SHA}


@pytest.fixture(name="data")
def data_fixture(monkeypatch, tmp_path):
    """tmp_path/data with a combos list of two Acme phones and the parsed devices.
    The hand-made tables are emptied (the real ones name phones of the real list)."""
    data = point_combos_at(monkeypatch, tmp_path)
    monkeypatch.setattr(combos, "ALIASES", {})
    monkeypatch.setattr(combos, "DUPLICATE_ROWS", {})
    write_devices(data, GSMARENA)
    write_combos(data, [combo_row("Acme", "One"), combo_row("Acme", "Two")])
    return data


def run(capsys, *argv, monkeypatch=None):
    """main() -> (exit status, printed text)."""
    if monkeypatch is not None:
        monkeypatch.setattr(sys, "argv", ["combos", *argv])
    status = combos.main()
    return status, capsys.readouterr().out


def out_docs(data):
    """The documents written by the parser."""
    return read_jsonl(data / "parsed" / "combos.jsonl")


class TestRowDoc:
    """One document per row, before the GSMArena match."""

    def make(self, row, i=3):
        problems = []
        source = {"file": "combos/phone-combo-data.js"}
        return combos.row_doc(i, row, source, problems), problems

    def test_fields(self):
        doc, problems = self.make(combo_row(brand=" Acme ", model="One  Pro", note=" n "))
        assert not problems
        assert doc["_schema"] == "phones.combos/2"
        assert (doc["brand"], doc["model"], doc["soc"], doc["note"]) == (
            "Acme",
            "One Pro",
            "Dimensity 8300",
            "n",
        )
        assert doc["nr_fr2"] == "no"
        assert doc["source"] == {"file": "combos/phone-combo-data.js", "row": 3}
        cht = doc["operators"]["cht"]
        assert (cht["lte_ca"], cht["lte_ca_max"], cht["nr_nsa"]) == ("yes", 5, "yes")
        assert cht["endc_combos"] == [
            {"nr": [78], "supported": True, "lte_cc": 5},
            {"nr": [1], "supported": True, "lte_cc": 5},
        ]
        assert doc["operators"]["fet"]["endc"] == "to_check"

    def test_capabilities_are_computed_from_the_operators(self):
        doc, _ = self.make(combo_row())
        caps = doc["capabilities"]
        assert caps["lte_ca_max"] == 5
        assert caps["nr_nsa"] == "yes"
        assert caps["nr_bands"] == [1, 78]
        assert caps["nr_ca_intra"] is True and caps["nr_ca_inter"] is None
        assert caps["endc_combos"] == [
            {"nr": [1], "lte_cc": 5},
            {"nr": [78], "lte_cc": 5},
            {"nr": [78, 78], "lte_cc": 4},
        ]

    def test_empty_text_cells_become_none(self):
        doc, _ = self.make(combo_row(soc=" ", note="", nrFr2=""))
        assert doc["soc"] is None and doc["note"] is None and doc["nr_fr2"] is None

    def test_unknown_values_are_reported_with_their_position(self):
        doc, problems = self.make(combo_row(nrFr2="???", nrNsa__fet="也許"))
        assert problems == [
            "row 3 Acme One nrNsa fet: unknown value '也許'",
            "row 3 Acme One nrFr2: unknown value '???'",
        ]
        assert doc["nr_fr2"] is None

    def test_missing_column_raises(self):
        row = combo_row()
        del row["lte"]["twm"]
        with pytest.raises(KeyError):
            self.make(row)


class TestParse:
    """The whole list -> documents, with the GSMArena match."""

    def parse(self, rows):
        """combos.parse() -> (documents, problems, unmatched, errors)."""
        problems, unmatched, errors = [], [], []
        list_data = {"source": "sheet.xlsx", "updated": "2026/11/11", "rows": rows}
        docs = combos.parse(list_data, META, problems, unmatched, errors)
        return docs, problems, unmatched, errors

    @pytest.mark.usefixtures("data")
    def test_documents_carry_the_match_and_the_source(self):
        docs, problems, unmatched, errors = self.parse(
            [combo_row("Acme", "One"), combo_row("Acme", "Two")]
        )
        assert (problems, unmatched, errors) == ([], [], [])
        assert [(d["gsmarena_slug"], d["gsmarena_name"]) for d in docs] == [
            ("acme_one-1", "Acme One"),
            ("acme_two_5g-2", "Acme Two 5G"),
        ]
        assert docs[1]["source"] == {
            "file": "combos/phone-combo-data.js",
            "url": "https://example.test/x.js",
            "sheet": "sheet.xlsx",
            "updated": "2026-11-11",
            "sha256": OTHER_SHA,
            "downloaded_at": DOWNLOADED_AT,
            "row": 2,
        }
        assert combos.TOGGLED == ["Acme Two -> Acme Two 5G"]

    @pytest.mark.usefixtures("data")
    def test_documents_are_pruned(self):
        (doc,), *_ = self.parse([combo_row("Acme", "One", soc="", note="", endc__fet="")])
        assert "soc" not in doc and "note" not in doc
        assert "endc" not in doc["operators"]["fet"]  # empty cell: absent, not null

    @pytest.mark.usefixtures("data")
    def test_unmatched_phone_has_no_slug(self):
        (doc,), _, unmatched, _ = self.parse([combo_row("Acme", "Unknown")])
        assert "gsmarena_slug" not in doc and "gsmarena_name" not in doc
        assert unmatched == ["Acme Unknown -> not found"]

    @pytest.mark.parametrize(
        "damage",
        [
            lambda r: r.pop("brand"),
            lambda r: r.pop("endc"),
            lambda r: r.update(brand=None),
            lambda r: r.update(model=7),
            lambda r: r["lte"].update(cht=5),
            lambda r: r.update(nrNsa=None),
        ],
    )
    @pytest.mark.usefixtures("data")
    def test_a_row_that_cannot_be_read_is_an_error_and_the_others_carry_on(self, damage):
        bad = combo_row("Acme", "Two")
        damage(bad)
        docs, _, _, errors = self.parse([combo_row("Acme", "One"), bad])
        assert [d["model"] for d in docs] == ["One"]
        assert len(errors) == 1 and errors[0].startswith("row 2: cannot be read (")

    @pytest.mark.usefixtures("data")
    def test_rows_matching_the_same_phone_keep_only_the_plain_name(self):
        docs, _, unmatched, _ = self.parse(
            [combo_row("Acme", "One XQ-AB12"), combo_row("Acme", "One")]
        )
        assert [("gsmarena_slug" in d) for d in docs] == [False, True]
        assert unmatched == ["Acme One XQ-AB12 -> same phone as row 2"]

    @pytest.mark.usefixtures("data")
    def test_stale_hand_made_entries_are_errors(self, monkeypatch):
        monkeypatch.setattr(combos, "DUPLICATE_ROWS", {("Acme", "Gone"): "One"})
        monkeypatch.setattr(combos, "ALIASES", {"Acme Old": "Acme Vanished"})
        _, _, _, errors = self.parse([combo_row("Acme", "One")])
        assert errors == [
            "DUPLICATE_ROWS: Acme Gone is not in the list any more",
            "ALIASES: 'Acme Old' -> 'Acme Vanished', which is not a GSMArena name any more",
        ]

    @pytest.mark.usefixtures("data")
    def test_duplicate_row_is_not_matched_and_named(self, monkeypatch):
        monkeypatch.setattr(combos, "DUPLICATE_ROWS", {("Acme", "One Pro"): "One"})
        docs, _, unmatched, errors = self.parse(
            [combo_row("Acme", "One Pro"), combo_row("Acme", "One")]
        )
        assert not errors
        assert [("gsmarena_slug" in d) for d in docs] == [False, True]
        assert unmatched == ["Acme One Pro -> same phone as 'One'"]


class TestValidate:
    """Documents must survive the model unchanged, and a phone is matched by one row."""

    def docs(self, rows):
        parsed = combos.parse(
            {"source": "s", "updated": "2026/11/11", "rows": rows}, META, [], [], []
        )
        return parsed

    @pytest.mark.usefixtures("data")
    def test_valid(self):
        docs = self.docs([combo_row("Acme", "One")])
        out, errors = combos.validate(docs)
        assert not errors
        assert out == docs

    @pytest.mark.usefixtures("data")
    def test_two_rows_matched_to_one_phone(self):
        docs = self.docs([combo_row("Acme", "One"), combo_row("Acme", "One 5G")])
        # both match 'Acme One': neither is a variant spelling, so validate() reports it
        out, errors = combos.validate(docs)
        assert errors == ["acme_one-1 matched by rows 1, 2"]
        assert len(out) == 2

    @pytest.mark.usefixtures("data")
    def test_model_rejection_is_reported_by_row(self):
        docs = self.docs([combo_row("Acme", "One")])
        docs[0]["operators"]["cht"]["lte_ca"] = "maybe"
        out, errors = combos.validate(docs)
        assert not out and len(errors) == 1 and errors[0].startswith("row 1: ")

    @pytest.mark.usefixtures("data")
    def test_null_is_rejected(self):
        docs = self.docs([combo_row("Acme", "One")])
        docs[0]["note"] = None
        _, errors = combos.validate(docs)
        assert len(errors) == 1 and "null not allowed" in errors[0]

    @pytest.mark.usefixtures("data")
    def test_coerced_document_is_an_error(self):
        docs = self.docs([combo_row("Acme", "One")])
        docs[0]["source"]["row"] = 1.0
        _, errors = combos.validate(docs)
        assert errors == ["row 1.0: changed by the model (types coerced?)"]


class TestMainCleanRun:
    """A consistent list is written and reported."""

    def test_exit_0_and_documents_written(self, data, capsys):
        status, out = run(capsys)
        assert status == 0
        assert "phones 2 (list updated 2026/11/11)" in out
        assert "written to data/parsed/combos.jsonl" in out
        assert "unknown values (lost): 0, warnings: 0" in out
        assert "matched to GSMArena: 2, not matched: 0" in out
        docs = out_docs(data)
        assert [d["gsmarena_slug"] for d in docs] == ["acme_one-1", "acme_two_5g-2"]
        assert docs[0]["capabilities"]["lte_ca_max"] == 5

    def test_only_the_combos_file_is_written(self, data, capsys):
        run(capsys)
        assert sorted(p.name for p in (data / "parsed").iterdir()) == [
            "combos.jsonl",
            "devices.jsonl",
        ]

    def test_chinese_text_is_written_as_is(self, data, capsys):
        write_combos(data, [combo_row("Acme", "One", note="備註：測試")])
        run(capsys)
        assert "備註：測試" in (data / "parsed" / "combos.jsonl").read_text(encoding="utf-8")

    @pytest.mark.usefixtures("data")
    def test_toggled_rows_are_counted_and_listed_on_request(self, capsys, monkeypatch):
        _, out = run(capsys, monkeypatch=monkeypatch)
        assert "matched by adding or removing '5G' in the name: 1 (--show-toggled)" in out
        assert "Acme Two -> Acme Two 5G" not in out
        monkeypatch.setattr(combos, "TOGGLED", [])
        _, out = run(capsys, "--show-toggled", monkeypatch=monkeypatch)
        assert "   Acme Two -> Acme Two 5G" in out

    def test_unmatched_phones_are_listed_and_do_not_fail(self, data, capsys):
        write_combos(data, [combo_row("Acme", "One"), combo_row("Acme", "Mystery")])
        status, out = run(capsys)
        assert status == 0
        assert "matched to GSMArena: 1, not matched: 1" in out
        assert "   Acme Mystery -> not found" in out
        assert len(out_docs(data)) == 2  # still written, without a slug
        assert "gsmarena_slug" not in out_docs(data)[1]

    def test_remarks_and_not_understood_items_are_warnings_not_losses(self, data, capsys):
        write_combos(data, [combo_row("Acme", "One", endc__cht="n78+LTE 4CA\nnonsense")])
        status, out = run(capsys)
        assert status == 0
        assert "unknown values (lost): 0, warnings: 1" in out
        assert "EN-DC item not understood: 'nonsense'" in out
        assert out_docs(data)[0]["operators"]["cht"]["endc_other"] == ["nonsense"]

    def test_rerun_replaces_the_file(self, data, capsys):
        run(capsys)
        write_combos(data, [combo_row("Acme", "One")])
        run(capsys)
        assert len(out_docs(data)) == 1
        assert not list((data / "parsed").glob("*.part"))


class TestMainFailures:
    """Exit status 1: nothing written, or a value lost."""

    def test_unknown_value_is_lost_exit_1_but_written(self, data, capsys):
        write_combos(data, [combo_row("Acme", "One", nrFr2="可能")])
        status, out = run(capsys)
        assert status == 1
        assert "unknown values (lost): 1, warnings: 0" in out
        assert "written to data/parsed/combos.jsonl" in out
        assert "nrFr2" not in out_docs(data)[0]

    def test_row_that_cannot_be_read_writes_nothing(self, data, capsys):
        bad = combo_row("Acme", "Two")
        del bad["nrFr2"]
        write_combos(data, [combo_row("Acme", "One"), bad])
        status, out = run(capsys)
        assert status == 1
        assert "errors: 1, nothing written" in out
        assert "row 2: cannot be read (KeyError" in out
        assert not (data / "parsed" / "combos.jsonl").exists()

    def test_stale_alias_or_duplicate_row_writes_nothing(self, data, capsys, monkeypatch):
        monkeypatch.setattr(combos, "ALIASES", {"Acme Old": "Acme Vanished"})
        monkeypatch.setattr(combos, "DUPLICATE_ROWS", {("Acme", "Gone"): "One"})
        status, out = run(capsys)
        assert status == 1
        assert "errors: 2, nothing written" in out
        assert "DUPLICATE_ROWS: Acme Gone is not in the list any more" in out
        assert "ALIASES: 'Acme Old' -> 'Acme Vanished'" in out
        assert not (data / "parsed" / "combos.jsonl").exists()

    def test_validation_error_writes_nothing_and_keeps_the_old_file(self, data, capsys):
        (data / "parsed" / "combos.jsonl").write_text("previous\n", encoding="utf-8")
        write_combos(data, [combo_row("Acme", "One"), combo_row("Acme", "One 5G")])
        status, out = run(capsys)
        assert status == 1
        assert "acme_one-1 matched by rows 1, 2" in out
        assert (data / "parsed" / "combos.jsonl").read_text(encoding="utf-8") == "previous\n"

    def test_at_most_20_errors_are_printed_each_cut_to_400_chars(self, data, capsys):
        rows = []
        for n in range(25):
            row = combo_row("Acme", f"X{n}")
            del row["lte"]
            rows.append(row)
        write_combos(data, rows)
        status, out = run(capsys)
        assert status == 1
        assert "errors: 25, nothing written" in out
        assert out.count("cannot be read") == 20

    def test_missing_combos_file_names_the_command_to_run(self, data, capsys):
        (data / "combos" / "phone-combo-data.js").unlink()
        status, out = run(capsys)
        assert status == 1
        assert (
            "data/combos/phone-combo-data.js is missing: "
            "run uv run python -m src.scraper combos first" in out
        )

    def test_missing_parsed_devices_names_the_listings_parser(self, data, capsys):
        (data / "parsed" / "devices.jsonl").unlink()
        status, out = run(capsys)
        assert status == 1
        assert "data/parsed/devices.jsonl is missing: run src.parsers.listings first" in out

    def test_the_combos_list_is_checked_first_and_nothing_is_created(
        self, tmp_path, monkeypatch, capsys
    ):
        point_combos_at(monkeypatch, tmp_path)
        status, out = run(capsys)
        assert status == 1
        assert out.count("is missing: run") == 1 and "phone-combo-data.js" in out
        assert not (tmp_path / "data").exists()

    def test_unreadable_list_raises(self, data):
        (data / "combos" / "phone-combo-data.js").write_text("not a list", encoding="utf-8")
        with pytest.raises(ValueError):
            combos.main()


class TestLoad:
    """The JS file is an object literal, which is JSON."""

    def test_load(self, data):
        write_combos(data, [combo_row()], updated="2026/01/02")
        loaded, sidecar = combos.load()
        assert loaded["updated"] == "2026/01/02" and len(loaded["rows"]) == 1
        assert sidecar["sha256"] == OTHER_SHA

    def test_text_around_the_object_is_ignored(self, data):
        (data / "combos" / "phone-combo-data.js").write_text(
            '// comment\nwindow.x = {"updated": "a", "rows": []};\n', encoding="utf-8"
        )
        loaded, _ = combos.load()
        assert loaded == {"updated": "a", "rows": []}

    def test_missing_sidecar(self, data):
        (data / "combos" / "phone-combo-data.json").unlink()
        with pytest.raises(FileNotFoundError):
            combos.load()


class TestReport:
    """What report() prints and what it returns."""

    def test_lost_values_are_returned_and_counted(self, capsys, monkeypatch):
        monkeypatch.setattr(combos, "TOGGLED", [])
        monkeypatch.setattr(sys, "argv", ["combos"])
        problems = [
            "row 1 x nrFr2: unknown value 'q'",
            "row 1 x endc cht: EN-DC item not understood: 'z'",
        ]
        lost = combos.report([{}, {}, {}], problems, ["a -> not found"])
        out = capsys.readouterr().out
        assert lost == [problems[0]]
        assert "unknown values (lost): 1, warnings: 1" in out
        assert "matched to GSMArena: 2, not matched: 1" in out

    def test_nothing_to_report(self, capsys, monkeypatch):
        monkeypatch.setattr(combos, "TOGGLED", [])
        monkeypatch.setattr(sys, "argv", ["combos"])
        assert not combos.report([], [], [])
        assert "unknown values (lost): 0, warnings: 0" in capsys.readouterr().out


class TestAsAModule:
    """`python -m src.parsers.combos` run in a copy of the source tree, so that it reads
    and writes the synthetic data/ of tmp_path and never the real one."""

    @pytest.fixture(name="project")
    def project_fixture(self, tmp_path):
        """tmp_path/project: a copy of the source tree with a synthetic data/ folder. The
        real ALIASES and DUPLICATE_ROWS name phones of the real list, so the copy's tables
        are emptied."""
        project = copy_sources(tmp_path / "project")
        source = project / "src" / "parsers" / "combos.py"
        text = source.read_text(encoding="utf-8")
        start, end = text.index("ALIASES = {"), text.index("TOGGLED")
        text = text[:start] + "ALIASES = {}\n" + text[end:]
        start, end = text.index("DUPLICATE_ROWS = {"), text.index("# what list_names drops")
        text = text[:start] + "DUPLICATE_ROWS = {}\n" + text[end:]
        source.write_text(text, encoding="utf-8")
        write_devices(project / "data", GSMARENA)
        write_combos(project / "data", [combo_row("Acme", "One")])
        return project

    @staticmethod
    def start(project, *args):
        """Run the parser as a module; -> the finished process."""
        return run_module(project, "src.parsers.combos", *args)

    def test_exit_status_0(self, project):
        done = self.start(project)
        assert done.returncode == 0, done.stdout + done.stderr
        assert "written to data/parsed/combos.jsonl" in done.stdout
        docs = read_jsonl(project / "data" / "parsed" / "combos.jsonl")
        assert [d["gsmarena_slug"] for d in docs] == ["acme_one-1"]

    def test_show_toggled_flag(self, project):
        write_combos(project / "data", [combo_row("Acme", "Two")])
        done = self.start(project, "--show-toggled")
        assert done.returncode == 0
        assert "   Acme Two -> Acme Two 5G" in done.stdout

    def test_exit_status_1_without_the_devices_file(self, project):
        (project / "data" / "parsed" / "devices.jsonl").unlink()
        done = self.start(project)
        assert done.returncode == 1
        assert "run src.parsers.listings first" in done.stdout

    def test_exit_status_1_for_a_lost_value(self, project):
        write_combos(project / "data", [combo_row("Acme", "One", nrFr2="???")])
        assert self.start(project).returncode == 1


def test_json_files_written_are_valid_lines(data, capsys):
    run(capsys)
    for line in (data / "parsed" / "combos.jsonl").read_text(encoding="utf-8").splitlines():
        assert isinstance(json.loads(line), dict)

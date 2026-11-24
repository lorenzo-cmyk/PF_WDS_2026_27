"""The command line of the datasheet parser: python -m src.parsers.datasheets [SLUG...].

The data folders are redirected into tmp_path: the real snapshot is never read or written."""

import json
import runpy

import pytest

from src.parsers import datasheets as D

from .datasheet_fixtures import (
    rich_tables,
    save_phone,
    spec_page,
    table,
    write_devices,
)

ONE, TWO = "acme_one-1", "acme_two-2"


def setup_data(tmp_path, monkeypatch, brands=None):
    """Point the module at tmp_path/data; write the devices listing; return the data paths."""
    data = tmp_path / "data"
    monkeypatch.setattr(D, "ROOT", tmp_path)
    monkeypatch.setattr(D, "DATA", data)
    monkeypatch.setattr(D, "PHONES_DIR", data / "phones")
    monkeypatch.setattr(D, "OUT_FILE", data / "parsed" / "datasheets.jsonl")
    monkeypatch.setattr(D, "DEVICES_JSONL", data / "parsed" / "devices.jsonl")
    brands = {ONE: "Acme", TWO: "Acme"} if brands is None else brands
    if brands:
        write_devices(D.DEVICES_JSONL, brands)
    return data


def run_main(monkeypatch, *slugs):
    """main() as if started as `python -m src.parsers.datasheets SLUG...`."""
    monkeypatch.setattr("sys.argv", ["datasheets", *slugs])
    return D.main()


def save(tmp_path, slug, html=None, **kwargs):
    """Save a phone page in tmp_path/data/phones."""
    return save_phone(tmp_path / "data" / "phones", slug, html or spec_page(), **kwargs)


def written(tmp_path):
    """The documents of the output file."""
    out = tmp_path / "data" / "parsed" / "datasheets.jsonl"
    return [json.loads(line) for line in out.read_text(encoding="utf-8").splitlines()]


class TestFullRun:
    """No argument: every saved page, validated, written to data/parsed/datasheets.jsonl."""

    def test_writes_every_document_and_reports(self, tmp_path, monkeypatch, capsys):
        """Exit 0, one JSON line per phone (sorted by file name), the report on stdout."""
        setup_data(tmp_path, monkeypatch)
        save(tmp_path, TWO, spec_page(*rich_tables(), name="Acme Two Ä"))
        save(tmp_path, ONE)
        assert run_main(monkeypatch) == 0
        docs = written(tmp_path)
        assert [d["slug"] for d in docs] == [ONE, TWO]
        assert docs[1]["name"] == "Acme Two Ä" and docs[1]["brand"] == "Acme"
        assert docs[1]["network"]["technologies"] == ["GSM", "HSPA", "LTE", "5G"]
        out = capsys.readouterr().out
        assert "datasheets 2, validation errors 0" in out
        assert "unrecognized rows: 1" in out and "('Odd', 'Thing')" in out
        assert "written to data/parsed/datasheets.jsonl: 2 documents" in out

    def test_output_keeps_non_ascii_text_as_it_is(self, tmp_path, monkeypatch):
        """The file is UTF-8 text, not \\u escapes."""
        setup_data(tmp_path, monkeypatch)
        save(tmp_path, ONE, spec_page(name="Acme Ä"))
        run_main(monkeypatch)
        assert "Acme Ä" in (tmp_path / "data" / "parsed" / "datasheets.jsonl").read_text(
            encoding="utf-8"
        )

    def test_documents_are_pruned(self, tmp_path, monkeypatch):
        """Absent means not given: no nulls, no empty lists or objects, no false flags."""
        setup_data(tmp_path, monkeypatch)
        save(tmp_path, ONE, spec_page(*rich_tables()))
        run_main(monkeypatch)

        def walk(value, path=""):
            if isinstance(value, dict):
                assert value, f"empty object at {path}"
                for key, item in value.items():
                    assert key not in D.FLAGS or item is True, f"{path}/{key} is a false flag"
                    walk(item, f"{path}/{key}")
            elif isinstance(value, list):
                assert value, f"empty list at {path}"
                for item in value:
                    walk(item, path)
            else:
                assert value is not None, f"null at {path}"

        (doc,) = written(tmp_path)
        walk(doc)

    def test_output_is_replaced_atomically(self, tmp_path, monkeypatch):
        """An older output is overwritten, and no .part file is left behind."""
        setup_data(tmp_path, monkeypatch)
        out = D.OUT_FILE
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text("old\n", encoding="utf-8")
        save(tmp_path, ONE)
        assert run_main(monkeypatch) == 0
        assert [d["slug"] for d in written(tmp_path)] == [ONE]
        assert not [p.name for p in out.parent.iterdir() if p.suffix == ".part"]

    def test_empty_snapshot_writes_an_empty_file(self, tmp_path, monkeypatch, capsys):
        """No saved page: an empty output, exit 0."""
        setup_data(tmp_path, monkeypatch)
        D.PHONES_DIR.mkdir(parents=True)
        assert run_main(monkeypatch) == 0
        assert D.OUT_FILE.read_text(encoding="utf-8") == ""
        assert "written to data/parsed/datasheets.jsonl: 0 documents" in capsys.readouterr().out

    def test_page_without_provenance_is_not_parsed(self, tmp_path, monkeypatch):
        """A page being written (no .json) is skipped silently, as the scraper writes it last."""
        setup_data(tmp_path, monkeypatch)
        save(tmp_path, ONE)
        (D.PHONES_DIR / f"{TWO}.html").write_text(spec_page(), encoding="utf-8")
        assert run_main(monkeypatch) == 0
        assert [d["slug"] for d in written(tmp_path)] == [ONE]

    def test_failing_phones_are_left_out_and_the_status_is_1(self, tmp_path, monkeypatch, capsys):
        """One page that cannot be parsed, one that fails the model: the good ones are written."""
        setup_data(
            tmp_path, monkeypatch, brands={ONE: "Acme", "nolaunch-5": "Acme", "noid-x": "Acme"}
        )
        save(tmp_path, ONE)
        save(tmp_path, "nolaunch-5", spec_page(table("Body", ("Weight", "199 g", "weight"))))
        save(tmp_path, "noid-x")
        save(tmp_path, "nobrand-7")  # not in the listings: the brand is required
        assert run_main(monkeypatch) == 1
        assert [d["slug"] for d in written(tmp_path)] == [ONE]
        out = capsys.readouterr().out
        assert "datasheets 4, validation errors 3" in out
        assert "noid-x: could not be parsed:" in out
        assert "nolaunch-5: " in out
        assert (
            "nobrand-7: not in data/parsed/devices.jsonl (no brand): re-run src.parsers.listings"
            in out
        )
        assert "3 document(s) left out of the output" in out
        assert "written to data/parsed/datasheets.jsonl: 1 documents" in out

    def test_only_the_first_15_errors_are_shown(self, tmp_path, monkeypatch, capsys):
        """The summary lists at most 15 failures, the count is the whole."""
        setup_data(tmp_path, monkeypatch, brands={ONE: "Acme"})
        for i in range(17):
            save(tmp_path, f"bad-{i}")
        assert run_main(monkeypatch) == 1
        out = capsys.readouterr().out
        assert "validation errors 17" in out
        assert sum(line.startswith("   bad-") for line in out.splitlines()) == 15

    def test_devices_listing_is_required(self, tmp_path, monkeypatch, capsys):
        """No devices.jsonl: ask for the listings parser first, exit 1, write nothing."""
        setup_data(tmp_path, monkeypatch, brands={})
        save(tmp_path, ONE)
        assert run_main(monkeypatch) == 1
        assert (
            "data/parsed/devices.jsonl is missing: run src.parsers.listings first"
            in capsys.readouterr().out
        )
        assert not D.OUT_FILE.exists()


class TestAsAScript:
    """python -m src.parsers.datasheets ends with main()'s status."""

    @pytest.mark.filterwarnings("ignore::RuntimeWarning")  # runpy: module already imported
    def test_exit_status_is_the_one_of_main(self, monkeypatch):
        """A slug that is not saved fails before anything is read or written: exit status 1,
        whether or not a snapshot exists here."""
        monkeypatch.setattr("sys.argv", ["datasheets", "no-such-phone-0"])
        with pytest.raises(SystemExit) as stop:
            runpy.run_module("src.parsers.datasheets", run_name="__main__")
        assert stop.value.code == 1


class TestSlugs:
    """With slugs: print the documents, write nothing."""

    def test_prints_the_document_and_writes_nothing(self, tmp_path, monkeypatch, capsys):
        """One JSON document on stdout (indented), the output file untouched."""
        setup_data(tmp_path, monkeypatch)
        save(tmp_path, ONE, spec_page(*rich_tables()))
        save(tmp_path, TWO)
        assert run_main(monkeypatch, ONE) == 0
        doc = json.loads(capsys.readouterr().out)
        assert doc["slug"] == ONE and doc["brand"] == "Acme"
        assert doc["main_camera"]["count"] == "Triple"
        assert (
            not D.OUT_FILE.exists()
            and not D.OUT_FILE.parent.joinpath("datasheets.jsonl.part").exists()
        )

    def test_several_slugs_print_in_order(self, tmp_path, monkeypatch, capsys):
        """Every slug is printed, in the order asked."""
        setup_data(tmp_path, monkeypatch)
        save(tmp_path, ONE)
        save(tmp_path, TWO)
        assert run_main(monkeypatch, TWO, ONE) == 0
        decoder, text, slugs = json.JSONDecoder(), capsys.readouterr().out, []
        while text.strip():
            doc, end = decoder.raw_decode(text.lstrip())
            slugs.append(doc["slug"])
            text = text.lstrip()[end:]
        assert slugs == [TWO, ONE]

    def test_slug_that_is_not_saved_is_named_and_stops_the_run(self, tmp_path, monkeypatch, capsys):
        """A missing page or provenance file: say which, exit 1, print no document."""
        setup_data(tmp_path, monkeypatch)
        save(tmp_path, ONE)
        (D.PHONES_DIR / f"{TWO}.html").write_text("<html></html>", encoding="utf-8")  # no .json
        assert run_main(monkeypatch, ONE, TWO, "ghost-9") == 1
        out = capsys.readouterr().out
        assert out == f"not saved (no page or provenance in data/phones/): {TWO} ghost-9\n"

    def test_failing_slug_is_reported_after_the_good_ones(self, tmp_path, monkeypatch, capsys):
        """The good document is printed, the failure is named, the status is 1."""
        setup_data(tmp_path, monkeypatch, brands={ONE: "Acme", "noid-x": "Acme"})
        save(tmp_path, ONE)
        save(tmp_path, "noid-x")
        assert run_main(monkeypatch, ONE, "noid-x") == 1
        out = capsys.readouterr().out
        assert '"slug": "acme_one-1"' in out
        assert out.rstrip().splitlines()[-1].startswith("noid-x: could not be parsed:")
        assert not D.OUT_FILE.exists()

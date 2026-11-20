"""`python -m src.parsers.listings`: what is written, what is printed, the exit status
(README, "Parsers": validation failure -> nothing written, exit 1; problems -> written,
exit 1; a brand count that differs from the index -> warning, exit 0)."""

# pylint: disable=missing-function-docstring  # the test names say what they check

import pytest

from src.parsers import listings
from tests.parsers.listing_fixtures import (
    brand_index,
    build_snapshot,
    copy_sources,
    item,
    listing_page,
    point_listings_at,
    read_jsonl,
    run_module,
    write_page,
)


@pytest.fixture(name="data")
def data_fixture(monkeypatch, tmp_path):
    """A consistent synthetic snapshot in tmp_path/data, which the parser reads."""
    data = point_listings_at(monkeypatch, tmp_path)
    build_snapshot(data)
    return data


def run(capsys):
    """main() -> (exit status, printed text)."""
    status = listings.main()
    return status, capsys.readouterr().out


def parsed(data, name):
    """The documents written to data/parsed/<name>.jsonl."""
    return read_jsonl(data / "parsed" / f"{name}.jsonl")


class TestCleanRun:
    """A consistent snapshot parses without problems."""

    def test_exit_0_and_all_three_files_written(self, data, capsys):
        status, out = run(capsys)
        assert status == 0
        assert "brands 2, pages 4, devices 6" in out
        assert "validation errors (Pydantic models): 0" in out
        assert "written to data/parsed/" in out
        assert "problem:" not in out
        assert sorted(p.name for p in (data / "parsed").iterdir()) == [
            "brands.jsonl",
            "devices.jsonl",
            "pages.jsonl",
        ]

    def test_documents_are_what_the_pages_say(self, data, capsys):
        run(capsys)
        brands, pages, devices = (parsed(data, n) for n in ("brands", "pages", "devices"))
        assert [(b["name"], b["devices_declared"]) for b in brands] == [("Acme", 5), ("Beta", 1)]
        assert (pages[0]["file"], pages[0]["nav_max_page"]) == ("listings/acme-p1.html", 2)
        by_slug = {d["slug"]: d for d in devices}
        one = by_slug["acme_one-101"]
        assert one["specs"]["chipset"] == {"name": "Dimensity 8300", "vendor": "MediaTek"}
        assert one["announcement"] == {
            "status": "announced",
            "year": 2026,
            "precision": "month",
            "quarter": 2,
            "month": 6,
        }
        assert by_slug["acme_plain-105"]["derived"]["kind"] == "watch"

    def test_absent_fields_are_omitted_never_null(self, data, capsys):
        run(capsys)

        def no_nulls(value):
            if isinstance(value, dict):
                return all(v is not None and no_nulls(v) for v in value.values())
            if isinstance(value, list):
                return all(no_nulls(v) for v in value)
            return True

        for name in ("brands", "pages", "devices"):
            assert all(no_nulls(doc) for doc in parsed(data, name))
        pages = parsed(data, "pages")
        assert "nav_max_page" not in next(p for p in pages if p["file"] == "listings/acme-p2.html")
        # flags appear only when true
        text = (data / "parsed" / "devices.jsonl").read_text(encoding="utf-8")
        assert "image_is_placeholder" not in text
        assert '"placeholder"' not in text
        assert '"certified": false' not in text

    def test_output_is_deterministic(self, data, capsys):
        run(capsys)
        first = {n: (data / "parsed" / f"{n}.jsonl").read_bytes() for n in ("brands", "devices")}
        run(capsys)
        assert first == {
            n: (data / "parsed" / f"{n}.jsonl").read_bytes() for n in ("brands", "devices")
        }

    def test_replaces_a_previous_parse(self, data, capsys):
        (data / "parsed").mkdir()
        (data / "parsed" / "devices.jsonl").write_text("stale\n", encoding="utf-8")
        run(capsys)
        assert len(parsed(data, "devices")) == 6

    @pytest.mark.usefixtures("data")
    def test_report_is_printed_after_the_write(self, capsys):
        _, out = run(capsys)
        assert out.index("written to") < out.index("coverage %")
        assert "displays described in words: 1" in out
        assert "chipset vendors: {'MediaTek': 1}" in out

    def test_without_phones_tsv_nothing_is_checked(self, data, capsys):
        (data / "phones.tsv").unlink()
        assert run(capsys)[0] == 0


class TestWarningsDoNotFail:
    """Brands whose devices differ from the index count are a warning, exit 0."""

    def test_count_differs_from_the_index(self, data, capsys):
        index = brand_index([("acme", 1, "Acme", 9), ("beta", 2, "Beta", 1)])
        write_page(data / "listings", "makers.html", index)
        status, out = run(capsys)
        assert status == 0
        assert "warning: brands whose devices differ from the index count: Acme 5/9" in out
        assert "written to data/parsed/" in out

    def test_unparsed_feature_items_are_warnings_in_the_document(self, data, capsys):
        write_page(
            data / "listings",
            "beta-p1.html",
            listing_page(
                [
                    item(
                        "beta_two-201",
                        "Beta Two smartphone. Announced Oct 2023. Features xyz.",
                        "Two",
                    )
                ]
            ),
        )
        status, out = run(capsys)
        assert status == 0
        assert "devices with warnings: 1 {'features': 1}" in out
        assert "  beta_two-201: features: unrecognized ['xyz']" in out
        two = next(d for d in parsed(data, "devices") if d["slug"] == "beta_two-201")
        assert two["specs"]["other"] == ["xyz"]
        assert two["warnings"] == ["features: unrecognized ['xyz']"]

    def test_a_blurb_without_features_is_still_valid(self, data, capsys):
        write_page(
            data / "listings",
            "beta-p1.html",
            listing_page([item("beta_two-201", "Beta Two smartphone. Announced Oct 2023.", "Two")]),
        )
        status, out = run(capsys)
        assert status == 0, out
        two = next(d for d in parsed(data, "devices") if d["slug"] == "beta_two-201")
        assert two["specs"] == {}
        assert "warnings" not in two

    def test_an_empty_blurb_is_a_missing_blurb(self, data, capsys):
        write_page(
            data / "listings",
            "beta-p1.html",
            listing_page([item("beta_two-201", "", "Two")]),
        )
        status, out = run(capsys)
        assert status == 1
        assert "full_name" in out and "Field required" in out
        assert "nothing written" in out


class TestProblems:
    """Problems are printed and the files are still written, but the status is 1."""

    def test_a_missing_page(self, data, capsys):
        (data / "listings" / "acme-p2.html").unlink()
        (data / "listings" / "acme-p2.json").unlink()
        status, out = run(capsys)
        assert status == 1
        assert "problem: Acme (brand): pages [2] are not saved" in out
        assert (data / "parsed" / "devices.jsonl").exists()

    def test_an_unexpected_file(self, data, capsys):
        write_page(data / "listings", "stray-p1.html", "")
        status, out = run(capsys)
        assert status == 1
        assert "problem: unexpected file stray-p1.html" in out

    def test_a_brand_only_in_the_menu(self, data, capsys):
        index = brand_index(
            [("acme", 1, "Acme", 5), ("beta", 2, "Beta", 1)], extra_menu=[("ghost", 9, "Ghost")]
        )
        write_page(data / "listings", "makers.html", index)
        status, out = run(capsys)
        assert status == 1
        assert "problem: brand Ghost (9) is in the menu but not in the table" in out

    def test_phones_tsv_disagreeing_with_the_parse(self, data, capsys):
        text = (data / "phones.tsv").read_text(encoding="utf-8")
        (data / "phones.tsv").write_text(
            text + "gone-999\tacme\tphone\t2026 Jan\n", encoding="utf-8"
        )
        status, out = run(capsys)
        assert status == 1
        assert "problem: phones.tsv: gone-999 is not on the parsed brand pages" in out
        assert "written to data/parsed/" in out

    def test_phones_tsv_with_a_wrong_kind(self, data, capsys):
        text = (data / "phones.tsv").read_text(encoding="utf-8")
        (data / "phones.tsv").write_text(
            text.replace("acme_one-101\tacme\tphone", "acme_one-101\tacme\ttablet"),
            encoding="utf-8",
        )
        status, out = run(capsys)
        assert status == 1
        assert "problem: phones.tsv: acme_one-101 is a tablet, parsed as phone" in out

    def test_problems_come_before_the_validation_summary(self, data, capsys):
        (data / "listings" / "acme-p2.json").unlink()
        _, out = run(capsys)
        assert out.index("problem:") < out.index("validation errors")


class TestProvenance:
    """A page without its provenance file cannot be a valid document (url, sha256 and
    downloaded_at are required), so the problem line comes with a validation failure and
    nothing is written (as the README says)."""

    def test_missing_provenance_file_of_a_listing_page(self, data, capsys):
        (data / "listings" / "acme-p2.json").unlink()
        status, out = run(capsys)
        assert status == 1
        assert "problem: acme-p2.html: provenance file acme-p2.json missing or unreadable" in out
        assert "pages listings/acme-p2.html:" in out
        assert "nothing written" in out
        assert not (data / "parsed").exists()

    def test_missing_provenance_file_of_the_index(self, data, capsys):
        (data / "listings" / "makers.json").unlink()
        status, out = run(capsys)
        assert status == 1
        assert "problem: makers.html: provenance file makers.json missing or unreadable" in out
        assert "nothing written" in out

    def test_broken_provenance_file(self, data, capsys):
        (data / "listings" / "beta-p1.json").write_text("{broken", encoding="utf-8")
        status, out = run(capsys)
        assert status == 1
        assert "provenance file beta-p1.json missing or unreadable" in out


class TestValidationFailure:
    """A document that fails validation: nothing is written, exit 1."""

    BAD = "Not a blurb at all"

    def test_nothing_is_written(self, data, capsys):
        write_page(
            data / "listings",
            "beta-p1.html",
            listing_page([item("beta_two-201", self.BAD, "Two")]),
        )
        status, out = run(capsys)
        assert status == 1
        assert "nothing written" in out
        assert "validation errors (Pydantic models): 1" in out
        assert "devices beta_two-201:" in out
        assert not (data / "parsed").exists()

    def test_existing_output_is_left_untouched(self, data, capsys):
        (data / "parsed").mkdir()
        (data / "parsed" / "devices.jsonl").write_text("previous\n", encoding="utf-8")
        write_page(
            data / "listings", "beta-p1.html", listing_page([item("beta_two-201", self.BAD, "Two")])
        )
        assert run(capsys)[0] == 1
        assert [p.name for p in (data / "parsed").iterdir()] == ["devices.jsonl"]
        assert (data / "parsed" / "devices.jsonl").read_text(encoding="utf-8") == "previous\n"

    def test_a_device_without_a_picture_is_invalid(self, data, capsys):
        write_page(
            data / "listings",
            "beta-p1.html",
            listing_page(
                [item("beta_two-201", "Beta Two smartphone. Announced 2023.", "Two", None)]
            ),
        )
        status, out = run(capsys)
        assert status == 1 and "image_url" in out

    def test_a_malformed_slug_is_invalid(self, data, capsys):
        write_page(
            data / "listings",
            "beta-p1.html",
            listing_page([item("no_id_here", "Beta X smartphone. Announced 2023.", "X")]),
        )
        status, out = run(capsys)
        assert status == 1 and "no_id_here" in out
        assert "nothing written" in out

    def test_only_the_first_20_errors_are_shown(self, data, capsys):
        items = [item(f"bad_{n}-{n}", self.BAD, "x") for n in range(1, 26)]
        write_page(data / "listings", "beta-p1.html", listing_page(items))
        status, out = run(capsys)
        assert status == 1
        assert "validation errors (Pydantic models): 25" in out
        assert out.count("devices bad_") == 20

    def test_a_stopped_run_still_prints_problems(self, data, capsys):
        write_page(data / "listings", "stray-p1.html", "")
        write_page(
            data / "listings", "beta-p1.html", listing_page([item("beta_two-201", self.BAD, "Two")])
        )
        _, out = run(capsys)
        assert "problem: unexpected file stray-p1.html" in out
        assert "nothing written" in out


class TestWithoutTheBrandIndex:
    """No usable index: the run stops with a message."""

    def test_missing_index_file(self, data):
        (data / "listings" / "makers.html").unlink()
        with pytest.raises(FileNotFoundError):
            listings.main()

    def test_index_without_a_table(self, data):
        write_page(data / "listings", "makers.html", "<html>blocked</html>")
        with pytest.raises(SystemExit, match="brand table not found"):
            listings.main()


class TestAsAModule:
    """`python -m src.parsers.listings` run in a copy of the source tree, so that it reads
    and writes the synthetic data/ of tmp_path and never the real one."""

    @pytest.fixture(name="project")
    def project_fixture(self, tmp_path):
        """tmp_path/project: a copy of the source tree with a synthetic data/ folder."""
        project = copy_sources(tmp_path / "project")
        build_snapshot(project / "data")
        return project

    @staticmethod
    def start(project):
        """Run the parser as a module; -> the finished process."""
        return run_module(project, "src.parsers.listings")

    def test_exit_status_0(self, project):
        done = self.start(project)
        assert done.returncode == 0, done.stdout + done.stderr
        assert "written to data/parsed/" in done.stdout
        assert (project / "data" / "parsed" / "devices.jsonl").exists()

    def test_exit_status_1_on_problems(self, project):
        write_page(project / "data" / "listings", "stray-p1.html", "")
        done = self.start(project)
        assert done.returncode == 1
        assert "problem: unexpected file stray-p1.html" in done.stdout
        assert (project / "data" / "parsed" / "devices.jsonl").exists()

    def test_exit_status_1_when_validation_fails(self, project):
        write_page(
            project / "data" / "listings",
            "beta-p1.html",
            listing_page([item("beta_two-201", "nonsense", "Two")]),
        )
        done = self.start(project)
        assert done.returncode == 1
        assert "nothing written" in done.stdout
        assert not (project / "data" / "parsed").exists()

    def test_the_synthetic_data_was_used_not_the_real_one(self, project):
        done = self.start(project)
        assert "brands 2, pages 4, devices 6" in done.stdout

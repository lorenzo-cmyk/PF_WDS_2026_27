"""The Notebook Library index parsed into entries (library.py)."""

# pylint: disable=missing-function-docstring  # the test names say what they check

import json

import pytest

from src.parsers import library
from .fixtures import AD, entry, library_page, manufacturer, save_page, series

SNAPSHOT = "2026-11-29"


def parse(*blocks, announced=17753):
    return library.parse_page(library_page(*blocks, announced=announced), SNAPSHOT)


def test_a_full_entry():
    entries, problems = parse(
        manufacturer("Acemagic"),
        series("Series AX"),
        entry(),
        series("Series B", 9),
        entry("B1", 2),
    )
    assert not problems
    assert entries[0] == {
        "_schema": "notebookcheck.library/1",
        "snapshot": SNAPSHOT,
        "id": 815767,
        "url": "https://www.notebookcheck.net/Acemagic-AX15.815767.0.html",
        "name": "Acemagic AX15",
        "manufacturer": "Acemagic",
        "series": {"name": "Series AX"},  # a heading that links to nothing has no id
        "category": "Office",
        "rating_percent": 82,
        "date": "2024-01-29",
        "display_inches": 15.6,
        "gpu": "UHD Graphics Xe 16EUs",
        "cpu": "Alder Lake-N N95",
        "weight_kg": 1.7,
        "reviews": 1,
        "ratings": 1,
    }
    assert entries[1]["series"] == {
        "name": "Series B",
        "id": 9,
        "url": "https://www.notebookcheck.net/Series-B.9.0.html",
    }


def test_a_series_belongs_to_the_entries_under_it_until_the_next_heading():
    entries, _ = parse(
        manufacturer("A"),
        series("S1"),
        entry("A1", 1),
        entry("A2", 2),
        series("S2"),
        entry("A3", 3),
        manufacturer("B"),
        entry("B1", 4),
    )
    assert [e.get("series", {}).get("name") for e in entries] == ["S1", "S1", "S2", None]
    assert [e["manufacturer"] for e in entries] == ["A", "A", "A", "B"]


def test_advertisements_between_entries_are_ignored():
    entries, problems = parse(manufacturer("A"), entry("A1", 1), AD, entry("A2", 2))
    assert [e["id"] for e in entries] == [1, 2] and not problems


def test_an_entry_with_what_the_page_leaves_out():
    entries, problems = parse(
        manufacturer("A"),
        entry("A1", 1, rating=None, category=None, counts=None, close_span=False),
        entry("A2", 2, counts="3 review(s)"),
    )
    assert not problems
    first, second = entries  # pylint: disable=unbalanced-tuple-unpacking
    assert not {"rating_percent", "category", "reviews", "ratings"} & first.keys()
    assert first["cpu"] == "Alder Lake-N N95"  # the unclosed </span> did not swallow the details
    assert second["reviews"] == 3 and "ratings" not in second


@pytest.mark.parametrize(
    "line, expected",
    [
        (
            '01/29/2024, 15.60", UHD, Alder Lake-N N95, 1.7 kg',
            {
                "date": "2024-01-29",
                "display_inches": 15.6,
                "gpu": "UHD",
                "cpu": "Alder Lake-N N95",
                "weight_kg": 1.7,
            },
        ),
        (
            "06/16/2026,  Radeon 780M, Phoenix (Zen 4) Z1 Extreme",
            {"date": "2026-06-16", "gpu": "Radeon 780M", "cpu": "Phoenix (Zen 4) Z1 Extreme"},
        ),  # no size, no weight
        (
            '05/09/2023, 14.00",  Radeon 610M, Mendocino (Zen 2, Ryzen 7020) R3 7320U, 1.4 kg',
            {
                "date": "2023-05-09",
                "display_inches": 14,
                "gpu": "Radeon 610M",
                "cpu": "Mendocino (Zen 2, Ryzen 7020) R3 7320U",
                "weight_kg": 1.4,
            },
        ),  # a comma in parentheses
        (
            '09/18/2026, 6.50",  unknown,  unknown, 0.194 kg',
            {"date": "2026-09-18", "display_inches": 6.5, "weight_kg": 0.194},
        ),
        ("09/18/2026,  ,  ", {"date": "2026-09-18"}),
        (
            '03/04/2025, 14.00",  unknown, Raptor Lake-U Core i5-1335U, 1.3 kg',
            {
                "date": "2025-03-04",
                "display_inches": 14,
                "cpu": "Raptor Lake-U Core i5-1335U",
                "weight_kg": 1.3,
            },
        ),  # the graphics are unknown: the item left is the processor
        (
            '03/04/2025, 14.00",  GeForce RTX 4060 Laptop, unknown',
            {"date": "2025-03-04", "display_inches": 14, "gpu": "GeForce RTX 4060 Laptop"},
        ),  # the processor is unknown: the item left is the graphics
        (
            '12/07/2020, 15.60",  GeForce GTX 1660 Ti Mobile',
            {"date": "2020-12-07", "display_inches": 15.6, "other": ["GeForce GTX 1660 Ti Mobile"]},
        ),  # which is it?
        (
            '02/30/2024, 15.60", UHD, N95, 1 kg',
            {
                "display_inches": 15.6,
                "weight_kg": 1,
                "gpu": "UHD",
                "cpu": "N95",
                "other": ["02/30/2024"],  # not a date: kept, and the rest is still placed
            },
        ),
    ],
)
def test_the_details_line(line, expected):
    assert library.parse_details(line) == expected


def test_numbers_keep_what_the_page_wrote():
    assert library.number("15.60") == 15.6 and library.number("3") == 3
    assert isinstance(library.number("3"), int) and isinstance(library.number("1.7"), float)


@pytest.mark.parametrize(
    "counts, doc",
    [
        ("3 review(s) - 2 rating(s)", {"reviews": 3, "ratings": 2}),
        ("1 review(s)", {"reviews": 1}),
        (None, {}),
        ("n/a", {}),
    ],
)
def test_the_reviews_line(counts, doc):
    assert library.parse_counts(counts) == doc


def test_a_paragraph_that_links_to_a_page_but_is_not_an_entry_is_a_problem():
    odd = '<p><a href="https://www.notebookcheck.net/X.5.0.html">X</a> and some other layout</p>'
    entries, problems = parse(manufacturer("A"), entry("A1", 1), odd, "<p>plain text</p>")
    assert len(entries) == 1 and len(problems) == 1 and "not an entry" in problems[0]


def test_an_empty_or_foreign_page_has_no_entries():
    assert library.parse_page("<html>nothing</html>", SNAPSHOT) == ([], [])


def test_the_whole_result_is_checked():
    entries, _ = parse(manufacturer("A"), entry("A1", 1), entry("A2", 1))
    problems = library.check_entries(entries, 2)
    assert problems == ["page 1 is listed 2 times"]
    broken = [{"id": None, "name": "x"}, {"id": 3, "name": "y"}]
    assert library.check_entries(broken, None) == ["entry 'x' has no id", "entry 'y' has no date"]


def test_validate_keeps_good_documents_and_names_bad_ones():
    entries, _ = parse(manufacturer("A"), entry("A1", 1))
    valid, errors = library.validate(entries)
    assert valid == entries and not errors
    bad = {**entries[0], "id": 0}
    assert library.validate([bad])[1][0].startswith("entry 0 'A1'")
    extra = {**entries[0], "surprise": 1}
    assert not library.validate([extra])[0]


@pytest.fixture(name="saved")
def saved_fixture(tmp_path, monkeypatch):
    monkeypatch.setattr(library, "LIBRARY_DIR", tmp_path / "library")
    monkeypatch.setattr(library, "PARSED_DIR", tmp_path / "parsed")
    monkeypatch.setattr(library, "DATA", tmp_path)
    return tmp_path


def read_out(root):
    return [
        json.loads(line) for line in (root / "parsed" / "library.jsonl").read_text().splitlines()
    ]


def test_main_parses_writes_and_reports(saved, capsys):
    save_page(
        saved / "library",
        library_page(manufacturer("A"), series("S"), entry("A1", 1), entry("A2", 2), announced=2),
    )
    assert library.main() == 0
    out = capsys.readouterr().out
    assert "entries 2, manufacturers 1" in out and "parsed/library.jsonl" in out
    assert [d["id"] for d in read_out(saved)] == [1, 2] and read_out(saved)[0][
        "snapshot"
    ] == SNAPSHOT


def test_a_page_that_does_not_match_its_provenance_is_a_problem_but_is_parsed(saved, capsys):
    save_page(saved / "library", library_page(manufacturer("A"), entry("A1", 1)), sha="0" * 64)
    assert library.main() == 1
    assert "does not match its sha256" in capsys.readouterr().out
    assert len(read_out(saved)) == 1


def test_an_invalid_entry_stops_everything_from_being_written(saved, capsys):
    save_page(saved / "library", library_page(manufacturer("A"), entry("A1", 1, slug="x y")))
    assert library.main() == 1  # an address with a space is not a page address
    assert "nothing written" in capsys.readouterr().out
    assert not (saved / "parsed" / "library.jsonl").exists()


@pytest.mark.usefixtures("saved")
def test_without_a_saved_page_main_says_what_to_run():
    with pytest.raises(SystemExit, match="not saved: run `uv run python -m src.scraper discover`"):
        library.main()

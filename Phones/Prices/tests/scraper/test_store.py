"""The slice folder (atomic writes, manifest, resuming) and the plan file."""

# pylint: disable=missing-function-docstring

import hashlib
import json

import pytest

from src.scraper.catalog import Selection
from src.scraper.errors import ScraperError
from src.scraper.plan import Plan, Slice
from src.scraper.store import Snapshot, read_plan, write_plan


def test_save_writes_page_and_manifest(tmp_path):
    snapshot = Snapshot(tmp_path / "snap")
    body = b'<li data-testid="result-item"></li>' * 2
    entry = snapshot.save(1, body, 5, 120)

    assert (tmp_path / "snap" / "page-0001.html").read_bytes() == body
    assert entry["bytes"] == len(body)
    assert entry["items"] == 2
    assert entry["sha256"] == hashlib.sha256(body).hexdigest()
    raw = json.loads((tmp_path / "snap" / "manifest.json").read_text())
    assert (raw["last_page"], raw["total"]) == (5, 120)
    assert raw["pages"]["1"]["file"] == "page-0001.html"
    assert not list((tmp_path / "snap").glob("*.part"))


def test_a_new_snapshot_object_reads_the_manifest_back(tmp_path):
    first = Snapshot(tmp_path)
    first.save(1, b"a", 3)
    first.save(2, b"b", 3)

    again = Snapshot(tmp_path)
    assert again.last_page == 3
    assert again.has(1) and again.has(2) and not again.has(3)
    assert again.missing() == [3]


def test_has_is_false_when_the_file_vanished(tmp_path):
    snapshot = Snapshot(tmp_path)
    snapshot.save(1, b"a", 1)
    (tmp_path / "page-0001.html").unlink()
    assert not snapshot.has(1)
    assert snapshot.missing() == [1]


def test_last_page_never_shrinks_while_saving_and_unknown_means_nothing_missing(tmp_path):
    snapshot = Snapshot(tmp_path)
    assert snapshot.missing() == []
    snapshot.save(1, b"a", 10)
    snapshot.save(2, b"b", 7)
    snapshot.save(3, b"c", None)
    assert snapshot.last_page == 10


def test_set_last_page_records_where_the_listing_really_ends(tmp_path):
    snapshot = Snapshot(tmp_path)
    snapshot.save(1, b"a", 112)
    snapshot.set_last_page(1)
    assert Snapshot(tmp_path).last_page == 1


def test_the_selection_is_kept_in_the_manifest_and_in_page_urls(tmp_path):
    snapshot = Snapshot(tmp_path)
    snapshot.selection = Selection((7, 3), "oE2oJ0")
    entry = snapshot.save(2, b"a", 2)
    assert entry["url"].endswith("19116F3-7I16-15oE2oJ0/cellulari-e-smartphone.html")
    assert Snapshot(tmp_path).selection == Selection((3, 7), "oE2oJ0")


def test_an_old_manifest_without_a_selection_reads_as_none(tmp_path):
    (tmp_path / "manifest.json").write_text('{"last_page": 3, "pages": {}}')
    assert Snapshot(tmp_path).selection == Selection()


def test_reset_forgets_the_pages_and_deletes_their_files(tmp_path):
    snapshot = Snapshot(tmp_path)
    snapshot.save(1, b"a", 3, 50)
    snapshot.reset()
    assert snapshot.pages == {} and snapshot.last_page is None and snapshot.total is None
    assert not (tmp_path / "page-0001.html").exists()


def test_the_plan_round_trips(tmp_path):
    slices = [Slice("apple-1", "Apple", (1, 2), 30), Slice("x-2-2025", "X 2025", (2, 5), None)]
    assert read_plan(tmp_path / "day") is None
    write_plan(tmp_path / "day", Plan("oE2oJ0", slices, 3440))
    assert read_plan(tmp_path / "day") == Plan("oE2oJ0", slices, 3440)


def test_expected_pages_trust_the_count_over_a_short_bar_until_the_end_is_confirmed(tmp_path):
    snapshot = Snapshot(tmp_path)
    assert snapshot.expected_pages() == 0
    snapshot.save(1, b"a", 1, 50)  # bar said 1, 50 products take 2 pages
    assert snapshot.expected_pages() == 2 and snapshot.missing() == [2]

    snapshot.set_last_page(1)  # the site confirmed the end
    assert snapshot.expected_pages() == 1 and snapshot.missing() == []
    assert Snapshot(tmp_path).ended


def test_saving_beyond_a_confirmed_end_unconfirms_it(tmp_path):
    snapshot = Snapshot(tmp_path)
    snapshot.save(1, b"a", 1, 50)
    snapshot.set_last_page(1)
    snapshot.save(2, b"b", 2, 50)
    assert snapshot.last_page == 2 and not snapshot.ended


def test_forget_end_and_reset_clear_what_is_known_about_the_length(tmp_path):
    snapshot = Snapshot(tmp_path)
    snapshot.save(1, b"a", 3, 100)
    snapshot.set_last_page(3)
    snapshot.forget_end()
    assert snapshot.last_page is None and not snapshot.ended and snapshot.total == 100
    snapshot.set_last_page(3)
    snapshot.reset()
    assert snapshot.total is None and not snapshot.ended


def test_a_corrupt_manifest_is_a_scraper_error(tmp_path):
    (tmp_path / "manifest.json").write_text("{", encoding="utf-8")
    with pytest.raises(ScraperError, match="not valid JSON"):
        Snapshot(tmp_path)


def test_a_corrupt_or_foreign_plan_is_a_scraper_error(tmp_path):
    (tmp_path / "plan.json").write_text("{", encoding="utf-8")
    with pytest.raises(ScraperError, match="not valid JSON"):
        read_plan(tmp_path)
    (tmp_path / "plan.json").write_text("[]", encoding="utf-8")
    with pytest.raises(ScraperError, match="JSON object"):
        read_plan(tmp_path)
    (tmp_path / "plan.json").write_text('{"options": ""}', encoding="utf-8")
    with pytest.raises(ScraperError, match="not a plan"):
        read_plan(tmp_path)

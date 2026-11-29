"""Writing the snapshot's bookkeeping files: atomic writes and provenance sidecars."""

# pylint: disable=missing-function-docstring  # the test names say what they check
import pytest

from src.scraper import store


def test_write_atomic_creates_folders_and_leaves_no_part_file(tmp_path):
    target = tmp_path / "a" / "b" / "page.html"
    store.write_atomic(target, b"bytes")
    assert target.read_bytes() == b"bytes"
    assert not list(target.parent.glob("*.part"))


def test_write_atomic_replaces_a_file_whole(tmp_path):
    target = tmp_path / "page.html"
    store.write_atomic(target, b"old")
    store.write_atomic(target, b"new")
    assert target.read_bytes() == b"new"


def test_a_failed_write_keeps_the_old_file(tmp_path, monkeypatch):
    target = tmp_path / "page.html"
    store.write_atomic(target, b"old")

    def boom(self, _target):
        raise OSError("disk full")

    monkeypatch.setattr(type(target), "replace", boom)
    with pytest.raises(OSError):
        store.write_atomic(target, b"new")
    assert target.read_bytes() == b"old"


def test_provenance_round_trips(tmp_path):
    path = tmp_path / "x.json"
    store.write_meta(path, {"source": "live", "note": "é"})
    assert store.read_meta(path) == {"source": "live", "note": "é"}
    assert path.read_text(encoding="utf-8").endswith("}\n")


@pytest.mark.parametrize("content", [None, "not json", "[1, 2]", '"text"'])
def test_an_unreadable_provenance_is_none(tmp_path, content):
    path = tmp_path / "x.json"
    if content is not None:
        path.write_text(content, encoding="utf-8")
    assert store.read_meta(path) is None


def test_failed_pages_round_trip_and_the_file_goes_when_nothing_fails(data):
    assert not store.read_failed()
    failed = {7: {"failed_at": "2026-11-29T10:00:00Z", "id": 7, "reason": "HTTP 404\twith a tab"}}
    store.write_failed(failed)
    assert store.read_failed()[7]["reason"] == "HTTP 404 with a tab"
    store.write_failed({})
    assert not data.failed.exists() and not store.read_failed()

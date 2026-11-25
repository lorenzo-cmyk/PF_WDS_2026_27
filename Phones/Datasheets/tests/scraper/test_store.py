"""Writing the snapshot's bookkeeping files: atomic writes, provenance, phones.tsv, failed.tsv."""

import json

from src.scraper import store


def test_write_atomic_creates_folders_and_leaves_no_part_file(tmp_path):
    """The data is written under its final name and the .part file is gone."""
    target = tmp_path / "a" / "b" / "page.html"
    store.write_atomic(target, b"bytes \xff exactly")
    assert target.read_bytes() == b"bytes \xff exactly"
    assert sorted(p.name for p in target.parent.iterdir()) == ["page.html"]


def test_write_atomic_replaces_the_old_file_whole(tmp_path):
    """Overwriting swaps the content completely."""
    target = tmp_path / "f"
    store.write_atomic(target, b"old content that is long")
    store.write_atomic(target, b"new")
    assert target.read_bytes() == b"new"


def test_interrupted_write_keeps_the_old_file(tmp_path, monkeypatch):
    """If the final rename never happens, the old file is untouched (only a .part exists)."""
    target = tmp_path / "f"
    target.write_bytes(b"old")

    def no_rename(_self, _target):
        """Simulate dying between the write and the rename."""
        raise KeyboardInterrupt

    monkeypatch.setattr(type(target), "replace", no_rename)
    try:
        store.write_atomic(target, b"new")
    except KeyboardInterrupt:
        pass
    assert target.read_bytes() == b"old"
    assert (tmp_path / "f.part").read_bytes() == b"new"


def test_meta_round_trip_keeps_unicode(tmp_path):
    """Provenance files are indented JSON, readable back, with non-ASCII kept as is."""
    path = tmp_path / "x.json"
    store.write_meta(path, {"name": "Xperia é", "n": 1})
    text = path.read_text(encoding="utf-8")
    assert "é" in text and text.endswith("\n") and '\n "n": 1' in text
    assert store.read_meta(path) == {"name": "Xperia é", "n": 1}


def test_unreadable_meta_is_none(tmp_path):
    """A missing, corrupt or non-object provenance file reads as None (download again)."""
    assert store.read_meta(tmp_path / "missing.json") is None
    bad = tmp_path / "bad.json"
    bad.write_text("{not json", encoding="utf-8")
    assert store.read_meta(bad) is None
    bad.write_text("[1, 2]", encoding="utf-8")
    assert store.read_meta(bad) is None
    bad.write_bytes(b"\xff\xfe")
    assert store.read_meta(bad) is None


def test_tsv_round_trip_sorted_by_brand_then_slug(tmp_path):
    """phones.tsv has its header, rows sorted by brand and slug, and reads back."""
    path = tmp_path / "phones.tsv"
    rows = {
        "b-2": {"slug": "b-2", "brand": "zeta", "kind": "phone", "announced": "2025 Q1"},
        "c-3": {"slug": "c-3", "brand": "acme", "kind": "watch", "announced": "2024"},
        "a-1": {"slug": "a-1", "brand": "zeta", "kind": "tablet", "announced": ""},
    }
    store.write_tsv(rows, path)
    assert path.read_text(encoding="utf-8").splitlines() == [
        "slug\tbrand\tkind\tannounced",
        "c-3\tacme\twatch\t2024",
        "a-1\tzeta\ttablet\t",
        "b-2\tzeta\tphone\t2025 Q1",
    ]
    assert store.read_tsv(path) == rows


def test_tsv_cells_cannot_break_the_format(tmp_path):
    """Tabs and line breaks inside a value become single spaces."""
    path = tmp_path / "phones.tsv"
    store.write_tsv({"a-1": {"slug": "a-1", "brand": "x\ty", "kind": "phone"}}, path)
    assert store.read_tsv(path)["a-1"] == {
        "slug": "a-1",
        "brand": "x y",
        "kind": "phone",
        "announced": "",
    }


def test_read_tsv_of_missing_or_empty_file_is_empty(tmp_path):
    """No file, or an empty one, means no rows."""
    assert store.read_tsv(tmp_path / "nope.tsv") == {}
    empty = tmp_path / "empty.tsv"
    empty.write_text("")
    assert store.read_tsv(empty) == {}


def test_read_tsv_skips_blank_lines(tmp_path):
    """Blank lines between rows are ignored."""
    path = tmp_path / "p.tsv"
    path.write_text("slug\tbrand\na-1\tx\n\nb-2\ty\n", encoding="utf-8")
    assert list(store.read_tsv(path)) == ["a-1", "b-2"]


def test_failed_tsv_round_trip(data):
    """failed.tsv keeps one latest failure per slug; reasons are flattened to one line."""
    store.write_failed(
        {"a-1": {"failed_at": "2026-01-01T00:00:00Z", "slug": "a-1", "reason": "x\ny\tz"}}
    )
    assert data.failed_tsv.read_text(encoding="utf-8").splitlines() == [
        "failed_at\tslug\treason",
        "2026-01-01T00:00:00Z\ta-1\tx y z",
    ]
    assert store.read_failed() == {
        "a-1": {"failed_at": "2026-01-01T00:00:00Z", "slug": "a-1", "reason": "x y z"}
    }


def test_old_append_only_failed_file_reads_as_latest_per_slug(data):
    """An older file (no header, repeated slugs, junk lines) still reads: the last entry wins."""
    data.failed_tsv.parent.mkdir(parents=True)
    data.failed_tsv.write_text(
        "t1\ta-1\tfirst\nbroken line\nt2\ta-1\tsecond\nt3\tb-2\tother\treason with\ttabs\n",
        encoding="utf-8",
    )
    failed = store.read_failed()
    assert failed["a-1"]["reason"] == "second"
    assert failed["b-2"]["reason"] == "other\treason with\ttabs"
    assert set(failed) == {"a-1", "b-2"}


def test_read_failed_without_file_is_empty(data):
    """No failed.tsv: nothing failing."""
    assert not data.failed_tsv.exists()
    assert not store.read_failed()


def test_write_failed_removes_the_file_when_nothing_fails(data):
    """An empty failure list deletes failed.tsv (and is fine if it never existed)."""
    store.write_failed({})
    data.failed_tsv.parent.mkdir(parents=True)
    data.failed_tsv.write_text("x")
    store.write_failed({})
    assert not data.failed_tsv.exists()


def test_meta_file_is_valid_json_on_disk(tmp_path):
    """Provenance can be read by any JSON reader."""
    path = tmp_path / "m.json"
    store.write_meta(path, {"a": [1, 2]})
    assert json.loads(path.read_text(encoding="utf-8")) == {"a": [1, 2]}


def test_read_tsv_skips_a_row_without_a_slug(data, caplog):
    """A hand-edited row with no slug is skipped with a warning, not a KeyError."""
    data.phones_tsv.parent.mkdir(parents=True, exist_ok=True)
    data.phones_tsv.write_text("slug\tbrand\nacme_one-1\tacme\n\tacme\n", encoding="utf-8")
    assert list(store.read_tsv(data.phones_tsv)) == ["acme_one-1"]
    assert "line 3 has no slug" in caplog.text

"""Writing files all or nothing, and finding the newest folder (common/files.py)."""

# pylint: disable=missing-function-docstring  # the test names say what they check

from pathlib import Path

import pytest

from src.common import files
from src.common.files import newest_folder, write_all


def test_every_file_is_written_text_or_bytes(tmp_path):
    write_all({tmp_path / "a.txt": "héllo\n", tmp_path / "b.bin": b"\x00\x01"})
    assert (tmp_path / "a.txt").read_text(encoding="utf-8") == "héllo\n"
    assert (tmp_path / "b.bin").read_bytes() == b"\x00\x01"
    assert not list(tmp_path.glob("*.part"))


def test_a_failure_while_replacing_puts_back_what_was_replaced(tmp_path, monkeypatch):
    old, fresh = tmp_path / "old.txt", tmp_path / "new.txt"
    old.write_text("before", encoding="utf-8")
    original = Path.replace

    def boom(self, target):
        if self.name == "second.txt.part":
            raise OSError("disk full")
        return original(self, target)

    monkeypatch.setattr(Path, "replace", boom)
    with pytest.raises(OSError):
        write_all({old: "after", fresh: "created", tmp_path / "second.txt": "x"})
    assert old.read_text(encoding="utf-8") == "before"  # back to what it was
    assert not fresh.exists()  # a file that did not exist is gone again
    assert not (tmp_path / "second.txt").exists()
    assert not list(tmp_path.glob("*.part"))


def test_a_failure_while_staging_leaves_the_files_alone(tmp_path, monkeypatch):
    target = tmp_path / "a.txt"
    target.write_text("before", encoding="utf-8")
    original = Path.write_text

    def boom(self, *args, **kwargs):
        if self.name == "b.txt.part":
            raise OSError("no space")
        return original(self, *args, **kwargs)

    monkeypatch.setattr(Path, "write_text", boom)
    with pytest.raises(OSError):
        write_all({target: "after", tmp_path / "b.txt": "x"})
    assert target.read_text(encoding="utf-8") == "before"
    assert not list(tmp_path.glob("*.part"))


def test_the_newest_folder_is_the_last_by_name_with_the_marker(tmp_path):
    assert newest_folder(tmp_path / "nowhere", "plan.json") is None
    assert newest_folder(tmp_path, "plan.json") is None
    for name, marked in (("2026-11-19", True), ("2026-11-20", True), ("2026-11-21", False)):
        (tmp_path / name).mkdir()
        if marked:
            (tmp_path / name / "plan.json").write_text("{}", encoding="utf-8")
    assert newest_folder(tmp_path, "plan.json") == tmp_path / "2026-11-20"
    assert files.newest_folder is newest_folder

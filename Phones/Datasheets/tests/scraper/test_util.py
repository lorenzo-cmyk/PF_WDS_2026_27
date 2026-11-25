"""The small helpers: logging goes to stderr, timestamps are UTC, hashes are hex."""

import logging
from datetime import datetime, timedelta, timezone

from src.scraper import util


def test_configure_logging_writes_bare_messages_to_stderr_only(monkeypatch, capsys):
    """Progress messages use stderr and leave stdout free."""
    root = logging.getLogger()
    monkeypatch.setattr(root, "handlers", [])  # basicConfig does nothing if there is a handler
    monkeypatch.setattr(root, "level", logging.WARNING)
    util.configure_logging()
    logging.getLogger("outside_src_test").info("hello")
    captured = capsys.readouterr()
    assert captured.err == "hello\n"
    assert captured.out == ""
    root.handlers.clear()


def test_utcnow_is_timezone_aware_utc():
    """The clock is UTC with a timezone attached."""
    assert util.utcnow().utcoffset() == timedelta(0)


def test_iso_format_is_second_precision_zulu():
    """Timestamps look like 2026-11-14T12:00:00Z, microseconds dropped."""
    assert util.iso(datetime(2026, 11, 14, 12, 0, 0, 999, tzinfo=timezone.utc)) == (
        "2026-11-14T12:00:00Z"
    )


def test_sha256_is_hex_digest():
    """The empty input has the well-known digest."""
    assert util.sha256(b"").startswith("e3b0c44298fc1c14")
    assert len(util.sha256(b"abc")) == 64


def test_text_decodes_leniently():
    """Invalid UTF-8 never raises: it becomes replacement characters."""
    assert util.text("café".encode()) == "café"
    assert util.text(b"a\xffb") == "a�b"

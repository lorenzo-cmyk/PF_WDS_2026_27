"""The command line: wiring and exit statuses."""

# pylint: disable=missing-function-docstring

import json
from contextlib import contextmanager

import pytest

from src.scraper import cli
from src.scraper.cli import EXIT_ERROR, EXIT_OK, EXIT_STOPPED
from src.scraper.errors import BrowserError
from src.scraper.fetch import Page

from .conftest import FakeFetcher


def factory(fetcher, seen=None):
    @contextmanager
    def browser(**options):
        if seen is not None:
            seen.update(options)
        yield fetcher

    return browser


def fetch(tmp_path, fetcher, *args):
    return cli.main(["fetch", "--delay", "0", *args], browser=factory(fetcher), root=tmp_path)


def test_fetch_saves_into_a_snapshot_named_after_the_day(tmp_path, monkeypatch):
    monkeypatch.setattr(cli.config, "RETRY_WAITS", ())
    seen = {}
    code = cli.main(
        ["fetch", "--delay", "0", "--headless", "--chrome", "/x/chrome", "--only", "tiny"],
        browser=factory(FakeFetcher(last=2), seen),
        root=tmp_path,
    )
    assert code == EXIT_OK
    assert seen == {"chrome": "/x/chrome", "headless": True, "cdp_url": None}
    (snapshot,) = tmp_path.iterdir()
    assert (snapshot / "plan.json").is_file()
    assert sorted(p.name for p in (snapshot / "tiny-9003").glob("page-*.html")) == [
        "page-0001.html",
        "page-0002.html",
    ]


@pytest.mark.parametrize("option", [["--max-pages", "0"], ["--max-pages", "-3"], ["--delay", "-1"]])
def test_a_limit_that_would_fetch_nothing_is_refused(tmp_path, option, capsys):
    with pytest.raises(SystemExit) as stop:
        cli.main(["fetch", *option], browser=factory(None), root=tmp_path)
    assert stop.value.code == 2 and "error" in capsys.readouterr().err


def test_fetch_exits_2_when_blocked(tmp_path, monkeypatch):
    monkeypatch.setattr(cli.config, "RETRY_WAITS", ())
    denied = Page(403, b"denied", None, None)
    code = fetch(tmp_path, FakeFetcher(last=2, script={1: [denied]}), "--snapshot", "s")
    assert code == EXIT_STOPPED


def test_fetch_exits_1_when_chrome_cannot_start(tmp_path):
    @contextmanager
    def broken(**_options):
        raise BrowserError("no Chrome found")
        yield  # pragma: no cover

    assert cli.main(["fetch"], browser=broken, root=tmp_path) == EXIT_ERROR


def test_fetch_warns_about_cut_off_slices(tmp_path, caplog):
    fetch(tmp_path, FakeFetcher(last=1, total=900), "--only", "tiny", "--max-pages", "1")
    assert "cut off at 14 pages: tiny-9003" in caplog.text


def test_status_without_a_snapshot(tmp_path, capsys):
    assert cli.main(["status"], root=tmp_path / "none") == EXIT_ERROR
    assert "no snapshot with a plan yet" in capsys.readouterr().out


def test_status_reports_progress_and_what_is_left(tmp_path, capsys):
    fetch(tmp_path, FakeFetcher(last=3), "--snapshot", "2026-01-01", "--only", "apple,tiny")
    capsys.readouterr()
    assert cli.main(["status"], root=tmp_path) == EXIT_OK

    out = capsys.readouterr().out
    assert "snapshot 2026-01-01: 2/6 slices complete, 6 pages, 18 product tiles" in out
    assert "to fetch 4: big-one-9002-2023, big-one-9002-2024" in out
    assert "cut off" not in out


def test_status_names_the_slices_that_are_cut_off(tmp_path, capsys):
    fetch(
        tmp_path,
        FakeFetcher(last=1, total=900),
        "--snapshot",
        "a",
        "--only",
        "tiny",
        "--max-pages",
        "1",
    )
    capsys.readouterr()
    assert cli.main(["status", "--snapshot", "a"], root=tmp_path) == EXIT_OK
    assert "cut off at 14 pages 1: tiny-9003" in capsys.readouterr().out


def test_status_of_a_complete_snapshot_lists_nothing_to_fetch(tmp_path, capsys):
    fetch(tmp_path, FakeFetcher(last=1), "--snapshot", "a")
    capsys.readouterr()
    cli.main(["status", "--snapshot", "a"], root=tmp_path)
    out = capsys.readouterr().out
    assert "6/6 slices complete" in out and "to fetch" not in out


def test_status_does_not_call_a_slice_complete_when_the_count_says_pages_are_missing(
    tmp_path, capsys
):
    fetch(tmp_path, FakeFetcher(last=1), "--snapshot", "a", "--only", "tiny")
    manifest = tmp_path / "a" / "tiny-9003" / "manifest.json"
    raw = json.loads(manifest.read_text())
    raw["total"] = 50  # 50 products take 2 pages, but only page 1 is saved and last_page is 1
    manifest.write_text(json.dumps(raw))
    capsys.readouterr()

    cli.main(["status", "--snapshot", "a"], root=tmp_path)
    out = capsys.readouterr().out
    assert "0/6 slices complete" in out and "tiny-9003" in out


def test_status_reports_how_much_of_the_catalogue_the_slices_announce(tmp_path, capsys):
    fetch(tmp_path, FakeFetcher(last=1), "--snapshot", "a")  # 6 slices x 36 products announced
    capsys.readouterr()
    cli.main(["status", "--snapshot", "a"], root=tmp_path)
    assert "coverage: the slices announce 216 of 635 products" in capsys.readouterr().out


def test_status_is_silent_about_coverage_when_the_slices_add_up(tmp_path, capsys):
    fake = FakeFetcher(last=1)
    fake.catalog_total = 216
    fetch(tmp_path, fake, "--snapshot", "a")
    capsys.readouterr()
    cli.main(["status", "--snapshot", "a"], root=tmp_path)
    assert "coverage" not in capsys.readouterr().out

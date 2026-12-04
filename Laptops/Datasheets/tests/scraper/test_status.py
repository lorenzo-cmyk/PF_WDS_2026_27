"""`status`: what is saved and where it came from."""

# pylint: disable=missing-function-docstring  # the test names say what they check
from src.scraper import status
from src.scraper.store import write_atomic, write_failed, write_meta


def run(net, capsys):
    """Run `status` and return what it logged."""
    status.cmd_status(net, None)
    return capsys.readouterr().err


def test_nothing_saved(net, capsys):
    assert "library index: not saved (run `discover`)" in run(net, capsys)


def test_a_page_without_its_provenance_is_not_saved(net, data, capsys):
    write_atomic(data.page, b"<html></html>")
    assert "not saved" in run(net, capsys)


def test_a_page_from_the_site(net, data, capsys):
    write_atomic(data.page, b"x" * 4096)
    write_meta(
        data.meta,
        {
            "source": "live",
            "downloaded_at": "2026-11-29T10:00:00Z",
            "bytes": 4096,
            "notebooks_found": 17753,
        },
    )
    out = run(net, capsys)
    assert "saved 2026-11-29 from the site (4 KB, the page announces 17753 notebooks)" in out
    assert "Wayback" not in out


def test_a_page_from_wayback_says_why_the_site_was_not_used(net, data, capsys):
    write_atomic(data.page, b"x")
    write_meta(
        data.meta,
        {
            "source": "wayback",
            "snapshot": "2026-07-23T19:37:54Z",
            "downloaded_at": "2026-11-29T10:00:00Z",
            "live_note": "notebookcheck block page",
            "bytes": 1,
        },
    )
    out = run(net, capsys)
    assert "from Wayback capture of 2026-07-23" in out
    assert "the site was not used: notebookcheck block page" in out


def test_notebook_pages_are_counted_by_source(net, data, capsys):
    assert "notebook pages: none saved (run `pages`)" in run(net, capsys)
    for nbc_id, source in ((1, "live"), (2, "live"), (3, "wayback")):
        write_atomic(data.pages_dir / f"{nbc_id}.html", b"x")
        write_meta(data.pages_dir / f"{nbc_id}.json", {"source": source})
    assert "notebook pages: 3 saved (2 from live, 1 from wayback)" in run(net, capsys)


def test_failing_pages_are_mentioned(net, capsys):
    write_failed({9: {"failed_at": "2026-11-29T10:00:00Z", "id": 9, "reason": "HTTP 404"}})
    out = run(net, capsys)
    assert "1 failing" in out and "HTTP 404" in out

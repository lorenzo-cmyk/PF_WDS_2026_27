"""`discover`: the library index from the site, with Wayback as the fallback, saved with its
provenance."""

# pylint: disable=missing-function-docstring  # the test names say what they check

import json
from types import SimpleNamespace

import pytest

from src.scraper import discover
from src.scraper.config import CAPTURE_TRIES, CDX, INDEX_URL
from src.scraper.errors import LiveBlocked, Offline, Unavailable
from src.scraper.net import Net
from src.scraper.util import sha256

from .support import FakeTransport, http_error, library_page

PAGE = library_page(count=17753).encode()
OLD_PAGE = library_page(count=17000).encode()
WAYBACK = "https://web.archive.org/web/"
CAPTURES = json.dumps([["timestamp"], ["20260101000000"], ["20260723193754"]]).encode()
CAPTURES3 = json.dumps(
    [["timestamp"], ["20250101000000"], ["20260101000000"], ["20260723193754"]]
).encode()
SERVED = f"{WAYBACK}20260723193754id_/{INDEX_URL}"
BLOCK = b"<html><title>Just a moment...</title></html>"


def run(net, refresh=False):
    """Run `discover`."""
    discover.cmd_discover(net, SimpleNamespace(refresh=refresh))


def meta_of(data):
    return json.loads(data.meta.read_text(encoding="utf-8"))


def test_the_page_is_saved_as_received_with_its_provenance(site, net, data, capsys):
    site.route(INDEX_URL, PAGE)
    run(net)
    assert data.page.read_bytes() == PAGE
    meta = meta_of(data)
    assert meta["source"] == "live" and meta["snapshot"] is None and meta["url"] == INDEX_URL
    assert (meta["sha256"], meta["bytes"], meta["notebooks_found"]) == (
        sha256(PAGE),
        len(PAGE),
        17753,
    )
    assert meta["downloaded_at"].endswith("Z") and "live_note" not in meta
    assert not list(data.library_dir.glob("*.part"))
    assert "the page announces 17753 notebooks" in capsys.readouterr().err
    assert site.urls() == [INDEX_URL]  # this page and no other


def test_a_saved_page_is_not_downloaded_again(site, net, data):
    site.route(INDEX_URL, PAGE)
    run(net)
    run(net)
    assert site.urls() == [INDEX_URL]
    assert data.page.read_bytes() == PAGE


def test_a_page_without_its_provenance_is_downloaded_again(site, net, data):
    site.route(INDEX_URL, PAGE)
    run(net)
    data.meta.unlink()
    run(net)
    assert len(site.urls()) == 2 and data.meta.exists()


def test_refresh_downloads_it_again_and_replaces_it(site, net, data):
    site.route(INDEX_URL, OLD_PAGE, PAGE)
    run(net)
    run(net, refresh=True)
    assert data.page.read_bytes() == PAGE and meta_of(data)["notebooks_found"] == 17753


def test_a_failed_refresh_keeps_the_old_page(site, net, data):
    site.route(INDEX_URL, OLD_PAGE, http_error(500))
    run(net)
    with pytest.raises(Unavailable):
        run(Net(site, no_wayback=True), refresh=True)
    assert data.page.read_bytes() == OLD_PAGE and meta_of(data)["notebooks_found"] == 17000


@pytest.mark.parametrize(
    "live", [http_error(429), http_error(403), BLOCK, http_error(503), b"<html>login</html>"]
)
def test_when_the_site_does_not_serve_the_page_wayback_does(site, net, data, live, capsys):
    site.route(INDEX_URL, live)
    site.route(CDX, CAPTURES)
    site.route(WAYBACK, (OLD_PAGE, SERVED))
    run(net)
    assert data.page.read_bytes() == OLD_PAGE
    meta = meta_of(data)
    assert meta["source"] == "wayback" and meta["snapshot"] == "2026-07-23T19:37:54Z"
    assert meta["snapshot_url"] == SERVED.replace("id_/", "/", 1) and meta["live_note"]
    assert "trying Wayback" in capsys.readouterr().err


def test_the_capture_actually_served_is_the_one_recorded(site, net, data):
    site.route(INDEX_URL, http_error(429))
    site.route(CDX, CAPTURES)
    site.route(WAYBACK, (OLD_PAGE, f"{WAYBACK}20260725000000id_/{INDEX_URL}"))
    run(net)
    assert meta_of(data)["snapshot"] == "2026-07-25T00:00:00Z"


def test_an_unusable_newest_capture_is_skipped_for_the_next_one(site, net, data):
    """The newest capture can be in an encoding this Python cannot read: the one before it is
    tried, and the provenance says what was skipped."""
    site.route(INDEX_URL, http_error(429))
    site.route(CDX, CAPTURES3)
    site.route(
        WAYBACK,
        Unavailable("the response is zstd-compressed and this Python (< 3.14) cannot read it"),
        (b"<html>not the page</html>", SERVED),
        (OLD_PAGE, f"{WAYBACK}20250101000000id_/{INDEX_URL}"),
    )
    run(net)
    meta = meta_of(data)
    assert meta["snapshot"] == "2025-01-01T00:00:00Z"
    assert len(meta["wayback_skipped"]) == 2 and "zstd" in meta["wayback_skipped"][0]
    assert "not the library index" in meta["wayback_skipped"][1]
    assert data.page.read_bytes() == OLD_PAGE


def test_the_newest_captures_are_asked_for_in_one_lookup(site, net):
    site.route(INDEX_URL, http_error(429))
    site.route(CDX, CAPTURES)
    site.route(WAYBACK, (OLD_PAGE, SERVED))
    run(net)
    assert (
        site.urls("cdx") == [site.urls("cdx")[0]]
        and f"limit=-{CAPTURE_TRIES}" in site.urls("cdx")[0]
    )
    assert len(site.urls("wayback")) == 1  # the newest was good: the others are not downloaded


def test_when_every_capture_tried_fails_every_reason_is_reported(site, net, data):
    site.route(INDEX_URL, http_error(500))
    site.route(CDX, CAPTURES)
    site.route(WAYBACK, http_error(404))
    with pytest.raises(
        Unavailable, match="HTTP 500; wayback: capture .*HTTP 404; capture .*HTTP 404"
    ):
        run(net)
    assert not data.page.exists()


def test_a_blocked_site_and_no_usable_capture_leave_the_page_for_later(site, net, data):
    site.route(INDEX_URL, http_error(429))
    site.route(CDX, b"[]")
    with pytest.raises(LiveBlocked, match="the library index \\(no wayback capture\\)"):
        run(net)
    assert not data.page.exists()


def test_a_capture_that_is_not_the_page_is_not_used(site, net, data):
    site.route(INDEX_URL, http_error(429))
    site.route(CDX, CAPTURES)
    site.route(WAYBACK, (b"<html>a login wall</html>", SERVED))
    with pytest.raises(LiveBlocked, match="not the library index"):
        run(net)
    assert not data.page.exists()


def test_a_site_that_fails_and_no_capture_is_an_unavailable_page(site, net):
    site.route(INDEX_URL, http_error(500))
    site.route(CDX, b"[]")
    with pytest.raises(Unavailable, match="HTTP 500; wayback: no wayback capture"):
        run(net)


def test_no_wayback_never_asks_the_archive(site, data):
    site.route(INDEX_URL, http_error(429))
    with pytest.raises(LiveBlocked):
        run(Net(site, no_wayback=True))
    assert site.urls() == [INDEX_URL] and not data.page.exists()


def test_wayback_only_never_asks_the_site(site, data):
    site.route(CDX, CAPTURES)
    site.route(WAYBACK, (OLD_PAGE, SERVED))
    run(Net(site, wayback_only=True))
    assert INDEX_URL not in site.urls()
    meta = meta_of(data)
    assert meta["source"] == "wayback" and meta["live_note"] == "--wayback-only"


def test_wayback_only_without_a_capture_is_unavailable(site):
    site.route(CDX, b"[]")
    with pytest.raises(Unavailable, match="no wayback capture"):
        run(Net(site, wayback_only=True))


def test_a_proxy_swap_gets_the_page_from_the_site_without_wayback(site, data):
    """With --socks5 a block swaps the proxy and the page comes from the site after all."""
    site.route(INDEX_URL, http_error(429), PAGE)
    site.swap_answers = [True]
    run(Net(site))
    assert meta_of(data)["source"] == "live" and not any("archive" in u for u in site.urls())


def test_offline_stops_before_requesting_and_saved_pages_still_work(data):
    with pytest.raises(Offline):
        run(Net(FakeTransport(offline=True)))
    assert not data.page.exists()
    data.library_dir.mkdir(parents=True)
    data.page.write_bytes(PAGE)
    data.meta.write_text("{}", encoding="utf-8")
    run(Net(FakeTransport(offline=True)))  # saved: nothing to request


def test_a_page_with_no_notebook_count_is_not_saved_as_the_index(site, net, data):
    site.route(INDEX_URL, b"<html><title>Sorting by manufacturer - x</title></html>")
    site.route(CDX, b"[]")
    with pytest.raises(Unavailable):
        run(net)
    assert not data.page.exists()

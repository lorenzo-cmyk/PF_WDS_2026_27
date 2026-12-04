"""The sources and their policy: the site's pages and blocks, Wayback captures, other sites."""

import json
from datetime import datetime, timezone
from urllib.parse import quote

import pytest

from src.scraper.config import ARCHIVE_HEADERS, CDX, INDEX_URL, LIVE_HEADERS, LIVE_TIMEOUT
from src.scraper.errors import LiveBlocked, Offline, Unavailable, WaybackRateLimited
from src.scraper.net import MAX_ODD_PAGES, Net

from .support import FakeTransport, http_error, library_page

PAGE = INDEX_URL
OTHER = "https://example.test/list.txt"
BLOCK = b"<html><title>Just a moment...</title>Too Many Requests</html>"
CAPTURES = json.dumps([["timestamp"], ["20250101000000"], ["20260723193754"]]).encode()


def index(html):
    """Whether a page is the library index, the check `live` is given in these tests."""
    return "notebooks found" in html


def test_live_returns_the_page_with_browser_headers(site, net):
    """A good page is returned as bytes; the request carries the site's headers and timeout."""
    site.route(PAGE, library_page().encode())
    assert net.live(PAGE, index) == library_page().encode()
    kind, url, headers, timeout = site.calls[0]
    assert (kind, url, headers, timeout) == ("live", PAGE, LIVE_HEADERS, LIVE_TIMEOUT)


def test_live_without_a_check_accepts_anything_not_blocked(site, net):
    """No `expect`: any page that is not a block is returned."""
    site.route(PAGE, b"<html>whatever</html>")
    assert net.live(PAGE) == b"<html>whatever</html>"


@pytest.mark.parametrize("code", [403, 429])
def test_live_block_statuses_end_site_requests(site, net, code):
    """HTTP 403/429 raise LiveBlocked and no further request is made to the site."""
    site.route(PAGE, http_error(code))
    with pytest.raises(LiveBlocked):
        net.live(PAGE)
    assert net.live_blocked
    with pytest.raises(LiveBlocked):
        net.live(PAGE)
    assert len(site.calls) == 1


def test_live_block_page_is_a_block(site, net):
    """A 200 that is a challenge page counts as a block."""
    site.route(PAGE, BLOCK)
    with pytest.raises(LiveBlocked):
        net.live(PAGE, index)
    assert site.swaps == [("live: notebookcheck block page", True)]


def test_other_http_errors_are_unavailable_not_blocks(site, net):
    """A 404 or 500 is an ordinary failure: the site stays usable."""
    site.route(PAGE, http_error(404))
    with pytest.raises(Unavailable, match="notebookcheck HTTP 404"):
        net.live(PAGE)
    assert not net.live_blocked


def test_wayback_only_never_contacts_the_site(site):
    """--wayback-only: live() refuses at once, with no request."""
    net = Net(site, wayback_only=True)
    with pytest.raises(LiveBlocked):
        net.live(PAGE)
    assert not site.calls


def test_a_block_swaps_the_proxy_and_asks_again(site, net):
    """With --socks5 a block is per IP: swap (with the pause) and request again."""
    site.route(PAGE, http_error(429), library_page().encode())
    site.swap_answers = [True]
    assert net.live(PAGE, index) == library_page().encode()
    assert site.swaps == [("live: notebookcheck blocks this IP (HTTP 429)", True)]
    assert len(site.calls) == 2
    assert not net.live_blocked


def test_blocks_on_every_proxy_end_the_run(site, net):
    """When the swap finds no proxy left, the run is blocked after all."""
    site.route(PAGE, BLOCK)
    site.swap_answers = [True, True, False]
    with pytest.raises(LiveBlocked):
        net.live(PAGE, index)
    assert len(site.calls) == 3
    assert net.live_blocked


def test_an_odd_page_without_proxies_is_returned_for_the_caller_to_reject(site, net):
    """Not the page asked for, no proxy to blame: hand it back."""
    site.route(PAGE, b"<html>some other page</html>")
    assert net.live(PAGE, index) == b"<html>some other page</html>"
    assert len(site.calls) == 1
    assert site.swaps == [("live: not the page asked for", False)]  # tried, no pause


def test_an_odd_page_drops_the_proxy_and_retries_on_the_next(site, net):
    """A proxy returning junk is dropped without pause; the next one gets the request."""
    site.route(PAGE, b"junk", library_page().encode())
    site.swap_answers = [True]
    assert net.live(PAGE, index) == library_page().encode()
    assert site.swaps == [("live: not the page asked for", False)]


def test_an_odd_page_is_accepted_after_max_odd_pages_proxies(site, net):
    """After MAX_ODD_PAGES proxies give the same junk, it is what the site serves."""
    site.route(PAGE, b"junk")
    site.swap_answers = [True] * 10
    assert net.live(PAGE, index) == b"junk"
    assert len(site.calls) == MAX_ODD_PAGES == 3
    assert len(site.swaps) == MAX_ODD_PAGES - 1


def test_the_newest_capture_is_the_last_row_of_the_index(site, net):
    """The index lists captures oldest first after a header; the newest is the last."""
    site.route(CDX, CAPTURES)
    assert net.captures(PAGE) == [datetime(2026, 7, 23, 19, 37, 54, tzinfo=timezone.utc)]
    kind, url, headers, _ = site.calls[0]
    assert kind == "cdx" and headers == ARCHIVE_HEADERS
    assert f"url={quote(PAGE, safe='')}" in url and url.endswith("&limit=-1")
    assert "filter=statuscode:200" in url and "filter=mimetype:text/html" in url


def test_several_captures_come_newest_first(site, net):
    """Asking for more than one: the index is asked for that many, and they are reversed."""
    site.route(CDX, CAPTURES)
    found = net.captures(PAGE, 3)
    assert site.calls[0][1].endswith("&limit=-3")
    assert found == [
        datetime(2026, 7, 23, 19, 37, 54, tzinfo=timezone.utc),
        datetime(2025, 1, 1, tzinfo=timezone.utc),
    ]


@pytest.mark.parametrize("body", [b"", b"[]", b'[["timestamp"]]'])
def test_no_captures_is_an_empty_list(site, net, body):
    """No captures (or only the header row): nothing."""
    site.route(CDX, body)
    assert net.captures(PAGE) == []


@pytest.mark.parametrize(
    "body",
    [
        b"<html>proxy junk</html>",
        b'[["t"],["not a date"]]',
        b'[["t"],[]]',
        b'[["t"],5]',
        b'{"a":1}',
    ],
)
def test_what_is_not_a_capture_list_is_no_captures(site, net, body):
    """Junk from a proxy is not an error: there is just no capture."""
    site.route(CDX, body)
    assert net.captures(PAGE) == []


def test_a_429_from_the_index_is_a_rate_limit(site, net):
    """HTTP 429 from the index stops the run."""
    site.route(CDX, http_error(429))
    with pytest.raises(WaybackRateLimited):
        net.captures(PAGE)


def test_another_http_error_from_the_index_is_no_capture(site, net):
    """Any other HTTP error means: no capture."""
    site.route(CDX, http_error(404))
    assert net.captures(PAGE) == []


def test_the_index_being_down_is_no_capture_with_a_message(site, net, capsys):
    """An unreachable index is not fatal: the log says so, and there is no capture."""
    site.route(CDX, Unavailable("cdx unreachable"))
    assert net.captures(PAGE) == []
    assert "wayback index unreachable" in capsys.readouterr().err


def test_wayback_returns_bytes_and_final_url(site, net):
    """The raw capture is requested at the timestamp; the final URL is returned too."""
    final = "https://web.archive.org/web/20260723200000id_/" + PAGE
    site.route("https://web.archive.org/web/", (b"archived", final))
    assert net.wayback(PAGE, "20260723193754") == (b"archived", final)
    assert site.calls[0][1] == f"https://web.archive.org/web/20260723193754id_/{PAGE}"
    assert site.calls[0][0] == "wayback"


def test_wayback_429_and_other_errors(site, net):
    """429 is a rate limit; any other HTTP error is just unavailable."""
    site.route("https://web.archive.org/web/", http_error(429))
    with pytest.raises(WaybackRateLimited):
        net.wayback(PAGE, "20260101000000")
    site.routes.clear()
    site.route("https://web.archive.org/web/", http_error(404))
    with pytest.raises(Unavailable, match="wayback HTTP 404"):
        net.wayback(PAGE, "20260101000000")


def test_web_returns_the_file(site, net):
    """Any other site: the bytes as served, with the archive-style headers."""
    site.route(OTHER, b"data")
    assert net.web(OTHER) == b"data"
    assert site.calls[0][0] == "web" and site.calls[0][2] == ARCHIVE_HEADERS


def test_web_http_error_names_the_host(site, net):
    """An HTTP error becomes Unavailable naming the site."""
    site.route(OTHER, http_error(404))
    with pytest.raises(Unavailable, match="example.test HTTP 404"):
        net.web(OTHER)


def test_offline_follows_the_transport(site):
    """Net.offline is the transport's setting, and requests then raise Offline."""
    assert not Net(site).offline
    offline = Net(FakeTransport(offline=True))
    assert offline.offline
    with pytest.raises(Offline):
        offline.web(OTHER)

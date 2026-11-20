"""The sources and their policy: gsmarena pages and blocks, Wayback captures, pictures,
other sites."""

import json
from datetime import datetime, timezone
from urllib.parse import quote

import pytest

from src.scraper.config import ARCHIVE_HEADERS, CDN_HEADERS, CDX, COMBOS_URL, LIVE_HEADERS
from src.scraper.errors import LiveBlocked, Offline, Unavailable, WaybackRateLimited
from src.scraper.net import MAX_ODD_PAGES, Net

from .support import JPEG, PNG, FakeTransport, http_error, spec_page

PAGE = "https://www.gsmarena.com/acme_one-1.php"
BLOCK = b"<html>Too Many Requests</html>"
CAPTURES = json.dumps([["timestamp"], ["20250101000000"], ["20260723193754"]]).encode()


def spec(html):
    """Whether a page is a spec page, the check `live` is given in these tests."""
    return "specs-list" in html


def test_live_returns_the_page_with_browser_headers(site, net):
    """A good page is returned as bytes; the request carries the gsmarena headers."""
    site.route(PAGE, spec_page().encode())
    assert net.live(PAGE, spec) == spec_page().encode()
    kind, url, headers, timeout = site.calls[0]
    assert (kind, url, headers, timeout) == ("live", PAGE, LIVE_HEADERS, 30)


def test_live_without_a_check_accepts_anything_not_blocked(site, net):
    """No `expect`: any page that is not a block is returned."""
    site.route(PAGE, b"<html>whatever</html>")
    assert net.live(PAGE) == b"<html>whatever</html>"


@pytest.mark.parametrize("code", [403, 429])
def test_live_block_statuses_end_gsmarena_requests(site, net, code):
    """HTTP 403/429 raise LiveBlocked and no further request is made to gsmarena."""
    site.route(PAGE, http_error(code))
    with pytest.raises(LiveBlocked):
        net.live(PAGE)
    assert net.live_blocked
    with pytest.raises(LiveBlocked):
        net.live(PAGE)
    assert len(site.calls) == 1


def test_live_block_page_is_a_block(site, net):
    """A 200 that is a rate-limit page counts as a block."""
    site.route(PAGE, BLOCK)
    with pytest.raises(LiveBlocked):
        net.live(PAGE, spec)
    assert site.swaps == [("live: gsmarena block page", True)]


def test_other_http_errors_are_unavailable_not_blocks(site, net):
    """A 404 or 500 is an ordinary failure: gsmarena stays usable."""
    site.route(PAGE, http_error(404))
    with pytest.raises(Unavailable, match="gsmarena HTTP 404"):
        net.live(PAGE)
    assert not net.live_blocked


def test_wayback_only_never_contacts_gsmarena(site):
    """--wayback-only: live() refuses at once, with no request."""
    net = Net(site, wayback_only=True)
    with pytest.raises(LiveBlocked):
        net.live(PAGE)
    assert not site.calls


def test_a_block_swaps_the_proxy_and_asks_again(site, net):
    """With --socks5 a block is per IP: swap (with the pause) and request again."""
    site.route(PAGE, http_error(429), spec_page().encode())
    site.swap_answers = [True]
    assert net.live(PAGE, spec) == spec_page().encode()
    assert site.swaps == [("live: gsmarena blocks this IP (HTTP 429)", True)]
    assert len(site.calls) == 2
    assert not net.live_blocked


def test_blocks_on_every_proxy_end_the_run(site, net):
    """When the swap finds no proxy left, the run is blocked after all."""
    site.route(PAGE, BLOCK)
    site.swap_answers = [True, True, False]
    with pytest.raises(LiveBlocked):
        net.live(PAGE, spec)
    assert len(site.calls) == 3
    assert net.live_blocked


def test_an_odd_page_without_proxies_is_returned_for_the_caller_to_reject(site, net):
    """Not the page asked for, no proxy to blame: hand it back."""
    site.route(PAGE, b"<html>some other page</html>")
    assert net.live(PAGE, spec) == b"<html>some other page</html>"
    assert len(site.calls) == 1
    assert site.swaps == [("live: not the page asked for", False)]  # tried, no pause


def test_an_odd_page_drops_the_proxy_and_retries_on_the_next(site, net):
    """A proxy returning junk is dropped without pause; the next one gets the request."""
    site.route(PAGE, b"junk", spec_page().encode())
    site.swap_answers = [True]
    assert net.live(PAGE, spec) == spec_page().encode()
    assert site.swaps == [("live: not the page asked for", False)]


def test_an_odd_page_is_accepted_after_max_odd_pages_proxies(site, net):
    """After MAX_ODD_PAGES proxies give the same junk, it is what gsmarena serves."""
    site.route(PAGE, b"junk")
    site.swap_answers = [True] * 10
    assert net.live(PAGE, spec) == b"junk"
    assert len(site.calls) == MAX_ODD_PAGES == 3
    assert len(site.swaps) == MAX_ODD_PAGES - 1


def test_newest_capture_is_the_last_row_of_the_index(site, net):
    """The index lists captures oldest first after a header; the newest is the last."""
    site.route(CDX, CAPTURES)
    assert net.newest_capture(PAGE) == datetime(2026, 7, 23, 19, 37, 54, tzinfo=timezone.utc)
    kind, url, headers, _ = site.calls[0]
    assert kind == "cdx" and headers == ARCHIVE_HEADERS
    assert f"url={quote(PAGE, safe='')}" in url
    assert "filter=statuscode:200" in url and "filter=mimetype:text/html" in url


@pytest.mark.parametrize("body", [b"", b"[]", b'[["timestamp"]]'])
def test_newest_capture_none_without_captures(site, net, body):
    """No captures (or only the header row): None."""
    site.route(CDX, body)
    assert net.newest_capture(PAGE) is None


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
def test_newest_capture_none_for_what_is_not_a_capture_list(site, net, body):
    """Junk from a proxy is not an error: gsmarena is used instead."""
    site.route(CDX, body)
    assert net.newest_capture(PAGE) is None


def test_newest_capture_429_is_a_rate_limit(site, net):
    """HTTP 429 from the index stops the run."""
    site.route(CDX, http_error(429))
    with pytest.raises(WaybackRateLimited):
        net.newest_capture(PAGE)


def test_newest_capture_other_http_error_is_no_capture(site, net):
    """Any other HTTP error means: no capture, go to gsmarena."""
    site.route(CDX, http_error(404))
    assert net.newest_capture(PAGE) is None


def test_newest_capture_index_down_falls_back_with_a_message(site, net, capsys):
    """An unreachable index is not fatal: the log says gsmarena is used instead."""
    site.route(CDX, Unavailable("cdx unreachable"))
    assert net.newest_capture(PAGE) is None
    assert "using gsmarena" in capsys.readouterr().err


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


def test_picture_comes_from_the_cdn_first(site, net):
    """The CDN's valid image is used; the Wayback Machine is not asked."""
    site.route("https://fdn2.gsmarena.com/", JPEG)
    assert net.picture("https://fdn2.gsmarena.com/a.jpg") == (JPEG, "cdn")
    assert [c[0] for c in site.calls] == ["cdn"]
    assert site.calls[0][2] == CDN_HEADERS


@pytest.mark.parametrize(
    "failure", [b"<html>not an image</html>", http_error(404), Unavailable("x")]
)
def test_picture_falls_back_to_wayback_when_the_cdn_fails(site, net, failure):
    """A non-image, an HTTP error or an unreachable CDN all lead to the Wayback Machine."""
    site.route("https://fdn2.gsmarena.com/", failure)
    site.route("https://web.archive.org/web/", PNG)
    assert net.picture("https://fdn2.gsmarena.com/a.jpg") == (PNG, "wayback")
    assert (
        site.calls[1][1]
        == "https://web.archive.org/web/29991231000000id_/https://fdn2.gsmarena.com/a.jpg"
    )


def test_picture_wayback_only_skips_the_cdn(site):
    """--wayback-only: the picture is taken from the Wayback Machine alone."""
    net = Net(site, wayback_only=True)
    site.route("https://web.archive.org/web/", PNG)
    assert net.picture("https://fdn2.gsmarena.com/a.png") == (PNG, "wayback")
    assert [c[0] for c in site.calls] == ["wayback"]


def test_picture_no_wayback_stops_after_the_cdn(site):
    """--no-wayback: when the CDN fails there is no second source."""
    net = Net(site, no_wayback=True)
    site.route("https://fdn2.gsmarena.com/", http_error(500))
    with pytest.raises(Unavailable, match="--no-wayback"):
        net.picture("https://fdn2.gsmarena.com/a.jpg")
    assert [c[0] for c in site.calls] == ["cdn"]


def test_picture_wayback_errors(site, net):
    """Wayback 429 is a rate limit, another HTTP error or a non-image is unavailable."""
    site.route("https://fdn2.gsmarena.com/", http_error(404))
    site.route("https://web.archive.org/web/", http_error(429))
    with pytest.raises(WaybackRateLimited):
        net.picture("https://fdn2.gsmarena.com/a.jpg")
    site.routes.pop()
    site.route("https://web.archive.org/web/", http_error(404))
    with pytest.raises(Unavailable, match="wayback HTTP 404"):
        net.picture("https://fdn2.gsmarena.com/a.jpg")
    site.routes.pop()
    site.route("https://web.archive.org/web/", b"<html>no</html>")
    with pytest.raises(Unavailable, match="no valid image"):
        net.picture("https://fdn2.gsmarena.com/a.jpg")


def test_web_returns_the_file(site, net):
    """Any other site: the bytes as served, with the archive-style headers."""
    site.route(COMBOS_URL, b"var phoneComboData = []")
    assert net.web(COMBOS_URL) == b"var phoneComboData = []"
    assert site.calls[0][0] == "web" and site.calls[0][2] == ARCHIVE_HEADERS


def test_web_http_error_names_the_host(site, net):
    """An HTTP error becomes Unavailable naming the site."""
    site.route(COMBOS_URL, http_error(404))
    with pytest.raises(Unavailable, match="aizhen-93.github.io HTTP 404"):
        net.web(COMBOS_URL)


def test_offline_follows_the_transport(site):
    """Net.offline is the transport's setting, and requests then raise Offline."""
    assert not Net(site).offline
    offline = Net(FakeTransport(offline=True))
    assert offline.offline
    with pytest.raises(Offline):
        offline.web(COMBOS_URL)

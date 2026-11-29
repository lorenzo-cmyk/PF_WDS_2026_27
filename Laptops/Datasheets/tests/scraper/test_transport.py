"""One request: pacing per kind of server, retries and backoff, and what a proxy changes."""

import gzip
import sys
import ssl
import zlib
from http.client import IncompleteRead
from urllib.error import URLError

import pytest

from src.scraper import transport
from src.scraper.config import ATTEMPTS, DELAYS, PROXY_COOLDOWN
from src.scraper.errors import Offline, ProxiesExhausted, ProxyDead, Unavailable
from src.scraper.socks5 import Proxy, ProxyPool
from src.scraper.transport import Transport

from .fake_socks import FakeSocks5Server, http_origin
from .support import FakeResponse, FakeUrlopen, closed_port, http_error

URL = "https://example.test/page"
HEADERS = {"User-Agent": "test"}


@pytest.fixture(name="urlopen")
def urlopen_fixture(monkeypatch):
    """A scripted urlopen in place of the real one (read when a Transport is built)."""

    def script(*outcomes):
        """Install the outcomes and return the recording urlopen."""
        fake = FakeUrlopen(*outcomes)
        monkeypatch.setattr(transport, "urlopen", fake)
        return fake

    return script


@pytest.fixture(name="proxied")
def proxied_fixture(monkeypatch):
    """A Transport over a pool of n proxies whose opener is a scripted urlopen."""

    def build(n_proxies, *outcomes):
        """Return (transport, pool, urlopen) with `n_proxies` proxies in the pool."""
        fake = FakeUrlopen(*outcomes)
        monkeypatch.setattr(transport, "build_opener", lambda _pool: fake)
        pool = ProxyPool([Proxy(f"p{n}.test") for n in range(n_proxies)])
        return Transport(pool=pool), pool, fake

    return build


def test_returns_body_and_final_url(urlopen):
    """The body comes back with the URL after redirects; headers and timeout are passed on."""
    fake = urlopen(FakeResponse(b"body", "https://example.test/final"))
    assert Transport().open("live", URL, HEADERS, timeout=30) == (
        b"body",
        "https://example.test/final",
    )
    assert fake.requests[0].full_url == URL
    assert fake.requests[0].get_header("User-agent") == "test"
    assert fake.timeouts == [30]


def test_gzip_bodies_are_decompressed(urlopen):
    """Content-Encoding: gzip is undone; other bodies are returned as received."""
    urlopen(FakeResponse(gzip.compress(b"hello"), headers={"Content-Encoding": "gzip"}))
    assert Transport().open("live", URL, HEADERS)[0] == b"hello"
    urlopen(FakeResponse(b"\x1f\x8bnot really gzip", headers={}))
    assert Transport().open("live", URL, HEADERS)[0] == b"\x1f\x8bnot really gzip"


def test_offline_never_requests(urlopen):
    """--offline raises Offline with the URL, before any request."""
    fake = urlopen(b"never")
    with pytest.raises(Offline) as caught:
        Transport(offline=True).open("live", URL, HEADERS)
    assert caught.value.args == (URL,)
    assert not fake.requests


def test_requests_to_one_kind_of_server_are_spaced(urlopen, clock):
    """The second request to the site waits DELAYS['live'] (plus jitter); the first does not."""
    urlopen(b"x")
    sender = Transport()
    sender.open("live", URL, HEADERS)
    assert clock.sleeps == []
    sender.open("live", URL, HEADERS)
    assert clock.sleeps == [DELAYS["live"] + 0.2]  # the jitter is pinned to its minimum


def test_the_delay_is_counted_from_the_last_request(urlopen, clock):
    """Time already passed counts: only the remainder is slept, and nothing after long enough."""
    urlopen(b"x")
    sender = Transport()
    sender.open("wayback", URL, HEADERS)
    clock.now += 1.0
    sender.open("wayback", URL, HEADERS)
    assert clock.sleeps == [pytest.approx(DELAYS["wayback"] - 1.0 + 0.2)]
    clock.now += 100
    sender.open("wayback", URL, HEADERS)
    assert len(clock.sleeps) == 1


def test_each_kind_of_server_has_its_own_pace(urlopen, clock):
    """A request to the Wayback Machine does not wait for the last request to the site."""
    urlopen(b"x")
    sender = Transport()
    for kind in ("live", "cdx", "wayback", "web"):
        sender.open(kind, URL, HEADERS)
    assert clock.sleeps == []


def test_a_5xx_is_retried_with_doubling_backoff_then_gives_up(urlopen, clock):
    """Four attempts for notebookcheck: pauses of 15, 30, 60 s, then Unavailable."""
    fake = urlopen(http_error(503))
    with pytest.raises(Unavailable, match=r"live unreachable \(HTTP 503\)"):
        Transport().open("live", URL, HEADERS)
    assert len(fake.requests) == ATTEMPTS["live"] == 4
    assert clock.sleeps == [15, 30, 60]


def test_a_5xx_that_recovers_returns_the_page(urlopen, clock):
    """Success on the second attempt, after one 15 s pause."""
    fake = urlopen(http_error(500), b"fine")
    assert Transport().open("live", URL, HEADERS)[0] == b"fine"
    assert len(fake.requests) == 2
    assert clock.sleeps == [15]


def test_the_cdx_lookup_gets_only_two_attempts(urlopen, clock):
    """The Wayback index is a mere lookup: one retry, then the caller moves on."""
    fake = urlopen(http_error(502))
    with pytest.raises(Unavailable, match="cdx unreachable"):
        Transport().open("cdx", URL, HEADERS)
    assert len(fake.requests) == ATTEMPTS["cdx"] == 2
    assert clock.sleeps == [15]


@pytest.mark.parametrize("code", [400, 403, 404, 429])
def test_other_http_errors_are_raised_to_the_caller(urlopen, clock, code):
    """4xx is not retried: the caller decides (block, missing page...)."""
    fake = urlopen(http_error(code))
    with pytest.raises(transport.HTTPError) as caught:
        Transport().open("live", URL, HEADERS)
    assert caught.value.code == code
    assert len(fake.requests) == 1
    assert clock.sleeps == []


@pytest.mark.parametrize(
    "failure",
    [
        URLError("name or service not known"),
        ConnectionResetError("reset"),
        TimeoutError("slow"),
        EOFError("truncated"),
        zlib.error("corrupt"),
        IncompleteRead(b"par"),
    ],
)
def test_network_errors_without_proxies_are_retried(urlopen, clock, failure):
    """Unreadable responses count as attempts and back off like a 5xx."""
    fake = urlopen(failure, b"ok")
    assert Transport().open("wayback", URL, HEADERS)[0] == b"ok"
    assert len(fake.requests) == 2
    assert clock.sleeps == [15]


def test_the_final_error_names_the_kind_of_failure(urlopen):
    """After the last attempt the message says what went wrong."""
    urlopen(TimeoutError("slow"))
    with pytest.raises(Unavailable, match=r"wayback unreachable \(TimeoutError\)"):
        Transport().open("wayback", URL, HEADERS)


def test_a_corrupt_gzip_body_is_a_network_error(urlopen):
    """A body that claims gzip but is not is retried like a truncated response."""
    fake = urlopen(FakeResponse(b"not gzip", headers={"Content-Encoding": "gzip"}), b"ok")
    assert Transport().open("web", URL, HEADERS)[0] == b"ok"
    assert len(fake.requests) == 2


# --- with --socks5 ---


def test_a_network_error_is_retried_at_once_on_the_same_proxy(proxied, clock):
    """With a proxy the failure is the proxy's: no backoff, no attempt used up."""
    sender, pool, fake = proxied(2, URLError("flaky"), b"ok")
    assert sender.open("live", URL, HEADERS)[0] == b"ok"
    assert len(fake.requests) == 2
    assert pool.current() == Proxy("p0.test")
    assert clock.sleeps == [DELAYS["live"] + 0.2]  # only the pacing: no backoff


def test_a_proxy_is_dropped_after_two_failed_requests_in_a_row(proxied):
    """Two failures in a row drop the proxy and the request moves on to the next one."""
    sender, pool, fake = proxied(2, URLError("a"), URLError("b"), b"ok")
    assert sender.open("live", URL, HEADERS)[0] == b"ok"
    assert pool.current() == Proxy("p1.test")
    assert len(fake.requests) == 3


def test_a_success_resets_the_failure_count(proxied):
    """Alternating failures and successes never drop the proxy."""
    sender, pool, _ = proxied(1, URLError("a"), b"ok", URLError("b"), b"ok")
    assert sender.open("web", URL, HEADERS)[0] == b"ok"
    assert sender.open("web", URL, HEADERS)[0] == b"ok"
    assert pool.current() == Proxy("p0.test")


def test_a_dead_proxy_is_dropped_at_once_and_costs_no_delay(proxied, clock):
    """Unreachable proxy: dropped on the first failure, the retry skips the pacing delay."""
    sender, pool, fake = proxied(2, URLError(ProxyDead("cannot reach")), b"ok")
    sender.open("live", URL, HEADERS)
    sender.open("live", URL, HEADERS)  # a later request is paced as usual
    assert pool.current() == Proxy("p1.test")
    assert len(fake.requests) == 3
    assert clock.sleeps == [DELAYS["live"] + 0.2]  # only for the third request


@pytest.mark.parametrize(
    "failure",
    [ssl.SSLCertVerificationError("self-signed"), URLError(ssl.SSLError("handshake"))],
)
def test_a_proxy_that_breaks_tls_is_dropped_at_once(proxied, failure):
    """A certificate that does not verify means the proxy intercepts HTTPS: never trusted."""
    sender, pool, _ = proxied(2, failure, b"ok")
    sender.open("live", URL, HEADERS)
    assert pool.current() == Proxy("p1.test")


def test_dead_proxies_do_not_use_up_the_attempts(proxied):
    """More dead proxies than ATTEMPTS in a row still end in success on the next proxy."""
    dead = [URLError(ProxyDead("dead"))] * (ATTEMPTS["live"] + 2)
    sender, pool, fake = proxied(ATTEMPTS["live"] + 3, *dead, b"ok")
    assert sender.open("live", URL, HEADERS)[0] == b"ok"
    assert len(fake.requests) == len(dead) + 1
    assert len(pool) == 1


def test_when_the_last_proxy_dies_the_run_stops(proxied):
    """No proxy left: ProxiesExhausted, never Unavailable."""
    sender, _, _ = proxied(2, URLError(ProxyDead("dead")))
    with pytest.raises(ProxiesExhausted):
        sender.open("live", URL, HEADERS)


def test_an_exhausted_pool_refuses_new_requests(proxied):
    """With every proxy gone, even a first request is refused before it is sent."""
    sender, pool, fake = proxied(1, b"ok")
    pool.drop("gone")
    with pytest.raises(ProxiesExhausted):
        sender.open("live", URL, HEADERS)
    assert not fake.requests


def test_a_5xx_still_uses_the_attempts_and_backoff_through_a_proxy(proxied, clock):
    """A server error is the site's, not the proxy's: backoff and attempts as usual."""
    sender, pool, fake = proxied(1, http_error(503))
    with pytest.raises(Unavailable):
        sender.open("live", URL, HEADERS)
    assert len(fake.requests) == 4
    assert clock.sleeps == [15, 30, 60]
    assert pool.current() == Proxy("p0.test")


def test_a_wayback_429_swaps_the_proxy_after_a_cooldown(proxied, clock):
    """The archive rate-limits by IP: drop the proxy, wait, retry on the next one."""
    sender, pool, fake = proxied(2, http_error(429), b"ok")
    assert sender.open("wayback", URL, HEADERS)[0] == b"ok"
    assert pool.current() == Proxy("p1.test")
    assert len(fake.requests) == 2
    assert clock.sleeps == [PROXY_COOLDOWN]


def test_a_wayback_429_on_the_last_proxy_ends_the_run_without_waiting(proxied, clock):
    """Nothing to wait for when no proxy is left."""
    sender, _, _ = proxied(1, http_error(429))
    with pytest.raises(ProxiesExhausted):
        sender.open("cdx", URL, HEADERS)
    assert clock.sleeps == []


def test_a_429_without_proxies_is_the_callers_problem(urlopen):
    """No --socks5: the Wayback 429 is raised so that the run can stop."""
    urlopen(http_error(429))
    with pytest.raises(transport.HTTPError) as caught:
        Transport().open("wayback", URL, HEADERS)
    assert caught.value.code == 429


def test_a_429_from_notebookcheck_is_not_swapped_here(proxied):
    """Only the archive's 429 is handled in the transport; notebookcheck's goes up to Net."""
    sender, pool, _ = proxied(2, http_error(429))
    with pytest.raises(transport.HTTPError):
        sender.open("live", URL, HEADERS)
    assert len(pool) == 2


def test_swap_proxy_without_proxies_does_nothing():
    """Without --socks5 there is nothing to swap, and no pause."""
    assert Transport().swap_proxy("blocked") is False


def test_swap_proxy_drops_pauses_and_asks_for_a_retry(proxied, clock):
    """With proxies: drop the current one, wait the cooldown, answer 'try again'."""
    sender, pool, _ = proxied(2)
    assert sender.swap_proxy("blocked") is True
    assert pool.current() == Proxy("p1.test")
    assert clock.sleeps == [PROXY_COOLDOWN]


def test_swap_proxy_can_skip_the_pause(proxied, clock):
    """Junk pages swap the proxy without a cooldown."""
    sender, _, _ = proxied(2)
    assert sender.swap_proxy("odd page", pause=False) is True
    assert clock.sleeps == []


def test_swap_proxy_on_the_last_proxy_does_not_wait(proxied, clock):
    """The pool is empty after it: the next open() raises ProxiesExhausted instead."""
    sender, pool, _ = proxied(1)
    assert sender.swap_proxy("blocked") is True
    assert not pool.current()
    assert clock.sleeps == []
    with pytest.raises(ProxiesExhausted):
        sender.open("live", URL, HEADERS)


def test_swap_proxy_on_an_emptied_pool_returns_false(proxied):
    """Nothing to drop once the pool is empty."""
    sender, pool, _ = proxied(1)
    pool.drop("gone")
    assert sender.swap_proxy("blocked") is False


def test_a_real_tunnel_end_to_end_skips_a_dead_proxy():
    """Real sockets: the dead first proxy is dropped, the second one carries the request."""
    with FakeSocks5Server(tunnel=http_origin(b"via second", "Content-Type: text/html\r\n")) as live:
        pool = ProxyPool([Proxy("127.0.0.1", closed_port()), live.proxy])
        body, final = Transport(pool=pool).open("web", "http://origin.test/p", HEADERS, timeout=5)
    assert (body, final) == (b"via second", "http://origin.test/p")
    assert pool.current() == live.proxy
    assert live.targets == [("origin.test", 80)]


def test_a_site_the_proxies_cannot_reach_uses_the_attempts_not_the_proxies(clock):
    """Real sockets: a proxy that answers CONNECT with 'connection refused' (or host/network
    unreachable, TTL expired) works; the site does not. The request backs off and ends in
    Unavailable after its attempts, and every proxy stays, so a caller can fall back (the CDX
    index down -> notebookcheck)."""
    with FakeSocks5Server(connect_reply=5) as first, FakeSocks5Server(connect_reply=4) as second:
        pool = ProxyPool([first.proxy, second.proxy])
        with pytest.raises(Unavailable, match="cdx unreachable .*connection refused"):
            Transport(pool=pool).open("cdx", "http://cdx.test/q", HEADERS, timeout=5)
    assert len(pool) == 2 and pool.current() == first.proxy
    assert len(first.targets) == ATTEMPTS["cdx"]
    assert 15 in clock.sleeps  # the backoff of a failed attempt


def test_a_zstd_body_is_decompressed(urlopen):
    """The Wayback Machine replays a capture in the encoding the site used when it was archived."""
    zstd = pytest.importorskip("compression.zstd")
    urlopen(FakeResponse(zstd.compress(b"page"), headers={"Content-Encoding": "zstd"}))
    assert Transport().open("wayback", URL, HEADERS)[0] == b"page"


def test_a_zstd_body_this_python_cannot_read_ends_the_request_at_once(urlopen, monkeypatch, clock):
    """No zstd in the standard library (Python < 3.14): Unavailable, with no retry or backoff."""
    monkeypatch.setitem(sys.modules, "compression.zstd", None)
    try:  # Python 3.14+: `from compression import zstd` would still find the imported module
        import compression  # pylint: disable=import-outside-toplevel

        monkeypatch.delattr(compression, "zstd", raising=False)
    except ImportError:  # older Python: there is none to hide
        pass
    fake = urlopen(FakeResponse(b"\x28\xb5\x2f\xfd junk", headers={"Content-Encoding": "zstd"}))
    with pytest.raises(Unavailable, match="zstd-compressed and this Python"):
        Transport().open("wayback", URL, HEADERS)
    assert len(fake.requests) == 1 and clock.sleeps == []


def test_a_corrupt_zstd_body_is_unavailable_not_retried(urlopen, clock):
    """A zstd body that does not decode is the archive's, not a network error: no retries."""
    pytest.importorskip("compression.zstd")
    fake = urlopen(FakeResponse(b"\x28\xb5\x2f\xfd not zstd", headers={"Content-Encoding": "zstd"}))
    with pytest.raises(Unavailable, match="corrupt zstd body"):
        Transport().open("wayback", URL, HEADERS)
    assert len(fake.requests) == 1 and clock.sleeps == []


def test_an_encoding_nobody_asked_for_is_left_as_it_is(urlopen):
    """Only gzip and zstd are decoded; anything else comes back as it was sent."""
    urlopen(FakeResponse(b"raw", headers={"Content-Encoding": "br"}))
    assert Transport().open("wayback", URL, HEADERS)[0] == b"raw"

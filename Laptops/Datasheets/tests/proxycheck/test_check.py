"""Reading a proxy list and running the steps of the check on each proxy."""

import socket
import ssl
import threading
from contextlib import nullcontext

import pytest

from src.proxycheck import check
from src.scraper.socks5 import Proxy

from ..scraper.fake_socks import FakeSocks5Server
from ..scraper.support import closed_port, notebook_page


class FakeContext:
    """A TLS context that records the handshake and succeeds, or fails with `error`."""

    def __init__(self, error=None):
        """`error`: the exception the handshake raises, if any."""
        self.error = error
        self.server_hostnames = []

    def wrap_socket(self, sock, server_hostname=None):
        """Pretend to handshake with `server_hostname`."""
        self.server_hostnames.append((server_hostname, sock.gettimeout()))
        if self.error:
            raise self.error
        return nullcontext()


@pytest.fixture(name="tls")
def tls_fixture(monkeypatch):
    """Replace the TLS context of the check by a scripted one."""

    def install(error=None):
        """Install a FakeContext (failing with `error`, if given) and return it."""
        context = FakeContext(error)
        monkeypatch.setattr(check, "tls_context", lambda: context)
        return context

    return install


def test_proxy_of_blank_and_comment_lines_is_none():
    """Blank lines and comments are not proxies and are not errors."""
    for line in ("", "   ", "# a comment", "  # indented"):
        assert check.proxy_of(line) is None


def test_proxy_of_reads_a_proxy_like_the_scraper_does():
    """Same grammar as --socks5: credentials, port, scheme prefix, IPv6."""
    assert check.proxy_of("  socks5://bob:pw@proxy.test:9050 ") == Proxy(
        "proxy.test", 9050, "bob:pw"
    )
    assert check.proxy_of("[::1]:1081") == Proxy("::1", 1081)
    assert check.proxy_of("proxy.test") == Proxy("proxy.test", 1080)
    assert check.proxy_of("SOCKS5://proxy.test:2") == Proxy("proxy.test", 2)  # any case


def test_proxy_of_a_malformed_line_is_false():
    """False, not None: it is a line to drop and count, not one to keep."""
    assert check.proxy_of("not a proxy at all") is False
    assert check.proxy_of("host:99999") is False


def test_the_tls_context_verifies_certificates_and_names():
    """The check never switches verification off."""
    context = check.tls_context()
    assert context.verify_mode == ssl.CERT_REQUIRED and context.check_hostname


def test_tcp_only_checks_just_the_connection():
    """--tcp-only: a listener passes, a closed port stops at tcp, nothing else is spoken."""
    with FakeSocks5Server(hang_up_at="greeting") as server:  # not even SOCKS5 behind it
        assert check.check(server.proxy, tcp_only=True) == "ok"
    assert check.check(Proxy("127.0.0.1", closed_port()), tcp_only=True) == "tcp"
    assert check.check(Proxy("a..b", 1), tcp_only=True) == "tcp"


def test_a_closed_port_stops_at_tcp():
    """Stage one."""
    assert check.check(Proxy("127.0.0.1", closed_port())) == "tcp"


@pytest.mark.parametrize("step", ["greeting", "connect"])
def test_a_proxy_that_fails_the_handshake_stops_at_socks5(step, tls):
    """Stage two: hangs up, or cannot reach the target; TLS is never tried."""
    context = tls()
    with FakeSocks5Server(hang_up_at=step) as server:
        assert check.check(server.proxy) == "socks5"
    with FakeSocks5Server(connect_reply=4) as server:
        assert check.check(server.proxy) == "socks5"
    assert not context.server_hostnames


def test_a_proxy_whose_certificate_does_not_verify_stops_at_tls_cert(tls):
    """Stage three: an HTTPS-intercepting proxy, which the scraper would drop as well."""
    tls(ssl.SSLCertVerificationError("self-signed certificate"))
    with FakeSocks5Server() as server:
        assert check.check(server.proxy) == "tls-cert"


@pytest.mark.parametrize("error", [ssl.SSLError("alert"), ConnectionResetError(), TimeoutError()])
def test_other_handshake_failures_stop_at_tls(tls, error):
    """Stage four: any other SSL error, reset or timeout."""
    tls(error)
    with FakeSocks5Server() as server:
        assert check.check(server.proxy) == "tls"


def test_a_proxy_that_passes_every_step_is_ok_and_the_target_is_used(tls):
    """The TLS handshake is for the target's name, with the TLS timeout; the tunnel goes there."""
    context = tls()
    with FakeSocks5Server() as server:
        result = check.check(server.proxy, target=("example.test", 8443), tls_timeout=3)
    assert result == "ok"
    assert server.targets == [("example.test", 8443)]
    assert context.server_hostnames == [("example.test", 3)]


def test_the_default_target_is_notebookcheck(tls):
    """Without a target the tunnel and the certificate are for www.notebookcheck.net:443."""
    context = tls()
    with FakeSocks5Server() as server:
        check.check(server.proxy)
    assert server.targets == [("www.notebookcheck.net", 443)]
    assert context.server_hostnames[0][0] == "www.notebookcheck.net"
    assert check.TARGET == ("www.notebookcheck.net", 443)


def test_a_target_that_is_not_tls_fails_the_real_handshake():
    """With the real context, a tunnel to something that does not speak TLS is a tls failure."""
    with FakeSocks5Server(
        tunnel=lambda sock, _: sock.sendall(b"HTTP/1.1 400 Bad\r\n\r\n")
    ) as server:
        assert check.check(server.proxy, tls_timeout=2) == "tls"


def test_a_target_that_never_answers_the_handshake_times_out_as_tls():
    """The TLS timeout is separate from the SOCKS5 one."""
    with FakeSocks5Server(tunnel=lambda sock, _: sock.recv(1)) as server:
        assert check.check(server.proxy, tls_timeout=0.2) == "tls"


def test_check_all_runs_in_batches_and_reports_each(monkeypatch, capsys):
    """Proxies are checked a batch at a time; options reach check(); results are per proxy."""
    seen = []

    def fake(proxy, **options):
        """Pass the proxies named good*, stop the others at tcp."""
        seen.append(options)
        return "ok" if proxy.host.startswith("good") else "tcp"

    monkeypatch.setattr(check, "check", fake)
    proxies = [Proxy(h) for h in ("good1", "bad1", "good2", "bad2", "good3")]
    results = check.check_all(proxies, batch=2, tcp_only=True, timeout=1)
    assert results == {p: ("ok" if p.host.startswith("good") else "tcp") for p in proxies}
    assert all(options == {"tcp_only": True, "timeout": 1} for options in seen)
    assert capsys.readouterr().err.splitlines() == [
        "batch 1/3: 1 of 2 passed",
        "batch 2/3: 1 of 2 passed",
        "batch 3/3: 1 of 1 passed",
    ]


def test_check_all_of_nothing_is_empty(capsys):
    """No proxies, no batches, no output."""
    assert not check.check_all([])
    assert capsys.readouterr().err == ""


def test_check_all_with_real_listeners_in_parallel(capsys):
    """End to end over sockets: a batch of two listeners and a closed port."""
    with FakeSocks5Server() as first, FakeSocks5Server() as second:
        dead = Proxy("127.0.0.1", closed_port())
        results = check.check_all([first.proxy, dead, second.proxy], tcp_only=True)
    assert [results[first.proxy], results[dead], results[second.proxy]] == ["ok", "tcp", "ok"]
    assert "batch 1/1: 2 of 3 passed" in capsys.readouterr().err


URL = "https://www.notebookcheck.net/Acemagic-AX15.815767.0.html"


def served(response: bytes):
    """The client end of a connection whose server reads one request and answers `response`."""
    client, server = socket.socketpair()

    def answer():
        """Read the request, send the answer, hang up."""
        with server:
            server.recv(65536)
            server.sendall(response)

    threading.Thread(target=answer, daemon=True).start()
    return client


def http(body: str, status: str = "200 OK") -> bytes:
    """An HTTP/1.1 answer that closes the connection after `body`."""
    return f"HTTP/1.1 {status}\r\nConnection: close\r\n\r\n{body}".encode()


def test_fetch_accepts_the_page_asked_for():
    """Fetch accepts the page asked for."""
    with served(http(notebook_page(815767))) as sock:
        assert check.fetch_problem(sock, URL, 5) is None


def test_fetch_asks_for_the_page_as_the_scraper_does():
    """Fetch asks for the page as the scraper does."""
    client, server = socket.socketpair()
    with client, server:
        server.sendall(http(notebook_page(815767)))
        check.fetch_problem(client, URL, 5)
        request = server.recv(65536).decode()
    assert request.startswith("GET /Acemagic-AX15.815767.0.html HTTP/1.1")
    assert "Host: www.notebookcheck.net" in request and "Mozilla/5.0" in request
    assert "Accept-Encoding: identity" in request  # the page as it is, not gzipped


@pytest.mark.parametrize(
    ("response", "problem"),
    [
        (http("<html>Forbidden</html>", "403 Forbidden"), "HTTP 403"),
        (http("<html><title>Just a moment...</title></html>"), "a block page"),
        (http(notebook_page(900001)), "not the page asked for (900001)"),
        (http("<html>a proxy's login wall</html>"), "not the page asked for (None)"),
        (b"", "RemoteDisconnected"),
        (b"not http at all\r\n\r\n", "BadStatusLine"),
    ],
)
def test_fetch_says_why_what_came_back_is_not_the_page(response, problem):
    """Fetch says why what came back is not the page."""
    with served(response) as sock:
        assert problem in check.fetch_problem(sock, URL, 5)


def test_fetch_gives_up_on_a_proxy_that_stalls():
    """Fetch gives up on a proxy that stalls."""
    client, server = socket.socketpair()  # the server end never answers
    with client, server:
        assert "timed out" in check.fetch_problem(client, URL, 0.2)


def test_a_proxy_whose_page_is_wrong_stops_at_page(tls, monkeypatch):
    """A proxy whose page is wrong stops at page."""
    tls()
    monkeypatch.setattr(check, "fetch_problem", lambda *_: "HTTP 403")
    with FakeSocks5Server() as server:
        assert check.check(server.proxy, fetch=URL) == "page"


def test_a_proxy_that_gets_the_page_is_ok_and_the_fetch_follows_the_handshake(tls, monkeypatch):
    """A proxy that gets the page is ok and the fetch follows the handshake."""
    tls()
    seen = []
    monkeypatch.setattr(check, "fetch_problem", lambda tls_, url, t: seen.append((url, t)))
    with FakeSocks5Server() as server:
        assert check.check(server.proxy, fetch=URL, fetch_timeout=7) == "ok"
    assert seen == [(URL, 7)]


def test_the_page_is_not_asked_for_when_an_earlier_step_failed(tls, monkeypatch):
    """The page is not asked for when an earlier step failed."""
    tls(ssl.SSLCertVerificationError("self-signed certificate"))
    monkeypatch.setattr(check, "fetch_problem", lambda *_: pytest.fail("asked for the page"))
    with FakeSocks5Server() as server:
        assert check.check(server.proxy, fetch=URL) == "tls-cert"


def test_fetch_gives_up_on_a_proxy_that_drips_the_page(monkeypatch):
    """Fetch gives up on a proxy that drips the page."""
    clock = iter([0.0, 100.0, 200.0, 300.0])  # the deadline is past after the first chunk
    monkeypatch.setattr(check.time, "monotonic", lambda: next(clock))
    with served(http("x" * 200_000)) as sock:
        assert check.fetch_problem(sock, URL, 5) == "too slow or too big"

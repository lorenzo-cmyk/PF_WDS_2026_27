"""The SOCKS5 client against a scripted local proxy: handshake, authentication, CONNECT, the
failures that make a proxy dead, and the urllib handlers that carry HTTP over the tunnel."""

import socket
import ssl
from urllib.error import URLError
from urllib.request import Request

import pytest

from src.scraper import socks5
from src.scraper.errors import ProxyDead, TargetUnreachable
from src.scraper.socks5 import Proxy, ProxyPool

from .fake_socks import BOUND_DOMAIN, BOUND_IPV4, BOUND_IPV6, FakeSocks5Server, http_origin
from .support import closed_port


def greet(data: bytes):
    """A tunnel that says hello to the client, so tests can see bytes cross it."""

    def serve(sock, _target):
        """Send `data` through the tunnel."""
        sock.sendall(data)

    return serve


def test_connect_by_host_name_lets_the_proxy_resolve_it():
    """The host name is sent as is (address type 3); bytes then cross the tunnel."""
    with FakeSocks5Server(tunnel=greet(b"hello")) as server:
        with socks5.socks5_connect(server.proxy, "origin.test", 443, 5) as sock:
            assert sock.recv(5) == b"hello"
    assert server.targets == [("origin.test", 443)]
    assert server.address_types == [3]
    assert server.greetings == [b"\x00"]  # without credentials only "no authentication"


def test_after_the_handshake_the_socket_uses_the_request_timeout():
    """The short proxy timeout only covers reaching the proxy and the handshake."""
    with FakeSocks5Server() as server:
        with socks5.socks5_connect(server.proxy, "origin.test", 80, 7) as sock:
            assert sock.gettimeout() == 7


@pytest.mark.parametrize(
    ("host", "atyp"), [("192.0.2.9", 1), ("2001:db8::9", 4), ("example.test", 3)]
)
def test_ip_targets_are_sent_as_addresses(host, atyp):
    """An IPv4 or IPv6 literal goes as such, anything else as a name."""
    with FakeSocks5Server() as server:
        socks5.socks5_connect(server.proxy, host, 8080, 5).close()
    assert server.address_types == [atyp]
    assert server.targets == [(host, 8080)]


@pytest.mark.parametrize("bound", [BOUND_IPV4, BOUND_IPV6, BOUND_DOMAIN])
def test_every_kind_of_bound_address_in_the_reply_is_skipped(bound):
    """The proxy may answer with an IPv4, IPv6 or domain bound address: all are read whole."""
    with FakeSocks5Server(bound=bound, tunnel=greet(b"x")) as server:
        with socks5.socks5_connect(server.proxy, "origin.test", 80, 5) as sock:
            assert sock.recv(1) == b"x"  # the next byte is the tunnel's, not left over


def test_username_and_password_are_offered_and_sent():
    """With credentials the proxy may choose user/password, and gets them."""
    with FakeSocks5Server(username="bob", password="s3cret") as server:
        socks5.socks5_connect(server.proxy, "origin.test", 80, 5).close()
    assert server.greetings == [b"\x00\x02"]
    assert server.credentials == [("bob", "s3cret")]


def test_an_empty_password_is_allowed():
    """`user:@host` means an empty password, still authenticated."""
    with FakeSocks5Server(username="bob", password="") as server:
        socks5.socks5_connect(server.proxy, "origin.test", 80, 5).close()
    assert server.credentials == [("bob", "")]


def test_wrong_password_is_a_dead_proxy():
    """A refused user/password makes the proxy useless."""
    with FakeSocks5Server(username="bob", password="right") as server:
        proxy = Proxy("127.0.0.1", server.port, "bob:wrong")
        with pytest.raises(ProxyDead, match="wrong user/password"):
            socks5.socks5_connect(proxy, "origin.test", 80, 5)


@pytest.mark.parametrize(
    ("greeting", "auth"),
    [
        (b"\x05\xff", ""),  # no acceptable method
        (b"\x04\x00", ""),  # not SOCKS5
        (b"\x05\x02", ""),  # asks for a password we never offered
        (b"\x05\x01", "u:p"),  # GSSAPI: not offered either
    ],
)
def test_bad_method_choice_is_a_dead_proxy(greeting, auth):
    """A proxy that is not SOCKS5, or picks a method we did not offer, is dead."""
    with FakeSocks5Server(greeting=greeting) as server:
        proxy = Proxy("127.0.0.1", server.port, auth)
        with pytest.raises(ProxyDead, match="chose SOCKS method"):
            socks5.socks5_connect(proxy, "origin.test", 80, 5)


@pytest.mark.parametrize("step", ["greeting", "connect"])
def test_a_proxy_that_hangs_up_mid_handshake_is_dead(step):
    """The connection closed before the reply is a ProxyDead, not a crash."""
    with FakeSocks5Server(hang_up_at=step) as server:
        with pytest.raises(ProxyDead, match="closed the connection"):
            socks5.socks5_connect(server.proxy, "origin.test", 80, 5)


def test_a_proxy_that_hangs_up_after_the_credentials_is_dead():
    """The same during the user/password step."""
    with FakeSocks5Server(username="u", password="p", hang_up_at="auth") as server:
        with pytest.raises(ProxyDead, match="closed the connection"):
            socks5.socks5_connect(server.proxy, "origin.test", 80, 5)


def test_a_silent_proxy_times_out_as_dead(monkeypatch):
    """A proxy that never answers is cut off after PROXY_TIMEOUT."""
    monkeypatch.setattr(socks5, "PROXY_TIMEOUT", 0.2)
    with FakeSocks5Server(silent_at="greeting") as server:
        with pytest.raises(ProxyDead, match="timed out"):
            socks5.socks5_connect(server.proxy, "origin.test", 80, 5)


@pytest.mark.parametrize(
    ("code", "text"),
    [(1, "SOCKS server failure"), (2, "not allowed"), (7, "command not supported")],
)
def test_connect_refusals_name_the_reason(code, text):
    """A failed CONNECT carries the proxy's reason in words."""
    with FakeSocks5Server(connect_reply=code) as server:
        with pytest.raises(ProxyDead, match=f"CONNECT failed .*{text}"):
            socks5.socks5_connect(server.proxy, "origin.test", 80, 5)


@pytest.mark.parametrize(
    ("code", "text"),
    [
        (3, "network unreachable"),
        (4, "host unreachable"),
        (5, "connection refused"),
        (6, "TTL expired"),
    ],
)
def test_a_site_the_proxy_cannot_reach_is_not_the_proxys_fault(code, text):
    """The proxy works and says the site does not answer: TargetUnreachable, not ProxyDead."""
    with FakeSocks5Server(connect_reply=code) as server:
        with pytest.raises(TargetUnreachable, match=f"origin.test:80 .*CONNECT failed .*{text}"):
            socks5.socks5_connect(server.proxy, "origin.test", 80, 5)


def test_an_unknown_reply_code_is_still_reported():
    """A reply code outside RFC 1928 is shown as a number."""
    with FakeSocks5Server(connect_reply=99) as server:
        with pytest.raises(ProxyDead, match="reply 99"):
            socks5.socks5_connect(server.proxy, "origin.test", 80, 5)


def test_an_unknown_address_type_in_the_reply_is_dead():
    """A reply that cannot be parsed past its header makes the proxy useless."""
    with FakeSocks5Server(bound=b"\x09" + bytes(8)) as server:
        with pytest.raises(ProxyDead, match="unknown address type 9"):
            socks5.socks5_connect(server.proxy, "origin.test", 80, 5)


def test_an_unreachable_proxy_is_dead():
    """Nobody listening: the connection is refused at once."""
    with pytest.raises(ProxyDead, match="cannot reach proxy"):
        socks5.socks5_connect(Proxy("127.0.0.1", closed_port()), "origin.test", 80, 5)


def test_a_proxy_name_that_cannot_be_resolved_is_dead():
    """A host that does not resolve (or cannot even be encoded) is a dead proxy too."""
    for host in ("no-such-proxy.test", "a..b"):
        with pytest.raises(ProxyDead, match="cannot reach proxy"):
            socks5.socks5_connect(Proxy(host, 1080), "origin.test", 80, 5)


def test_recv_exact_reads_across_chunks_and_reports_eof():
    """Short reads are joined; a hang-up raises ProxyDead, or the caller's own exception."""
    left, right = socket.socketpair()
    with left, right:
        right.sendall(b"ab")
        right.sendall(b"cd")
        assert socks5.recv_exact(left, 4) == b"abcd"
        right.sendall(b"x")
        right.shutdown(socket.SHUT_WR)
        with pytest.raises(ProxyDead, match="mid-handshake"):
            socks5.recv_exact(left, 4)
    left, right = socket.socketpair()
    with left, right:
        right.close()
        with pytest.raises(KeyError):
            socks5.recv_exact(left, 1, lambda: KeyError("custom"))


def test_proxy_is_dead_looks_inside_urllib_errors():
    """The proxy is to blame for ProxyDead and TLS errors, bare or wrapped in URLError."""
    assert socks5.proxy_is_dead(ProxyDead("x"))
    assert socks5.proxy_is_dead(ssl.SSLCertVerificationError("bad certificate"))
    assert socks5.proxy_is_dead(URLError(ProxyDead("x")))
    assert socks5.proxy_is_dead(URLError(ssl.SSLError("handshake")))
    assert not socks5.proxy_is_dead(URLError(ConnectionResetError()))
    assert not socks5.proxy_is_dead(TimeoutError())
    assert not socks5.proxy_is_dead(URLError(TargetUnreachable("x")))


def test_target_unreachable_looks_inside_urllib_errors():
    """The site's failure, bare or wrapped in URLError; nothing else is."""
    assert socks5.target_unreachable(TargetUnreachable("x"))
    assert socks5.target_unreachable(URLError(TargetUnreachable("x")))
    assert not socks5.target_unreachable(URLError(ProxyDead("x")))
    assert not socks5.target_unreachable(TimeoutError())


# --- urllib on top of the tunnel ---


def test_http_goes_through_the_current_proxy_and_the_proxy_resolves_the_name():
    """A plain HTTP request is carried over the tunnel; the host name is the proxy's to resolve."""
    with FakeSocks5Server(tunnel=http_origin(b"page")) as server:
        opener = socks5.build_opener(ProxyPool([server.proxy]))
        with opener(Request("http://origin.test/page"), timeout=5) as response:
            assert response.read() == b"page"
    assert server.targets == [("origin.test", 80)]


def test_system_proxy_variables_are_ignored(monkeypatch):
    """http_proxy and friends would run alongside the tunnel, so they are not used."""
    monkeypatch.setenv("http_proxy", f"http://127.0.0.1:{closed_port()}")
    monkeypatch.setenv("HTTP_PROXY", f"http://127.0.0.1:{closed_port()}")
    with FakeSocks5Server(tunnel=http_origin(b"direct")) as server:
        opener = socks5.build_opener(ProxyPool([server.proxy]))
        with opener(Request("http://origin.test/"), timeout=5) as response:
            assert response.read() == b"direct"


def test_the_next_request_uses_the_next_proxy_once_one_is_dropped():
    """The opener asks the pool at every connection, so dropping a proxy switches it."""
    with FakeSocks5Server(tunnel=http_origin(b"A")) as first:
        with FakeSocks5Server(tunnel=http_origin(b"B")) as second:
            pool = ProxyPool([first.proxy, second.proxy])
            opener = socks5.build_opener(pool)
            bodies = []
            for _ in range(2):
                with opener(Request("http://origin.test/"), timeout=5) as response:
                    bodies.append(response.read())
                pool.drop("test")
    assert bodies == [b"A", b"B"]
    assert len(first.targets) == len(second.targets) == 1


def test_a_dead_proxy_surfaces_as_a_url_error_with_the_cause():
    """What the transport sees: URLError whose reason is the ProxyDead."""
    opener = socks5.build_opener(ProxyPool([Proxy("127.0.0.1", closed_port())]))
    with pytest.raises(URLError) as caught:
        opener(Request("http://origin.test/"), timeout=5)
    assert isinstance(caught.value.reason, ProxyDead)
    assert socks5.proxy_is_dead(caught.value)


def test_with_no_proxy_left_nothing_is_connected():
    """An emptied pool refuses to open any connection."""
    pool = ProxyPool([Proxy("127.0.0.1", closed_port())])
    pool.drop("gone")
    with pytest.raises(URLError) as caught:
        socks5.build_opener(pool)(Request("http://origin.test/"), timeout=5)
    assert "no proxy left" in str(caught.value.reason)


class FakeTlsContext:
    """A TLS context that records the host name and hands the socket back unwrapped."""

    def __init__(self):
        """Nothing wrapped yet."""
        self.server_hostnames = []

    def wrap_socket(self, sock, server_hostname=None):
        """Remember the name the certificate would be checked against."""
        self.server_hostnames.append(server_hostname)
        return sock


def test_https_wraps_the_tunnel_in_tls_for_the_original_host_name():
    """The certificate is checked against the site's name, not the proxy's address."""
    context = FakeTlsContext()
    with FakeSocks5Server() as server:
        conn = socks5.Socks5SConnection(
            "origin.test", 443, pool=ProxyPool([server.proxy]), timeout=5, context=context
        )
        conn.connect()
        conn.close()
    assert context.server_hostnames == ["origin.test"]
    assert server.targets == [("origin.test", 443)]


def test_https_handler_opens_its_connections_through_the_pool(monkeypatch):
    """https:// URLs use Socks5SConnection (a plain-text stand-in here: no certificates)."""

    class PlainTunnel(socks5.Socks5Connection):
        """The HTTPS connection without TLS, to need no certificate."""

        default_port = 443

    monkeypatch.setattr(socks5, "Socks5SConnection", PlainTunnel)
    with FakeSocks5Server(tunnel=http_origin(b"secure")) as server:
        opener = socks5.build_opener(ProxyPool([server.proxy]))
        with opener(Request("https://origin.test/x"), timeout=5) as response:
            assert response.read() == b"secure"
    assert server.targets == [("origin.test", 443)]


def test_https_without_a_proxy_left_is_a_dead_proxy():
    """An emptied pool refuses HTTPS connections as well."""
    pool = ProxyPool([Proxy("127.0.0.1", closed_port())])
    pool.drop("gone")
    conn = socks5.Socks5SConnection("origin.test", 443, pool=pool, timeout=5)
    with pytest.raises(ProxyDead, match="no proxy left"):
        conn.connect()

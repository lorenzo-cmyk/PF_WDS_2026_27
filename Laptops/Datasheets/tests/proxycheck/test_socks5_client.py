"""The check's own SOCKS5 client: it must say which step failed, never just that one did."""

import pytest

from src.proxycheck.socks5 import Failure, open_tunnel
from src.scraper.socks5 import Proxy

from ..scraper.fake_socks import BOUND_DOMAIN, BOUND_IPV4, BOUND_IPV6, FakeSocks5Server
from ..scraper.support import closed_port


def stage_of(proxy, timeout=5, host="www.notebookcheck.net", port=443):
    """The step at which opening a tunnel through `proxy` fails."""
    with pytest.raises(Failure) as failure:
        open_tunnel(proxy, host, port, timeout)
    return failure.value.stage


def test_a_working_proxy_gives_a_tunnel_to_the_host_by_name():
    """The proxy resolves the target name: it is sent as a domain, with the port."""
    with FakeSocks5Server(tunnel=lambda sock, _: sock.sendall(b"hi")) as server:
        with open_tunnel(server.proxy, "www.notebookcheck.net", 443, 5) as sock:
            assert sock.recv(2) == b"hi"
    assert server.targets == [("www.notebookcheck.net", 443)]
    assert server.address_types == [3]
    assert server.greetings == [b"\x00"]


def test_user_and_password_are_sent_when_the_proxy_asks():
    """With credentials the greeting offers both methods; the proxy's choice is honoured."""
    with FakeSocks5Server(username="bob", password="pw") as server:
        open_tunnel(server.proxy, "www.notebookcheck.net", 443, 5).close()
    assert server.greetings == [b"\x00\x02"] and server.credentials == [("bob", "pw")]


def test_a_proxy_that_needs_no_password_is_fine_even_with_credentials():
    """If the proxy picks 'no authentication' the credentials are simply not used."""
    with FakeSocks5Server() as server:
        proxy = Proxy("127.0.0.1", server.port, "bob:pw")
        open_tunnel(proxy, "www.notebookcheck.net", 443, 5).close()
    assert not server.credentials


@pytest.mark.parametrize("bound", [BOUND_IPV4, BOUND_IPV6, BOUND_DOMAIN])
def test_every_kind_of_bound_address_is_skipped(bound):
    """The reply's bound address (IPv4, IPv6 or domain) is read whole, leaving the tunnel clean."""
    with FakeSocks5Server(bound=bound, tunnel=lambda sock, _: sock.sendall(b"!")) as server:
        with open_tunnel(server.proxy, "www.notebookcheck.net", 443, 5) as sock:
            assert sock.recv(1) == b"!"


def test_nobody_listening_is_a_tcp_failure():
    """The first step: the TCP connection."""
    assert stage_of(Proxy("127.0.0.1", closed_port())) == "tcp"


def test_a_host_that_cannot_be_resolved_or_encoded_is_a_tcp_failure():
    """Names that do not resolve, and names that cannot even be encoded, stop at tcp too."""
    assert stage_of(Proxy("no-such-proxy.test", 1080)) == "tcp"
    assert stage_of(Proxy("a..b", 1080)) == "tcp"


@pytest.mark.parametrize(
    ("greeting", "auth"),
    [(b"\x05\xff", ""), (b"\x04\x00", ""), (b"\x05\x02", ""), (b"\x05\x01", "u:p")],
)
def test_a_bad_method_choice_is_a_socks5_failure(greeting, auth):
    """Not SOCKS5, refusing all methods, or choosing one we did not offer."""
    with FakeSocks5Server(greeting=greeting) as server:
        assert stage_of(Proxy("127.0.0.1", server.port, auth)) == "socks5"


def test_a_wrong_password_is_a_socks5_failure_with_a_reason():
    """The reason says the credentials were refused."""
    with FakeSocks5Server(username="bob", password="right") as server:
        proxy = Proxy("127.0.0.1", server.port, "bob:wrong")
        with pytest.raises(Failure, match="wrong user or password") as failure:
            open_tunnel(proxy, "www.notebookcheck.net", 443, 5)
    assert failure.value.stage == "socks5" and failure.value.reason == "wrong user or password"


@pytest.mark.parametrize("step", ["greeting", "connect"])
def test_hanging_up_mid_handshake_is_a_socks5_failure(step):
    """A proxy that closes the connection instead of answering."""
    with FakeSocks5Server(hang_up_at=step) as server:
        with pytest.raises(Failure, match="closed the connection"):
            open_tunnel(server.proxy, "www.notebookcheck.net", 443, 5)


def test_hanging_up_after_the_credentials_is_a_socks5_failure():
    """The same during the user/password step."""
    with FakeSocks5Server(username="u", password="p", hang_up_at="auth") as server:
        assert stage_of(server.proxy) == "socks5"


@pytest.mark.parametrize("step", ["greeting", "connect"])
def test_a_silent_proxy_times_out_in_the_socks5_step(step):
    """Each step waits at most the timeout, then it is a socks5 failure."""
    with FakeSocks5Server(silent_at=step) as server:
        assert stage_of(server.proxy, timeout=0.2) == "socks5"


def test_a_refused_connect_names_the_target_and_reply():
    """The proxy cannot reach notebookcheck: the reply code is in the reason."""
    with FakeSocks5Server(connect_reply=5) as server:
        with pytest.raises(Failure, match=r"cannot reach www.notebookcheck.net:443 \(reply 5\)"):
            open_tunnel(server.proxy, "www.notebookcheck.net", 443, 5)


def test_failure_carries_its_stage_and_reason():
    """The exception is printable and exposes both parts."""
    failure = Failure("tls", "reset")
    assert (failure.stage, failure.reason, str(failure)) == ("tls", "reset", "tls: reset")

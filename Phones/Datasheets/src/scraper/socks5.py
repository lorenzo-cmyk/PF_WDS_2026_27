"""
SOCKS5 proxies (--socks5): a minimal client (RFC 1928, with RFC 1929 user/password
authentication) built on the standard library, and the urllib handlers that send HTTP and
HTTPS through it.

    Proxy            one proxy: host, port, optional credentials (parsed from the command line)
    ProxyPool        the list of proxies: one is in use until it dies, then the next
    socks5_connect   open a tunnel to a host through a proxy (the proxy resolves the name)
    build_opener     a urllib opener whose every connection goes through the pool's
                     current proxy

The pool decides *which* proxy is used; transport.py decides *when* to drop one.
"""

from __future__ import annotations

import ipaddress
import logging
import re
import socket
import ssl
import struct
from collections.abc import Callable
from dataclasses import dataclass
from functools import partial
from http.client import HTTPConnection, HTTPSConnection
from pathlib import Path
from urllib.request import HTTPHandler, HTTPSHandler, ProxyHandler
from urllib.request import build_opener as urllib_build_opener

from .config import PROXY_TIMEOUT, SOCKS_FAILS
from .errors import ProxyDead, TargetUnreachable

logger = logging.getLogger(__name__)

DEFAULT_PORT = 1080
# a host name: labels of letters, digits, '-' and '_', 1 to 63 characters each, separated by
# dots (an IP address is checked separately); a name with an empty or longer label cannot be
# resolved and makes the socket layer raise UnicodeError
_HOSTNAME_RE = re.compile(r"[A-Za-z0-9_][A-Za-z0-9_-]{0,62}(?:\.[A-Za-z0-9_-]{1,63})*\.?")
# a lone --socks5 word that ends like this is a file name, not a host
_LIST_FILE_SUFFIXES = (".txt", ".list", ".lst", ".conf", ".csv")
# SOCKS5 sends names and credentials with a one-byte length
MAX_FIELD_BYTES = 255

REPLY_TEXT = {
    1: "SOCKS server failure",
    2: "not allowed",
    3: "network unreachable",
    4: "host unreachable",
    5: "connection refused",
    6: "TTL expired",
    7: "command not supported",
    8: "address type not supported",
}
# CONNECT replies that are about the target, not the proxy: network or host unreachable,
# connection refused, TTL expired
TARGET_REPLIES = frozenset({3, 4, 5, 6})


# --------------------------------------------------------------------------
# The proxy list
# --------------------------------------------------------------------------


@dataclass(frozen=True)
class Proxy:
    """One SOCKS5 proxy: `[user:pass@]host[:port]` on the command line."""

    host: str
    port: int = DEFAULT_PORT
    auth: str = ""  # 'user:pass' (the password may be empty), or '' for no authentication

    @property
    def name(self) -> str:
        """The proxy as 'host:port' for messages (IPv6 hosts in brackets)."""
        host = f"[{self.host}]" if ":" in self.host else self.host
        return f"{host}:{self.port}"

    @property
    def credentials(self) -> tuple[str, str]:
        """(user name, password); both empty without authentication."""
        user, _, password = self.auth.partition(":")
        return user, password

    @classmethod
    def parse(cls, line: str) -> Proxy:
        """Parse `[user:pass@]host[:port]`; the host may be a name, an IPv4 address, a
        bracketed `[IPv6]` or a bare IPv6 address (then without a port). The port defaults
        to 1080. Raises ValueError if the line is not a proxy."""
        auth, _, addr = line.rpartition("@")
        if addr.startswith("["):  # [IPv6] or [IPv6]:port
            host, closed, port = addr[1:].partition("]")
            if not closed or not _is_ipv6(host):
                raise ValueError(f"not a [user:pass@]host[:port] proxy: {line!r}")
            port = port.removeprefix(":") or str(DEFAULT_PORT)
        elif addr.count(":") > 1:  # a bare IPv6 address: no port
            host, port = addr, str(DEFAULT_PORT)
        else:
            host, colon, port = addr.rpartition(":")
            if not colon:  # no port given
                host, port = port, str(DEFAULT_PORT)
        if not _is_host(host) or not port.isdigit() or not 0 < int(port) < 65536:
            raise ValueError(f"not a [user:pass@]host[:port] proxy: {line!r}")
        user, password = auth.partition(":")[::2]
        if max(len(host.encode()), len(user.encode()), len(password.encode())) > MAX_FIELD_BYTES:
            raise ValueError(f"host, user name or password over 255 bytes: {host[:40]}")
        return cls(host, int(port), auth)


def _is_ipv6(host: str) -> bool:
    """Tell whether `host` is an IPv6 address (what the brackets are for)."""
    try:
        ipaddress.IPv6Address(host)
    except ValueError:
        return False
    return True


def _is_host(host: str) -> bool:
    """Tell whether `host` is a plausible host name or an IP address."""
    try:
        ipaddress.ip_address(host)
    except ValueError:
        return len(host) <= 253 and bool(_HOSTNAME_RE.fullmatch(host))
    return True


def load_proxies(spec: str) -> list[Proxy]:
    """Return the proxies of a --socks5 value.

    `spec` is a file (one proxy per line, `#` comments and blank lines allowed) or a
    comma/space-separated list. A `scheme://` prefix on a proxy is ignored.
    A single word that is not an existing file, but looks like a path or ends in .txt, .list
    and the like, is reported as a missing file (not taken for a host name).
    Raises ValueError if a proxy is malformed, the file is missing, or there is no proxy; OSError
    if the file cannot be read."""
    try:  # a long list is not a file name: older Pythons raise instead of answering False
        is_file = Path(spec).is_file()
    except OSError:
        is_file = False
    if is_file:
        lines = Path(spec).read_text(encoding="utf-8").splitlines()
    else:
        lines = re.split(r"[,\s]+", spec.strip())
        looks_like_file = ("/" in spec and "://" not in spec) or spec.lower().endswith(
            _LIST_FILE_SUFFIXES
        )
        if len(lines) == 1 and looks_like_file:
            raise ValueError(f"file not found: {spec!r}")
    proxies = []
    for line in lines:
        line = line.strip()
        if line and not line.startswith("#"):
            proxies.append(Proxy.parse(re.sub(r"^[a-z0-9]+://", "", line, flags=re.I)))
    if not proxies:
        raise ValueError(f"no proxy found in {spec!r}")
    return proxies


class ProxyPool:
    """The --socks5 proxies, used one at a time, in order.

    The first proxy stays in use until it is dropped: by `drop()` when it dies or a site
    blocks its IP, or by `fail()` after SOCKS_FAILS failed requests in a row. A dropped
    proxy is never used again; the pool is empty (`current()` is None) when all are gone.
    """

    def __init__(self, proxies: list[Proxy]):
        """Start with all `proxies`, the first in use."""
        self._proxies = list(proxies)
        self._fails = 0  # consecutive failed requests of the current proxy

    def __len__(self) -> int:
        """Number of proxies left."""
        return len(self._proxies)

    def current(self) -> Proxy | None:
        """The proxy in use, or None once none is left."""
        return self._proxies[0] if self._proxies else None

    def ok(self) -> None:
        """Record that a request through the current proxy succeeded."""
        self._fails = 0

    def fail(self, err: str) -> None:
        """Record a network-level failure of a request; drop the proxy after too many."""
        self._fails += 1
        if self._fails >= SOCKS_FAILS:
            self.drop(f"{self._fails} requests failed in a row ({err})")

    def drop(self, why: str) -> None:
        """Stop using the current proxy: the next one takes over."""
        if not self._proxies:
            return
        proxy = self._proxies.pop(0)
        self._fails = 0
        left = f", {len(self._proxies)} left" if self._proxies else ", none left"
        logger.warning("    socks5: dropping %s (%s)%s", proxy.name, why, left)


# --------------------------------------------------------------------------
# The protocol
# --------------------------------------------------------------------------


def recv_exact(sock: socket.socket, n: int, on_eof: Callable[[], Exception] | None = None) -> bytes:
    """Read exactly n bytes. If the peer hangs up first, raise `on_eof()` (by default
    ProxyDead: the proxy closed the connection mid-handshake)."""
    data = b""
    while len(data) < n:
        chunk = sock.recv(n - len(data))
        if not chunk:
            raise on_eof() if on_eof else ProxyDead("proxy closed the connection mid-handshake")
        data += chunk
    return data


def _recv(sock: socket.socket, n: int) -> bytes:
    """Read exactly n bytes, or raise ProxyDead if the proxy hangs up mid-handshake."""
    return recv_exact(sock, n)


def _authenticate(sock: socket.socket, proxy: Proxy) -> None:
    """Greeting and, if the proxy asks for it, user/password sub-negotiation (RFC 1929)."""
    methods = b"\x00\x02" if proxy.auth else b"\x00"  # no auth, and user/password if we have it
    sock.sendall(b"\x05" + bytes([len(methods)]) + methods)
    version, method = _recv(sock, 2)
    if version != 5 or (method != 0 and (method != 2 or not proxy.auth)):
        raise ProxyDead(f"proxy {proxy.name} chose SOCKS method {method}")
    if method == 2:
        user, password = (x.encode() for x in proxy.credentials)
        sock.sendall(b"\x01" + bytes([len(user)]) + user + bytes([len(password)]) + password)
        if _recv(sock, 2)[1] != 0:
            raise ProxyDead(f"proxy {proxy.name}: wrong user/password")


def _address(host: str) -> tuple[bytes, bytes]:
    """(address type byte, address) of a CONNECT target: an IP address, or the host name
    for the proxy to resolve."""
    try:
        ip = ipaddress.ip_address(host)
    except ValueError:
        name = host.encode()
        return b"\x03", bytes([len(name)]) + name
    return (b"\x01" if ip.version == 4 else b"\x04"), ip.packed


def _connect_request(sock: socket.socket, proxy: Proxy, host: str, port: int) -> None:
    """Send CONNECT host:port and read the reply (the bound address is ignored)."""
    atyp, addr = _address(host)
    sock.sendall(b"\x05\x01\x00" + atyp + addr + struct.pack(">H", port))
    reply = _recv(sock, 4)
    if reply[1] != 0:
        text = REPLY_TEXT.get(reply[1], f"reply {reply[1]}")
        if reply[1] in TARGET_REPLIES:  # the proxy did its part: the site is down or refusing
            raise TargetUnreachable(
                f"{host}:{port} via proxy {proxy.name}: CONNECT failed ({text})"
            )
        raise ProxyDead(f"proxy {proxy.name}: CONNECT failed ({text})")
    if reply[3] == 3:  # a domain: first a length byte
        size = _recv(sock, 1)[0]
    elif reply[3] in (1, 4):
        size = 4 if reply[3] == 1 else 16
    else:
        raise ProxyDead(f"proxy {proxy.name}: unknown address type {reply[3]} in its reply")
    _recv(sock, size + 2)  # BND.ADDR + BND.PORT


def socks5_connect(proxy: Proxy, host: str, port: int, timeout: float) -> socket.socket:
    """Return a TCP socket to host:port through `proxy`, which resolves the host name.

    Reaching the proxy and the handshake are limited to PROXY_TIMEOUT seconds; after that
    the socket uses `timeout`. Raises ProxyDead if the proxy is unreachable or refuses us,
    TargetUnreachable if it works but cannot reach host:port.
    """
    try:
        sock = socket.create_connection((proxy.host, proxy.port), timeout=PROXY_TIMEOUT)
    except (OSError, UnicodeError) as e:  # UnicodeError: a host name that cannot be encoded
        raise ProxyDead(f"cannot reach proxy {proxy.name} ({e})") from e
    try:
        _authenticate(sock, proxy)
        _connect_request(sock, proxy, host, port)
    except (ProxyDead, TargetUnreachable):
        sock.close()
        raise
    except OSError as e:
        sock.close()
        raise ProxyDead(f"proxy {proxy.name}: {e}") from e
    sock.settimeout(timeout)  # the site requests use their own timeout from here on
    return sock


def target_unreachable(error: Exception) -> bool:
    """Tell whether `error` says the proxy works but the site does not answer it (bare, or
    wrapped by urllib in URLError(reason))."""
    return isinstance(error, TargetUnreachable) or isinstance(
        getattr(error, "reason", None), TargetUnreachable
    )


def proxy_is_dead(error: Exception) -> bool:
    """Tell whether `error` is the proxy's fault rather than the site's: the proxy is
    unreachable or refuses the handshake, or it breaks the TLS check (it is intercepting
    HTTPS: a certificate that does not verify is never accepted, so the proxy is dropped).

    urllib wraps connection errors in URLError(reason), so the reason is looked at too."""
    reason = getattr(error, "reason", None)
    return isinstance(error, (ProxyDead, ssl.SSLError)) or isinstance(
        reason, (ProxyDead, ssl.SSLError)
    )


# --------------------------------------------------------------------------
# urllib integration
# --------------------------------------------------------------------------


def _tunnel(conn: HTTPConnection, pool: ProxyPool) -> socket.socket:
    """Open the socket of an http.client connection through the pool's current proxy."""
    proxy = pool.current()
    if proxy is None:
        raise ProxyDead("no proxy left")
    return socks5_connect(proxy, conn.host, conn.port, conn.timeout or 60)


class Socks5Connection(HTTPConnection):
    """http.client connection opened over the SOCKS5 tunnel."""

    def __init__(self, *args, pool: ProxyPool, **kwargs):
        """Like HTTPConnection, plus the `pool` whose current proxy carries the traffic."""
        super().__init__(*args, **kwargs)
        self.pool = pool

    def connect(self) -> None:
        """Connect through the current proxy."""
        self.sock = _tunnel(self, self.pool)


class Socks5SConnection(HTTPSConnection):
    """http.client HTTPS connection: TLS over the SOCKS5 tunnel."""

    def __init__(self, *args, pool: ProxyPool, **kwargs):
        """Like HTTPSConnection, plus the `pool` whose current proxy carries the traffic."""
        super().__init__(*args, **kwargs)
        self.pool = pool

    def connect(self) -> None:
        """Connect through the current proxy, then wrap the socket in TLS."""
        sock = _tunnel(self, self.pool)
        server = getattr(self, "_dns_host", self.host)  # the name the certificate is for
        self.sock = self._context.wrap_socket(sock, server_hostname=server)


class Socks5HTTPHandler(HTTPHandler):
    """urllib handler: plain HTTP over the SOCKS5 tunnel (replaces the default one)."""

    def __init__(self, pool: ProxyPool):
        """Send requests through `pool`'s current proxy."""
        super().__init__()
        self.pool = pool

    def http_open(self, req):
        """Open `req` through the current proxy."""
        return self.do_open(partial(Socks5Connection, pool=self.pool), req)


class Socks5HTTPSHandler(HTTPSHandler):
    """urllib handler: HTTPS over the SOCKS5 tunnel (replaces the default one)."""

    def __init__(self, pool: ProxyPool):
        """Send requests through `pool`'s current proxy."""
        super().__init__()
        self.pool = pool

    def https_open(self, req):
        """Open `req` through the current proxy."""
        return self.do_open(partial(Socks5SConnection, pool=self.pool), req)


def build_opener(pool: ProxyPool):
    """Return the `open` function of a urllib opener whose traffic goes through `pool`.

    System proxy variables (http_proxy, ...) are ignored: they would run alongside the
    SOCKS5 tunnel."""
    return urllib_build_opener(
        ProxyHandler({}), Socks5HTTPHandler(pool), Socks5HTTPSHandler(pool)
    ).open

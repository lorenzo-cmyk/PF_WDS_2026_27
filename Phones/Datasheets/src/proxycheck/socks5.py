"""The minimal SOCKS5 client of the check: greeting, user/password, CONNECT by host name."""

from __future__ import annotations

import socket
import struct

from ..scraper.socks5 import Proxy


class Failure(Exception):
    """A step of the check failed: `stage` is 'tcp', 'socks5', 'tls-cert' or 'tls'."""

    def __init__(self, stage: str, reason: str):
        """Remember the step that failed and why."""
        super().__init__(f"{stage}: {reason}")
        self.stage = stage
        self.reason = reason


def _recv(sock: socket.socket, n: int) -> bytes:
    """Read exactly n bytes; the proxy hanging up is a failure of the SOCKS5 step."""
    data = b""
    while len(data) < n:
        chunk = sock.recv(n - len(data))
        if not chunk:
            raise Failure("socks5", "the proxy closed the connection")
        data += chunk
    return data


def _greet(sock: socket.socket, proxy: Proxy) -> None:
    """Offer the authentication methods and, if asked, send the user and password."""
    methods = b"\x00\x02" if proxy.auth else b"\x00"
    sock.sendall(b"\x05" + bytes([len(methods)]) + methods)
    version, method = _recv(sock, 2)
    if version != 5 or (method != 0 and (method != 2 or not proxy.auth)):
        raise Failure("socks5", f"not a SOCKS5 proxy (answered {version}, {method})")
    if method == 2:
        user, password = (x.encode() for x in proxy.credentials)
        sock.sendall(b"\x01" + bytes([len(user)]) + user + bytes([len(password)]) + password)
        if _recv(sock, 2)[1] != 0:
            raise Failure("socks5", "wrong user or password")


def _connect(sock: socket.socket, host: str, port: int) -> None:
    """Ask the proxy to open a tunnel to host:port (it resolves the name) and read the reply."""
    name = host.encode()
    sock.sendall(b"\x05\x01\x00\x03" + bytes([len(name)]) + name + struct.pack(">H", port))
    reply = _recv(sock, 4)
    if reply[1] != 0:
        raise Failure("socks5", f"the proxy cannot reach {host}:{port} (reply {reply[1]})")
    skip = {1: 4, 4: 16}.get(reply[3])
    if skip is None:  # a domain: first a length byte
        skip = _recv(sock, 1)[0]
    _recv(sock, skip + 2)  # the bound address and port, ignored


def open_tunnel(proxy: Proxy, host: str, port: int, timeout: float) -> socket.socket:
    """Return a socket tunnelled by `proxy` to host:port.

    The TCP connection, the greeting and the CONNECT each wait at most `timeout` seconds.
    Raises Failure('tcp', ...) or Failure('socks5', ...)."""
    try:
        sock = socket.create_connection((proxy.host, proxy.port), timeout=timeout)
    except OSError as e:
        raise Failure("tcp", str(e)) from e
    try:
        _greet(sock, proxy)
        _connect(sock, host, port)
    except Failure:
        sock.close()
        raise
    except OSError as e:  # a timeout or a reset in the middle of the handshake
        sock.close()
        raise Failure("socks5", str(e)) from e
    return sock

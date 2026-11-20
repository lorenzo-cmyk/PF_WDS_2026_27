"""A SOCKS5 server on 127.0.0.1 that tests script: it can ask for a password, refuse, hang up
or stay silent at any step, and it plays the part of the target host once a tunnel is open.
"""

from __future__ import annotations

import socket
import socketserver
import struct
import threading

from src.scraper.socks5 import Proxy

# the bound address in a successful CONNECT reply, by address type (RFC 1928)
BOUND_IPV4 = b"\x01" + bytes(4)
BOUND_IPV6 = b"\x04" + bytes(16)
BOUND_DOMAIN = b"\x03\x04host"


def read_exactly(sock: socket.socket, size: int) -> bytes:
    """Read `size` bytes; b'' if the client hung up before that."""
    data = b""
    while len(data) < size:
        chunk = sock.recv(size - len(data))
        if not chunk:
            return b""
        data += chunk
    return data


def http_origin(body: bytes, headers: str = ""):
    """A `tunnel` function that answers one HTTP request with `body` (200)."""

    def serve(sock: socket.socket, _target) -> None:
        """Read the request head, then answer it."""
        head = b""
        while b"\r\n\r\n" not in head:
            chunk = sock.recv(4096)
            if not chunk:
                return
            head += chunk
        sock.sendall(
            b"HTTP/1.1 200 OK\r\nConnection: close\r\n"
            + f"Content-Length: {len(body)}\r\n{headers}\r\n".encode()
            + body
        )

    return serve


class FakeSocks5Server:  # pylint: disable=too-many-instance-attributes  # a scripted double
    """A scripted SOCKS5 proxy, used as a context manager.

    greeting     the 2-byte method choice sent back (default: no auth, or user/password when
                 `username` is set); None hangs up instead
    username, password   what the client must send when authentication is asked for
    connect_reply        the REP byte of the CONNECT reply (0 = succeeded)
    bound        the bound address (type byte + address) closing a successful reply
    silent_at    'greeting', 'auth' or 'connect': read the request, then never answer
    hang_up_at   the same steps, but close the connection
    tunnel       called with (socket, (host, port)) once a tunnel is open, to play the target

    Every connection is recorded: `greetings` (offered methods), `credentials` and `targets`.
    """

    def __init__(self, *, username=None, password="", greeting=None, connect_reply=0, **options):
        """Script the server; see the class docstring for the options."""
        self.username = username
        self.password = password
        self.greeting = greeting or (b"\x05\x02" if username is not None else b"\x05\x00")
        self.connect_reply = connect_reply
        self.bound = options.pop("bound", BOUND_IPV4)
        self.silent_at = options.pop("silent_at", None)
        self.hang_up_at = options.pop("hang_up_at", None)
        self.tunnel = options.pop("tunnel", None)
        assert not options, options
        self.greetings: list[bytes] = []
        self.credentials: list[tuple[str, str]] = []
        self.targets: list[tuple[str, int]] = []
        self.address_types: list[int] = []
        self._stop = threading.Event()
        self._server = socketserver.ThreadingTCPServer(("127.0.0.1", 0), self._handler())
        self._server.daemon_threads = True
        self._thread = threading.Thread(
            target=self._server.serve_forever, kwargs={"poll_interval": 0.01}, daemon=True
        )

    @property
    def port(self) -> int:
        """The port the server listens on."""
        return self._server.server_address[1]

    @property
    def proxy(self) -> Proxy:
        """The Proxy that points at this server (with the credentials it asks for)."""
        auth = f"{self.username}:{self.password}" if self.username is not None else ""
        return Proxy("127.0.0.1", self.port, auth)

    def __enter__(self) -> FakeSocks5Server:
        """Start serving."""
        self._thread.start()
        return self

    def __exit__(self, *exc) -> None:
        """Stop serving and release waiting connections."""
        self._stop.set()
        self._server.shutdown()
        self._server.server_close()
        self._thread.join(5)

    def _handler(self):
        """The request handler class, bound to this server's script."""
        script = self

        class Handler(socketserver.BaseRequestHandler):
            """One client connection."""

            def handle(self) -> None:
                """Play the script on this connection."""
                script.serve(self.request)

        return Handler

    def _stall(self, step: str) -> bool:
        """Apply `silent_at` / `hang_up_at` for `step`; True if the script ends here."""
        if self.silent_at == step:
            self._stop.wait(10)
            return True
        return self.hang_up_at == step

    def serve(self, sock: socket.socket) -> None:
        """Greeting, optional user/password, CONNECT, then the tunnel."""
        head = read_exactly(sock, 2)
        methods = read_exactly(sock, head[1]) if head else b""
        self.greetings.append(methods)
        if self._stall("greeting") or self.greeting is None:
            return
        sock.sendall(self.greeting)
        if self.greeting[1] == 2 and not self._authenticate(sock):
            return
        request = read_exactly(sock, 4)
        if not request:
            return
        self.address_types.append(request[3])
        target = self._read_target(sock, request[3])
        if self._stall("connect"):
            return
        self.targets.append(target)
        sock.sendall(b"\x05" + bytes([self.connect_reply]) + b"\x00" + self.bound + bytes(2))
        if self.connect_reply == 0 and self.tunnel:
            self.tunnel(sock, target)

    def _authenticate(self, sock: socket.socket) -> bool:
        """RFC 1929: read the user and password, answer; False if the script ends here."""
        read_exactly(sock, 1)
        user = read_exactly(sock, read_exactly(sock, 1)[0]).decode()
        password = read_exactly(sock, read_exactly(sock, 1)[0]).decode()
        self.credentials.append((user, password))
        if self._stall("auth"):
            return False
        ok = (user, password) == (self.username, self.password)
        sock.sendall(b"\x01" + (b"\x00" if ok else b"\x01"))
        return ok

    @staticmethod
    def _read_target(sock: socket.socket, atyp: int) -> tuple[str, int]:
        """Read the (host, port) of a CONNECT request."""
        if atyp == 3:
            host = read_exactly(sock, read_exactly(sock, 1)[0]).decode()
        else:
            raw = read_exactly(sock, 4 if atyp == 1 else 16)
            host = socket.inet_ntop(socket.AF_INET if atyp == 1 else socket.AF_INET6, raw)
        return host, struct.unpack(">H", read_exactly(sock, 2))[0]

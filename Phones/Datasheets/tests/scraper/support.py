"""Test doubles and tiny synthetic pages shared by the scraper and proxycheck tests.

Nothing here touches the network: HTTP is faked at the transport or urlopen level, SOCKS5
is served by fake_socks.py on 127.0.0.1, and time is a FakeClock.
"""

from __future__ import annotations

import io
import logging
import socket
import sys
from urllib.error import HTTPError

import pytest

from src.scraper.errors import Offline

LOOPBACK = ("127.0.0.1", "::1", "localhost")
JPEG = b"\xff\xd8\xff\xe0 tiny jpeg"
PNG = b"\x89PNG\r\n\x1a\n tiny png"
PIC_URL = "https://fdn2.gsmarena.com/vv/bigpic/acme-one.jpg"


@pytest.fixture(name="block_network", autouse=True)
def block_network_fixture(monkeypatch):
    """Fail any test that tries to reach a host other than this machine."""
    real_connect = socket.socket.connect
    real_getaddrinfo = socket.getaddrinfo

    def connect(sock, address):
        """Refuse every address but loopback."""
        if isinstance(address, tuple) and address[0] not in LOOPBACK:
            raise AssertionError(f"test tried to reach {address[0]}")
        return real_connect(sock, address)

    def getaddrinfo(host, *args, **kwargs):
        """Resolve only loopback names: anything else fails like a missing DNS record."""
        if host not in LOOPBACK:
            raise socket.gaierror(f"name resolution is blocked in tests: {host!r}")
        return real_getaddrinfo(host, *args, **kwargs)

    monkeypatch.setattr(socket.socket, "connect", connect)
    monkeypatch.setattr(socket, "getaddrinfo", getaddrinfo)


class StderrHandler(logging.StreamHandler):
    """A handler that writes bare messages to whatever sys.stderr is at the time (capsys)."""

    def __init__(self) -> None:
        """Format like the command line does: the message only."""
        super().__init__()
        self.setFormatter(logging.Formatter("%(message)s"))

    @property
    def stream(self):
        """The current sys.stderr, so that capsys sees the progress messages."""
        return sys.stderr

    @stream.setter
    def stream(self, _value) -> None:
        """Ignore the stream the base class sets; see the property."""


@pytest.fixture(name="stderr_logging", autouse=True)
def stderr_logging_fixture():
    """Show the scraper's log records on stderr, as the command line does, so that the
    tests can read the progress messages with capsys."""
    logger = logging.getLogger("src")
    handler, level = StderrHandler(), logger.level
    logger.addHandler(handler)
    logger.setLevel(logging.INFO)
    yield
    logger.removeHandler(handler)
    logger.setLevel(level)


def http_error(code: int, url: str = "https://example.test/") -> HTTPError:
    """An HTTPError with an empty body, as urllib raises it."""
    return HTTPError(url, code, f"status {code}", {}, io.BytesIO(b""))


class FakeClock:
    """A clock that only moves when asked to sleep: tests never wait."""

    def __init__(self) -> None:
        """Start at an arbitrary time, long after any DELAYS value."""
        self.now = 1_000_000.0
        self.sleeps: list[float] = []

    def time(self) -> float:
        """The current fake time."""
        return self.now

    def sleep(self, seconds: float) -> None:
        """Record the pause and move the clock forward by it."""
        self.sleeps.append(seconds)
        self.now += seconds


class FakeResponse:
    """What urlopen returns: a context manager with read(), headers and geturl()."""

    def __init__(self, body: bytes, url: str = "https://example.test/", headers=None):
        """A response with `body` that ended up at `url`."""
        self.body = body
        self.url = url
        self.headers = headers or {}

    def __enter__(self):
        """Enter the `with` block."""
        return self

    def __exit__(self, *exc):
        """Leave the `with` block without swallowing errors."""
        return False

    def read(self) -> bytes:
        """The whole body."""
        return self.body

    def geturl(self) -> str:
        """The final URL."""
        return self.url


class FakeUrlopen:
    """A scripted urlopen: each call plays the next outcome (a body, a FakeResponse or an
    exception to raise); the last one repeats. Every request is recorded."""

    def __init__(self, *outcomes):
        """`outcomes`: bytes, FakeResponse or an exception instance."""
        self.outcomes = list(outcomes)
        self.requests: list = []
        self.timeouts: list = []

    def __call__(self, request, timeout=None):
        """Play the next outcome for `request`."""
        self.requests.append(request)
        self.timeouts.append(timeout)
        outcome = self.outcomes.pop(0) if len(self.outcomes) > 1 else self.outcomes[0]
        if isinstance(outcome, BaseException):
            raise outcome
        if isinstance(outcome, bytes):
            return FakeResponse(outcome, request.full_url)
        return outcome


class FakeTransport:
    """Stands in for Transport under Net: answers from routes and records the requests.

    A route is a URL prefix (the longest matching one answers) with answers that are played
    in turn, the last repeating: bytes, (bytes, final URL), or an exception to raise."""

    def __init__(self, offline: bool = False):
        """No routes yet; `offline` makes every request raise Offline."""
        self.offline = offline
        self.calls: list[tuple[str, str, dict, float]] = []
        self.swaps: list[tuple[str, bool]] = []
        self.swap_answers: list[bool] = []
        self.routes: list[tuple[str, list]] = []

    def route(self, prefix: str, *answers) -> None:
        """Answer the requests whose URL starts with `prefix` (a later route for the same
        prefix replaces the earlier one)."""
        self.routes = [r for r in self.routes if r[0] != prefix]
        self.routes.append((prefix, list(answers)))

    def urls(self, kind: str | None = None) -> list[str]:
        """The URLs requested so far, in order (of one kind of server, if given)."""
        return [url for k, url, _, _ in self.calls if kind in (None, k)]

    def open(self, kind: str, url: str, headers: dict, timeout: float = 60):
        """Record the request and play the answer of its route."""
        self.calls.append((kind, url, headers, timeout))
        if self.offline:
            raise Offline(url)
        matching = [r for r in self.routes if url.startswith(r[0])]
        if not matching:
            raise AssertionError(f"unexpected request: {kind} {url}")
        answers = max(matching, key=lambda r: len(r[0]))[1]
        answer = answers.pop(0) if len(answers) > 1 else answers[0]
        if isinstance(answer, BaseException):
            raise answer
        return (answer, url) if isinstance(answer, bytes) else answer

    def swap_proxy(self, why: str, pause: bool = True) -> bool:
        """Record a proxy swap; answer as scripted (no proxy to swap by default)."""
        self.swaps.append((why, pause))
        return self.swap_answers.pop(0) if self.swap_answers else False


def spec_page(
    status: str = "Available. Released 2025, February 07",
    picture: str | None = PIC_URL,
    name: str = "Acme One",
    canonical: str | None = None,
) -> str:
    """A tiny gsmarena spec page: title, Status cell and (optionally) the main picture and the
    canonical link of the phone whose page it is (`canonical`: its slug)."""
    photo = f'<div class="specs-photo-main"><a href="#"><img src="{picture}"></a></div>'
    link = f'<link rel="canonical" href="https://www.gsmarena.com/{canonical}.php">'
    return (
        f"<html><head>{link if canonical else ''}</head><body>"
        f'<h1 class="specs-phone-name-title">{name}</h1>'
        f'{photo if picture else ""}<div id="specs-list"><table>'
        f'<tr><td class="ttl">Status</td><td class="nfo" data-spec="status">{status}</td></tr>'
        "</table></div></body></html>"
    )


def listing_page(devices=(), last_page: int = 1, brand: str = "acme", bid: int = 1) -> str:
    """A tiny brand listing page. `devices`: (slug, name, blurb) triples; `last_page` is the
    highest page its page bar links to."""
    items = "".join(
        f'<li><a href="{slug}.php"><img src="x.jpg" title="{blurb}"><strong><span>{name}'
        f"</span></strong></a></li>"
        for slug, name, blurb in devices
    )
    page_bar = "".join(
        f'<a href="{brand}-phones-f-{bid}-0-p{n}.php">{n}</a>' for n in range(2, last_page + 1)
    )
    return f'<div class="makers"><ul>{items}</ul></div><div class="nav-pages">{page_bar}</div>'


def brand_index(*brands: tuple[str, int, str, int | None]) -> str:
    """A tiny makers.php3: (slug, id, name, device count) per brand."""
    cells = "".join(
        f'<td><a href="{slug}-phones-{bid}.php">{name}'
        + (f"<br><span>{count} devices</span>" if count is not None else "")
        + "</a></td>"
        for slug, bid, name, count in brands
    )
    return f"<table><tr>{cells}</tr></table>"


def closed_port() -> int:
    """A local TCP port nobody listens on (connecting to it is refused at once)."""
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def device(slug: str, name: str, kind: str = "Android smartphone", when: str = "Mar 2025"):
    """A listing entry (slug, name, blurb) as `listing_page` takes it; `when` is the text after
    'Announced ' ('Mar 2025', 'Q4 2024', '2023'), or '' for a rumor."""
    announced = f"Announced {when}." if when else "Not announced yet."
    return slug, name, f"{name} {kind}. {announced} Features a screen."

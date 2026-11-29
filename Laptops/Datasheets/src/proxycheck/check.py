"""Read the proxies of a list and run the steps of the check on each, a batch at a time."""

from __future__ import annotations

import http.client
import logging
import re
import socket
import ssl
import time
from concurrent.futures import ThreadPoolExecutor
from urllib.parse import urlsplit

from ..scraper.checks import canonical_id, is_blocked, page_id
from ..scraper.config import LIVE_HEADERS
from ..scraper.socks5 import Proxy
from ..scraper.util import text
from .socks5 import Failure, open_tunnel

logger = logging.getLogger(__name__)

BATCH = 256  # proxies checked at the same time
TIMEOUT = 2.5  # seconds for the TCP connection, the SOCKS5 handshake and the CONNECT
TLS_TIMEOUT = 10  # seconds for the TLS handshake
FETCH_TIMEOUT = 20  # seconds for the page to arrive (--fetch)
TARGET = ("www.notebookcheck.net", 443)
STAGES = ("tcp", "socks5", "tls-cert", "tls", "page")  # where a proxy can stop, in order
MAX_PAGE = 4_000_000  # bytes read of a page: more is not a notebook's page


def proxy_of(line: str) -> Proxy | None | bool:
    """Return the Proxy of a list line; None for a blank line or a comment; False for a
    line that is not a proxy."""
    line = line.strip()
    if not line or line.startswith("#"):
        return None
    try:  # the scraper's own reading of a line, so that both agree on what a proxy is
        return Proxy.parse(re.sub(r"^[a-z0-9]+://", "", line, flags=re.I))
    except ValueError:
        return False


def tls_context() -> ssl.SSLContext:
    """The TLS context of the check: the system's CAs, certificate and host name verified."""
    return ssl.create_default_context()


def read_page(connection: http.client.HTTPSConnection, path: str, headers: dict, timeout: float):
    """Request `path`; return (status, body as text), or a string saying why it did not come."""
    deadline = time.monotonic() + timeout
    try:
        connection.request("GET", path or "/", headers=headers)
        response = connection.getresponse()
        chunks, size = [], 0
        while chunk := response.read(65536):
            chunks.append(chunk)
            size += len(chunk)
            if time.monotonic() > deadline or size > MAX_PAGE:
                return "too slow or too big"  # a proxy that drips the page is no use
    except (OSError, http.client.HTTPException) as error:
        return f"{type(error).__name__}: {error}"
    return response.status, text(b"".join(chunks))


def fetch_problem(tls: ssl.SSLSocket, url: str, timeout: float) -> str | None:
    """Request `url` (a notebook's page) over the established TLS connection and say why what came
    back is not that page: None if it is. The site's block pages (rate limit, challenge) and a
    proxy's own junk are what this is for: they pass the TLS handshake all the same."""
    parts = urlsplit(url)
    path = parts.path + (f"?{parts.query}" if parts.query else "")
    headers = {**LIVE_HEADERS, "Accept-Encoding": "identity"}  # the page as it is, not gzipped
    connection = http.client.HTTPSConnection(parts.hostname, parts.port or 443, timeout=timeout)
    connection.sock = tls  # the tunnel and TLS this proxy already gave us
    tls.settimeout(timeout)  # each read; read_page keeps a deadline for the whole page
    answer = read_page(connection, path, headers, timeout)
    if isinstance(answer, str):
        return answer
    status, body = answer
    if status != 200:
        return f"HTTP {status}"
    if is_blocked(body):
        return "a block page"
    served = canonical_id(body)
    return None if served == page_id(url) else f"not the page asked for ({served})"


def check(  # pylint: disable=too-many-arguments,too-many-positional-arguments
    proxy: Proxy,
    target: tuple[str, int] = TARGET,
    timeout: float = TIMEOUT,
    tls_timeout: float = TLS_TIMEOUT,
    tcp_only: bool = False,
    fetch: str | None = None,
    fetch_timeout: float = FETCH_TIMEOUT,
) -> str:
    """Run the steps on one proxy; return 'ok' or the step where it stopped (STAGES). With
    `fetch` (a page address) the last step is to request that page through the proxy."""
    if tcp_only:
        try:
            socket.create_connection((proxy.host, proxy.port), timeout=timeout).close()
        except (OSError, UnicodeError):
            return "tcp"
        return "ok"
    try:
        sock = open_tunnel(proxy, *target, timeout)
    except Failure as e:
        logger.debug("%s stopped at %s: %s", proxy.name, e.stage, e.reason)
        return e.stage
    try:
        sock.settimeout(tls_timeout)
        with tls_context().wrap_socket(sock, server_hostname=target[0]) as tls:
            problem = fetch_problem(tls, fetch, fetch_timeout) if fetch else None
            if problem:
                logger.debug("%s stopped at page: %s", proxy.name, problem)
            return "page" if problem else "ok"
    except ssl.SSLCertVerificationError:
        return "tls-cert"
    except OSError:  # includes other SSLErrors, resets and timeouts
        return "tls"
    finally:
        sock.close()


def check_all(proxies: list[Proxy], batch: int = BATCH, **options) -> dict[Proxy, str]:
    """Check the proxies, `batch` at a time and each batch in parallel; return {proxy:
    result}. `options` go to check()."""
    results: dict[Proxy, str] = {}
    batches = [proxies[i : i + batch] for i in range(0, len(proxies), batch)]
    for n, part in enumerate(batches, 1):
        with ThreadPoolExecutor(max_workers=len(part)) as pool:
            answers = list(pool.map(lambda p: check(p, **options), part))
        results.update(zip(part, answers))
        logger.info("batch %d/%d: %d of %d passed", n, len(batches), answers.count("ok"), len(part))
    return results

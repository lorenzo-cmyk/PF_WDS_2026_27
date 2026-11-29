"""Read the proxies of a list and run the steps of the check on each, a batch at a time."""

from __future__ import annotations

import logging
import re
import socket
import ssl
from concurrent.futures import ThreadPoolExecutor

from ..scraper.socks5 import Proxy
from .socks5 import Failure, open_tunnel

logger = logging.getLogger(__name__)

BATCH = 256  # proxies checked at the same time
TIMEOUT = 2.5  # seconds for the TCP connection, the SOCKS5 handshake and the CONNECT
TLS_TIMEOUT = 10  # seconds for the TLS handshake
TARGET = ("www.notebookcheck.net", 443)
STAGES = ("tcp", "socks5", "tls-cert", "tls")  # where a proxy can stop, in order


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


def check(
    proxy: Proxy,
    target: tuple[str, int] = TARGET,
    timeout: float = TIMEOUT,
    tls_timeout: float = TLS_TIMEOUT,
    tcp_only: bool = False,
) -> str:
    """Run the steps on one proxy; return 'ok' or the step where it stopped (STAGES)."""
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
        with tls_context().wrap_socket(sock, server_hostname=target[0]):
            return "ok"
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

"""The command line: `uv run python -m src.proxycheck FILE [options]` (see the package docs)."""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

from urllib.parse import urlsplit

from . import check
from ..scraper.checks import page_id
from ..scraper.util import configure_logging
from .check import STAGES, check_all, proxy_of


def parse_target(value: str) -> tuple[str, int]:
    """Parse --target `host[:port]` (port 443 by default)."""
    host, colon, port = value.rpartition(":")
    if not colon:
        return value, 443
    if not host or not port.isdigit() or not 0 < int(port) < 65536:
        raise argparse.ArgumentTypeError(f"not a host[:port]: {value!r}")
    return host, int(port)


def parse_fetch(value: str) -> str:
    """Parse --fetch: the address of a notebook's page, on https."""
    if urlsplit(value).scheme != "https" or not urlsplit(value).hostname or page_id(value) is None:
        raise argparse.ArgumentTypeError(
            f"not the https address of a notebook's page (Name.815767.0.html): {value!r}"
        )
    return value


def build_parser() -> argparse.ArgumentParser:
    """Return the argument parser."""
    ap = argparse.ArgumentParser(
        prog="uv run python -m src.proxycheck",
        description="Keep only the proxies of a list that work end to end: TCP connection, "
        "SOCKS5 tunnel to the target, TLS handshake with a verified certificate, and with --fetch "
        "the page itself.",
    )
    ap.add_argument("file", type=Path, help="the proxy list, one [user:pass@]host[:port] per line")
    ap.add_argument("-o", "--output", type=Path, help="write here instead of rewriting FILE")
    ap.add_argument(
        "-t", "--timeout", type=float, default=check.TIMEOUT, help="TCP, SOCKS5, CONNECT: seconds"
    )
    ap.add_argument(
        "--tls-timeout", type=float, default=check.TLS_TIMEOUT, help="TLS handshake: seconds"
    )
    ap.add_argument("-b", "--batch", type=int, default=check.BATCH, help="proxies in parallel")
    ap.add_argument(
        "--target",
        type=parse_target,
        default=check.TARGET,
        metavar="HOST[:PORT]",
        help="where the tunnel and the TLS handshake go (www.notebookcheck.net:443)",
    )
    ap.add_argument("--tcp-only", action="store_true", help="only check the TCP connection")
    ap.add_argument(
        "--fetch",
        type=parse_fetch,
        metavar="URL",
        help="also request this notebook page through each proxy that passes the TLS handshake, "
        "and keep it only if the real page comes back (not a block page, a challenge or junk); the "
        "tunnel then goes to the host of URL",
    )
    ap.add_argument(
        "--fetch-timeout",
        type=float,
        default=check.FETCH_TIMEOUT,
        help="--fetch: seconds for the page to arrive",
    )
    return ap


def summary(results: dict, kept: int, total: int, malformed: int, out: Path) -> str:
    """The one-line outcome: how many proxies passed and where the others stopped."""
    counts = {stage: list(results.values()).count(stage) for stage in STAGES}
    stopped = ", ".join(f"{n} at {s}" for s, n in counts.items() if n)
    bad = f"; {malformed} malformed lines dropped" if malformed else ""
    return (
        f"{list(results.values()).count('ok')} of {len(results)} proxies passed"
        f"{' (stopped: ' + stopped + ')' if stopped else ''}; {kept} of {total} lines kept"
        f"{bad} -> {out}"
    )


def main() -> int:
    """Read the list, check its proxies, write the lines whose proxy passed."""
    configure_logging()
    args = build_parser().parse_args()
    if args.fetch and args.tcp_only:
        sys.exit("--fetch and --tcp-only exclude each other")
    if args.batch < 1 or min(args.timeout, args.tls_timeout, args.fetch_timeout) <= 0:
        sys.exit("--batch must be at least 1, the timeouts positive")
    try:
        lines = args.file.read_text(encoding="utf-8").splitlines()
    except OSError as e:
        sys.exit(f"cannot read {args.file}: {e.strerror or e}")
    parsed = [proxy_of(ln) for ln in lines]
    proxies = list(dict.fromkeys(p for p in parsed if p))  # distinct, in order
    if not proxies:
        sys.exit(f"no proxy found in {args.file}")
    results = check_all(
        proxies,
        args.batch,
        target=(
            (urlsplit(args.fetch).hostname, urlsplit(args.fetch).port or 443)
            if args.fetch
            else args.target
        ),
        timeout=args.timeout,
        tls_timeout=args.tls_timeout,
        tcp_only=args.tcp_only,
        fetch=args.fetch,
        fetch_timeout=args.fetch_timeout,
    )
    if "ok" not in results.values():
        sys.exit(summary(results, 0, 0, 0, args.file) + "\nno proxy passed: nothing written")
    kept = [ln for ln, p in zip(lines, parsed) if p is None or (p and results[p] == "ok")]
    out = args.output or args.file
    tmp = out.with_name(out.name + ".part")
    tmp.write_text("\n".join(kept) + "\n", encoding="utf-8")
    os.replace(tmp, out)
    total = sum(p is not None for p in parsed)
    left = sum(p is not None for p in map(proxy_of, kept))
    malformed = sum(p is False for p in parsed)
    print(summary(results, left, total, malformed, out), file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())

"""
The command line: argument parsing, building the network stack from the global flags, and
turning the exceptions that end a run into messages and exit statuses.

Exit status: 0 done; 1 fatal error (no source gave a valid file); 2 rate-limited, every
--socks5 proxy dropped, or the page left for later (re-run later); 3 --offline needed a file
that is not saved; 130 interrupted. Every command resumes where it stopped.
"""

from __future__ import annotations

import argparse
import logging
import sys
from collections.abc import Callable

from .config import LIBRARY_DIR, PAGES_DIR
from .discover import cmd_discover
from .errors import LiveBlocked, Offline, ProxiesExhausted, Unavailable, WaybackRateLimited
from .net import Net
from .pages import cmd_pages
from .socks5 import ProxyPool, load_proxies
from .status import cmd_status
from .transport import Transport
from .util import configure_logging

logger = logging.getLogger(__name__)

DESCRIPTION = """\
Local snapshot of the raw Notebookcheck pages. Python 3.10+; this scraper uses the standard
library only. The deliverable is the bytes exactly as served.

    discover   download the Notebook Library index           -> data/library/
    pages      download the pages of the notebooks named     -> data/pages/
    status     what is saved

A saved file is never downloaded again unless you pass --refresh. The global flags
(--offline, --wayback-only, --no-wayback, --socks5) go before or after the command.
See README.md.
"""

COMMANDS: dict[str, Callable[[Net, argparse.Namespace], None]] = {
    "discover": cmd_discover,
    "pages": cmd_pages,
    "status": cmd_status,
}

# (flag, argparse options) of the global flags, shared by the main parser and, hidden, by
# every command's parser
GLOBAL_FLAGS = {
    "--offline": {
        "action": "store_true",
        "help": "never contact any endpoint; work only from files already saved",
    },
    "--wayback-only": {
        "action": "store_true",
        "help": "never contact notebookcheck (pages from the Wayback Machine only)",
    },
    "--no-wayback": {
        "action": "store_true",
        "help": "never contact the Wayback Machine (pages from notebookcheck only)",
    },
    "--socks5": {
        "metavar": "FILE|LIST",
        "help": "route all traffic through SOCKS5 proxies: a file with one "
        "[user:pass@]host[:port] per line (# comments ok) or a comma- or space-separated list; "
        "the first proxy is used until it stops answering or requests start failing "
        "in a row, then the next one",
    },
}


def positive_int(value: str) -> int:
    """An argparse type: an integer of at least 1 (a negative --limit would slice from the end)."""
    try:
        number = int(value)
    except ValueError:
        raise argparse.ArgumentTypeError(f"{value!r} is not a number") from None
    if number < 1:
        raise argparse.ArgumentTypeError("must be at least 1")
    return number


def build_parser() -> argparse.ArgumentParser:
    """Return the argument parser of the commands."""
    ap = argparse.ArgumentParser(
        prog="uv run python -m src.scraper",
        description=DESCRIPTION,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    for flag, options in GLOBAL_FLAGS.items():
        ap.add_argument(flag, **options)
    sub = ap.add_subparsers(dest="cmd", required=True)

    def command(name: str, help_text: str) -> argparse.ArgumentParser:
        """Add a command; it also accepts the global flags (hidden), so they work after it.
        SUPPRESS defaults keep the values given before the command."""
        p = sub.add_parser(name, help=help_text)
        for flag, options in GLOBAL_FLAGS.items():
            hidden = {**options, "default": argparse.SUPPRESS, "help": argparse.SUPPRESS}
            p.add_argument(flag, **hidden)
        return p

    p = command("discover", "download the Notebook Library index -> data/library/")
    p.add_argument(
        "--refresh",
        action="store_true",
        help="download it again; the saved page is replaced only when the new download succeeds",
    )
    p = command("pages", "download the page of each notebook named -> data/pages/")
    p.add_argument(
        "targets",
        nargs="+",
        metavar="TARGET",
        help="a notebook page address, its number (815767 in Name.815767.0.html), or a file "
        "listing them, one per line (the first tab-separated column; # comments ok), such as "
        "Prices' pages.tsv",
    )
    p.add_argument(
        "--limit", type=positive_int, metavar="N", help="download at most N pages this run"
    )
    p.add_argument(
        "--workers",
        type=int,
        default=1,
        metavar="N",
        help="download N pages at once, each worker on a proxy of its own (needs --socks5); a "
        "proxy that dies is replaced by the next unused one (default 1: one at a time)",
    )
    p.add_argument(
        "--refresh",
        action="store_true",
        help="download the pages again; a saved page is replaced only when the new one is here",
    )
    command("status", "what is saved and where it came from")
    return ap


def build_net(args: argparse.Namespace) -> Net:
    """Build the network stack the global flags ask for.

    Exits with a message if the flags contradict each other or --socks5 is malformed."""
    if args.wayback_only and args.no_wayback:
        sys.exit("--wayback-only and --no-wayback exclude each other.")
    pool = None
    if args.socks5:
        try:
            pool = ProxyPool(load_proxies(args.socks5))
        except (ValueError, OSError) as e:
            sys.exit(f"--socks5: {e}")
        logger.info("traffic through SOCKS5 proxy %s (1 of %d)", pool.current().name, len(pool))
    transport = Transport(offline=args.offline, pool=pool)
    return Net(transport, wayback_only=args.wayback_only, no_wayback=args.no_wayback)


def parallel_proxies(args: argparse.Namespace) -> list:
    """The proxies the workers of `pages --workers N` share out; exits on a contradiction."""
    if args.workers < 1:
        sys.exit("--workers must be at least 1.")
    if args.workers == 1:
        return []
    if not args.socks5:
        sys.exit("--workers needs --socks5: the workers go through a proxy each.")
    return load_proxies(args.socks5)  # build_net has already checked that it loads


def main(argv: list[str] | None = None) -> None:
    """Run the command line; exits with the status described in the module docstring."""
    configure_logging()
    args = build_parser().parse_args(argv)
    LIBRARY_DIR.mkdir(parents=True, exist_ok=True)
    PAGES_DIR.mkdir(parents=True, exist_ok=True)
    net = build_net(args)
    if args.cmd == "pages":
        args.proxies = parallel_proxies(args)
    try:
        COMMANDS[args.cmd](net, args)
    except WaybackRateLimited:
        logger.error("The Wayback Machine is rate-limiting us (HTTP 429). Re-run later to resume.")
        sys.exit(2)
    except ProxiesExhausted:
        logger.error(
            "Every --socks5 proxy was dropped (not answering or failing). Saved files "
            "are kept; re-run later, or with a fresher proxy list."
        )
        sys.exit(2)
    except LiveBlocked as e:
        why = (
            "--wayback-only" if net.wayback_only else "notebookcheck is blocking us (HTTP 429/403)"
        )
        left = f": {e.args[0]}" if e.args else ""
        logger.error("%s%s. Saved files are kept; re-run later.", why, left)
        sys.exit(2)
    except Offline as e:
        logger.error("--offline: stopped before requesting %s", e.args[0])
        sys.exit(3)
    except Unavailable as e:
        logger.error("%s", e)
        sys.exit(1)
    except OSError as e:  # a file that cannot be written (disk full, permissions)
        logger.error("%s", e)
        sys.exit(1)
    except KeyboardInterrupt:
        logger.warning("Interrupted. Saved files are kept; re-run the same command to resume.")
        sys.exit(130)

"""
The command line: argument parsing, building the network stack from the global flags, and
turning the exceptions that end a run into messages and exit statuses.

Exit status: 0 done; 1 fatal error (no source gave a valid file); 2 rate-limited, every
--socks5 proxy dropped, or phones left for later (re-run later); 3 --offline needed a file
that is not saved; 130 interrupted. Every command resumes where it stopped.
"""

from __future__ import annotations

import argparse
import logging
import sys
from collections.abc import Callable

from .combos import cmd_combos
from .config import IMAGES_DIR, LISTINGS_DIR, PHONES_DIR
from .discover import cmd_discover
from .errors import LiveBlocked, Offline, ProxiesExhausted, Unavailable, WaybackRateLimited
from .fetch import cmd_fetch
from .net import Net
from .socks5 import ProxyPool, load_proxies
from .status import cmd_status
from .transport import Transport
from .util import configure_logging

logger = logging.getLogger(__name__)

DESCRIPTION = """\
Local snapshot of the raw GSMArena datasheet page + main picture of every phone announced
in a year range. Python 3.15+; this scraper uses the standard library only (the parsers
need pydantic). The deliverable is the bytes
exactly as served; the parsers are in src/parsers/.

    discover   find the devices in the year range            -> data/phones.tsv
    fetch      download each phone's page and main picture   -> data/phones/, data/images/
    status     what is saved and what is missing
    combos     download the CA / EN-DC combos list           -> data/combos/

A saved file is never downloaded again unless you pass --refresh. Commands resume where
they stopped. The global flags (--offline, --wayback-only, --no-wayback, --socks5) go
before or after the command. See README.md.
"""

COMMANDS: dict[str, Callable[[Net, argparse.Namespace], None]] = {
    "discover": cmd_discover,
    "fetch": cmd_fetch,
    "status": cmd_status,
    "combos": cmd_combos,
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
        "help": "fetch: never contact gsmarena (pages and pictures from Wayback only)",
    },
    "--no-wayback": {
        "action": "store_true",
        "help": "fetch: never contact the Wayback Machine (pages and pictures from gsmarena only)",
    },
    "--socks5": {
        "metavar": "FILE|LIST",
        "help": "route all traffic through SOCKS5 proxies: a file with one "
        "[user:pass@]host[:port] per line (# comments ok) or a comma- or space-separated list; "
        "the first proxy is used until it stops answering or requests start failing "
        "in a row, then the next one",
    },
}


def positive(value: str) -> int:
    """An argument that must be a whole number of 1 or more (--limit 0 would mean every phone)."""
    try:
        number = int(value)
    except ValueError:
        number = 0
    if number < 1:
        raise argparse.ArgumentTypeError(f"must be a whole number of 1 or more, not {value!r}")
    return number


def build_parser() -> argparse.ArgumentParser:
    """Return the argument parser of the four commands."""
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

    p = command("discover", "find devices in the year range -> data/phones.tsv")
    p.add_argument("--from", dest="from_year", type=int, default=2023, help="first year (2023)")
    p.add_argument("--to", dest="to_year", type=int, default=2026, help="last year (2026)")
    p.add_argument("--brand", nargs="+", help="only these brands (slug or name)")
    p.add_argument("--refresh", action="store_true", help="re-download listing pages")
    p.add_argument(
        "--new",
        action="store_true",
        help="only look for new devices: read the first pages of each brand, add what is new "
        "to phones.tsv, change nothing else (not with --refresh, --heuristic or --offline)",
    )
    p.add_argument(
        "--heuristic",
        action="store_true",
        help="read fewer listing pages: stop once pages hold only devices announced "
        "before --from (plus the tail); default: read every page",
    )
    p = command("fetch", "download raw phone pages and their main picture")
    p.add_argument(
        "targets", nargs="*", help="slugs, URLs or files of them (default: data/phones.tsv)"
    )
    p.add_argument("--brand", action="append", help="only this brand (repeat for more)")
    p.add_argument("--limit", type=positive, help="work on at most this many phones (1 or more)")
    p.add_argument(
        "--refresh",
        action="store_true",
        help="download the pages again (pictures only if missing); an old page is replaced "
        "only when the new download succeeds",
    )
    command("status", "summary of what is saved and missing")
    p = command("combos", "download the CA / EN-DC combos list -> data/combos/")
    p.add_argument("--refresh", action="store_true", help="download it again")
    return ap


def build_net(args: argparse.Namespace) -> Net:
    """Build the network stack the global flags ask for.

    Exits with a message if the flags contradict each other or --socks5 is malformed."""
    if args.wayback_only and args.no_wayback:
        sys.exit("--wayback-only and --no-wayback exclude each other.")
    if args.wayback_only and args.cmd == "discover":
        sys.exit("discover reads brand listings from gsmarena only; drop --wayback-only.")
    pool = None
    if args.socks5:
        try:
            pool = ProxyPool(load_proxies(args.socks5))
        except (ValueError, OSError) as e:
            sys.exit(f"--socks5: {e}")
        logger.info("traffic through SOCKS5 proxy %s (1 of %d)", pool.current().name, len(pool))
    transport = Transport(offline=args.offline, pool=pool)
    return Net(transport, wayback_only=args.wayback_only, no_wayback=args.no_wayback)


def main(argv: list[str] | None = None) -> None:
    """Run the command line; exits with the status described in the module docstring."""
    configure_logging()
    args = build_parser().parse_args(argv)
    for d in (PHONES_DIR, IMAGES_DIR, LISTINGS_DIR):
        d.mkdir(parents=True, exist_ok=True)
    net = build_net(args)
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
        why = "--wayback-only" if net.wayback_only else "gsmarena is blocking us (HTTP 429/403)"
        left = f": {e.args[0]}" if e.args else ""
        logger.error("%s%s. Saved files are kept; re-run later.", why, left)
        sys.exit(2)
    except Offline as e:
        logger.error("--offline: stopped before requesting %s", e.args[0])
        sys.exit(3)
    except Unavailable as e:
        logger.error("%s", e)
        sys.exit(1)
    except KeyboardInterrupt:
        logger.warning("Interrupted. Saved files are kept; re-run the same command to resume.")
        sys.exit(130)

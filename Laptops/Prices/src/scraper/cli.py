"""Arguments, wiring and exit statuses."""

import argparse
import logging
from contextlib import AbstractContextManager
from datetime import date
from pathlib import Path
from typing import Callable, Sequence

from ..common.files import newest_folder
from ..common.logs import configure_logging
from ..common.paths import IMAGES_DIR, PARSED_DIR, SNAPSHOTS_DIR
from . import config
from .browser import open_chrome
from .catalog import fits
from .errors import Blocked, ScraperError
from .fetch import Fetcher, fetch_catalog
from .images import DELAY_SECONDS, fetch_images, read_products
from .store import Snapshot, read_plan

logger = logging.getLogger(__name__)

EXIT_OK, EXIT_ERROR, EXIT_STOPPED = 0, 1, 2

BrowserFactory = Callable[..., AbstractContextManager[Fetcher]]


def _positive_int(text: str) -> int:
    """An --max-pages value: 1 or more (0 would fetch nothing and still end as a success)."""
    number = int(text)
    if number < 1:
        raise argparse.ArgumentTypeError(f"{text} is not 1 or more")
    return number


def _not_negative(text: str) -> float:
    """A --delay value: 0 or more seconds."""
    seconds = float(text)
    if seconds < 0:
        raise argparse.ArgumentTypeError(f"{text} is negative")
    return seconds


def build_parser() -> argparse.ArgumentParser:
    """The command line."""
    parser = argparse.ArgumentParser(prog="python -m src.scraper", description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)

    fetch = commands.add_parser("fetch", help="save the catalogue pages as raw HTML")
    fetch.add_argument("--snapshot", help="snapshot name (default: today, YYYY-MM-DD)")
    fetch.add_argument("--refresh", action="store_true", help="download saved pages again")
    fetch.add_argument(
        "--max-pages", type=_positive_int, metavar="N", help="stop each slice after page N"
    )
    fetch.add_argument(
        "--only",
        metavar="KEYS",
        help="only the slices whose key starts with one of these (comma-separated)",
    )
    fetch.add_argument(
        "--delay",
        type=_not_negative,
        default=config.DELAY_SECONDS,
        metavar="SECONDS",
        help="pause between pages, up to %(default)s x1.5 (default %(default)s)",
    )
    fetch.add_argument(
        "--headless",
        action="store_true",
        help="no Chrome window (Akamai is more likely to refuse it)",
    )
    fetch.add_argument("--chrome", metavar="PATH", help="Chrome executable (or set CHROME_PATH)")
    fetch.add_argument(
        "--cdp-url",
        metavar="URL",
        help="attach to a running Chrome instead, e.g. http://localhost:9222",
    )

    images = commands.add_parser(
        "images", help="save the product pictures of a parsed snapshot from idealo's CDN"
    )
    images.add_argument("--snapshot", help="folder of data/parsed/ (default: the latest)")
    images.add_argument("--refresh", action="store_true", help="download saved pictures again")
    images.add_argument("--limit", type=_positive_int, metavar="N", help="at most N pictures")
    images.add_argument(
        "--delay",
        type=_not_negative,
        default=DELAY_SECONDS,
        metavar="SECONDS",
        help="pause between pictures (default %(default)s)",
    )

    status = commands.add_parser("status", help="what a snapshot holds and what is missing")
    status.add_argument("--snapshot", help="snapshot name (default: the latest)")
    return parser


def cmd_fetch(args: argparse.Namespace, browser: BrowserFactory, root: Path) -> int:
    """`fetch`: save the catalogue slices."""
    name = args.snapshot or date.today().isoformat()
    directory = root / name
    logger.info("snapshot %s", directory)
    only = [key for key in (args.only or "").split(",") if key] or None
    with browser(chrome=args.chrome, headless=args.headless, cdp_url=args.cdp_url) as fetcher:
        try:
            summary = fetch_catalog(
                fetcher,
                directory,
                refresh=args.refresh,
                max_pages=args.max_pages,
                only=only,
                delay=args.delay,
            )
        except Blocked as error:
            logger.error("%s", error, exc_info=logger.isEnabledFor(logging.DEBUG))
            logger.error("stopped; run the same command again to resume")
            return EXIT_STOPPED
    logger.info(
        "done: %d slices, %d pages fetched, %d already saved",
        summary.slices,
        summary.fetched,
        summary.skipped,
    )
    if summary.truncated:
        logger.warning(
            "%d slices are cut off at 14 pages: %s",
            len(summary.truncated),
            ", ".join(summary.truncated),
        )
    return EXIT_OK


def cmd_images(args: argparse.Namespace, parsed: Path, images: Path) -> int:
    """`images`: save the product pictures of a parsed snapshot."""
    folder = parsed / args.snapshot if args.snapshot else newest_folder(parsed, "products.jsonl")
    if folder is None or not (folder / "products.jsonl").is_file():
        print("no parsed snapshot: run `python -m src.parsers.products` first")
        return EXIT_ERROR
    counts = fetch_images(
        read_products(folder / "products.jsonl"),
        images,
        refresh=args.refresh,
        limit=args.limit,
        delay=args.delay,
    )
    logger.info(
        "done: %d saved, %d already saved, %d failed, %d products without a picture",
        counts["saved"],
        counts["already"],
        counts["failed"],
        counts["no_picture"],
    )
    return EXIT_ERROR if counts["failed"] else EXIT_OK


def cmd_status(args: argparse.Namespace, root: Path) -> int:
    """`status`: what a snapshot holds."""
    latest = newest_folder(root, "plan.json")
    name = args.snapshot or (latest.name if latest else None)
    plan = read_plan(root / name) if name else None
    if plan is None:
        print("no snapshot with a plan yet: run `fetch` first")
        return EXIT_ERROR
    slices = [(one, Snapshot(root / name / one.key)) for one in plan.slices]
    complete = [
        one.key
        for one, snap in slices
        if snap.pages and snap.expected_pages() and not snap.missing()
    ]
    todo = [one.key for one, _ in slices if one.key not in complete]
    cut = [one.key for one, snap in slices if not fits(snap.total)]
    pages = sum(len(snap.pages) for _, snap in slices)
    tiles = sum(e["items"] for _, snap in slices for e in snap.pages.values())
    size = sum(e["bytes"] for _, snap in slices for e in snap.pages.values())
    print(
        f"snapshot {name}: {len(complete)}/{len(slices)} slices complete, {pages} pages, "
        f"{tiles} product tiles, {size / 1_048_576:.1f} MiB"
    )
    if todo:
        print(f"to fetch {len(todo)}: " + ", ".join(todo[:12]) + (" ..." if len(todo) > 12 else ""))
    if cut:
        print(f"cut off at 14 pages {len(cut)}: " + ", ".join(cut))
    announced = sum(snap.total or one.count or 0 for one, snap in slices)
    if plan.total and announced != plan.total:
        print(f"coverage: the slices announce {announced} of {plan.total} products")
    return EXIT_OK


def main(
    argv: Sequence[str] | None = None,
    *,
    browser: BrowserFactory = open_chrome,
    root: Path = SNAPSHOTS_DIR,
    parsed: Path = PARSED_DIR,
    images: Path = IMAGES_DIR,
) -> int:
    """Run the command line; returns the exit status."""
    configure_logging()
    args = build_parser().parse_args(argv)
    logger.debug("command %s, snapshots in %s", args.command, root)
    try:
        if args.command == "fetch":
            return cmd_fetch(args, browser, root)
        if args.command == "images":
            return cmd_images(args, parsed, images)
        return cmd_status(args, root)
    except ScraperError as error:
        logger.error("%s", error, exc_info=logger.isEnabledFor(logging.DEBUG))
        return EXIT_ERROR

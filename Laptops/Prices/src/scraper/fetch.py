"""The fetch loop: every slice of the catalogue, every page, resuming where a run stopped."""

import logging
import random
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Protocol, TypeVar

from . import config
from .catalog import Selection, count_items, fits, page_url, pages_for, used_products_hidden
from .errors import Blocked, EarlyEnd, ListingEnded, PageRejected, ScraperError
from .plan import Discovery, Plan, build_plan, check_years
from .store import Snapshot, read_plan, write_plan

logger = logging.getLogger(__name__)

T = TypeVar("T")
Sleep = Callable[[float], None]


@dataclass(frozen=True)
class Page:
    """What the browser got for one address."""

    status: int
    body: bytes  # the server's HTML, exactly as sent
    current: int | None  # the page number the pagination bar marks as current
    last: int | None  # the highest page number the pagination bar shows
    total: int | None = None  # the product count the page announces for its listing


class Fetcher(Protocol):
    """Anything that can drive the site (Chrome, or a test double)."""

    def prepare(self) -> str:
        """Set the session up (cookies, used products off); return the options suffix."""

    def discover(self, options: str) -> Discovery:
        """Read the filter ids of the years and brands from the site."""

    def get(self, url: str) -> Page:
        """Load `url` and return the page."""


@dataclass
class Summary:
    """What one run did."""

    fetched: int = 0
    skipped: int = 0
    slices: int = 0
    truncated: list[str] = field(default_factory=list)  # slices too big for the 14 pages


def check(page: Page, number: int) -> None:
    """Raise PageRejected unless `page` is catalogue page `number`, products on it, used hidden."""
    logger.debug(
        "checking page %d: HTTP %s, current %s, last %s, total %s",
        number,
        page.status,
        page.current,
        page.last,
        page.total,
    )
    if page.status != 200:
        raise PageRejected(f"HTTP {page.status}")
    if count_items(page.body) == 0:
        raise PageRejected("no product tiles in the HTML (a challenge page?)")
    if not used_products_hidden(page.body):
        raise PageRejected("the HTML still shows used products")
    if page.current == 1 and number > 1:
        # idealo shows a listing's first 14 pages only and sends anything deeper back to page 1,
        # whatever the pagination bar claims to have: not a failure, the end.
        raise ListingEnded(f"page {number} was answered with page 1")
    if page.current != number:
        raise PageRejected(f"the pagination says page {page.current}, expected {number}")


def _retry(action: Callable[[], T], what: str, sleep: Sleep) -> T:
    """Run `action`, retrying after growing pauses while it raises PageRejected."""
    failure = PageRejected("never tried")
    for wait in (0, *config.RETRY_WAITS):
        if wait:
            logger.warning("%s: %s; retrying in %ds", what, failure, wait)
            sleep(wait)
        try:
            return action()
        except PageRejected as error:
            failure = error
    raise Blocked(f"{what} stayed invalid: {failure}") from failure


class Pacer:  # pylint: disable=too-few-public-methods
    """Pauses a random while before every request but the first one of the run."""

    def __init__(self, delay: float, sleep: Sleep):
        self._delay = delay
        self._sleep = sleep
        self._started = False

    def __call__(self) -> None:
        if self._started:
            self._sleep(random.uniform(self._delay, self._delay * config.DELAY_JITTER))
        self._started = True


def _get_valid(fetcher: Fetcher, url: str, number: int, sleep: Sleep) -> Page:
    """Load page `number` at `url`; Blocked when it never comes right."""

    def load() -> Page:
        page = fetcher.get(url)
        try:
            check(page, number)
        except ListingEnded as ended:
            expected = pages_for(page.total)
            if number <= expected:  # the count says there is more: a hiccup until proven otherwise
                raise EarlyEnd(f"{ended}, but the listing announces {expected} pages") from ended
            raise
        return page

    try:
        return _retry(load, f"page {number} ({url})", sleep)
    except Blocked as blocked:
        if isinstance(blocked.__cause__, EarlyEnd):
            # Asked again and again, the site keeps saying the listing stops here: believe it
            # (the announced count can overstate), but say so.
            logger.warning("%s", blocked)
            raise ListingEnded(str(blocked.__cause__)) from blocked
        raise


def fetch_slice(  # pylint: disable=too-many-arguments
    fetcher: Fetcher,
    snapshot: Snapshot,
    selection: Selection,
    *,
    refresh: bool,
    max_pages: int | None,
    pace: Callable[[], None],
    sleep: Sleep,
) -> tuple[int, int]:
    """Save the pages of one slice into `snapshot`; returns (fetched, skipped).

    The loop runs to the last page the pagination bar shows or the announced product count takes,
    whichever is larger, or to the page after which the site answers with page 1. A page that
    stays invalid raises Blocked; what was saved stays saved.
    """
    if snapshot.pages and snapshot.selection != selection:
        if not refresh:
            raise ScraperError(
                f"{snapshot.directory.name} was fetched with other filters "
                f"({snapshot.selection}, now {selection}): use --refresh or another --snapshot"
            )
        logger.warning("filters changed: discarding the %d pages saved", len(snapshot.pages))
        snapshot.reset()
    snapshot.selection = selection
    if refresh:
        snapshot.forget_end()
    # The pagination bar is not always right about the last page (see the browser's script), so
    # the announced product count counts too, also for a slice saved by an earlier run; only an
    # end the site confirmed (`ended`) is final.
    last = snapshot.expected_pages() or None
    fetched = skipped = 0
    number = 1
    while (last is None or number <= last) and (max_pages is None or number <= max_pages):
        if snapshot.has(number) and not refresh:
            logger.debug("page %d already saved", number)
            skipped += 1
        else:
            pace()
            try:
                page = _get_valid(fetcher, page_url(number, selection), number, sleep)
            except ListingEnded as ended:
                logger.info("%s: the listing ends at page %d", ended, number - 1)
                snapshot.set_last_page(number - 1)
                break
            last = max(last or 0, page.last or number, pages_for(page.total))
            snapshot.save(number, page.body, last, page.total)
            fetched += 1
            logger.info("  page %d/%d saved (%d bytes)", number, last, len(page.body))
        number += 1
    return fetched, skipped


def load_plan(fetcher: Fetcher, directory: Path, options: str, sleep: Sleep) -> Plan:
    """The snapshot's plan: the saved one, or one built from the ids found on the site."""
    saved = read_plan(directory)
    if saved:
        logger.debug("using the saved plan: %d slices", len(saved.slices))
        if saved.options != options:
            raise ScraperError(
                f"{directory.name}: plan made with options {saved.options!r}, now {options!r}"
            )
        return saved
    discovery = _retry(lambda: fetcher.discover(options), "filter discovery", sleep)
    check_years(discovery.years)
    plan = Plan(options, build_plan(discovery), discovery.total)
    write_plan(directory, plan)
    logger.info("plan: %d brands in %d slices", len(discovery.brands), len(plan.slices))
    known = sum(brand.count for brand in discovery.brands)
    if discovery.total and known != discovery.total:
        logger.warning(
            "the brands add up to %d products, the catalogue announces %d: %d are in no brand",
            known,
            discovery.total,
            discovery.total - known,
        )
    return plan


def fetch_catalog(  # pylint: disable=too-many-arguments,too-many-locals
    fetcher: Fetcher,
    directory: Path,
    *,
    refresh: bool = False,
    max_pages: int | None = None,
    only: list[str] | None = None,
    delay: float = config.DELAY_SECONDS,
    sleep: Sleep = time.sleep,
) -> Summary:
    """Save every slice of the catalogue not already in `directory` (all of them with `refresh`).

    `only` limits the run to the slices whose key starts with one of its prefixes.
    """
    logger.info("fetching into %s (refresh=%s, max_pages=%s)", directory, refresh, max_pages)
    options = _retry(fetcher.prepare, "session setup", sleep)
    slices = load_plan(fetcher, directory, options, sleep).slices
    if only:
        slices = [s for s in slices if s.key.startswith(tuple(only))]
        if not slices:
            raise ScraperError(f"no slice starts with {', '.join(only)}")
    pace = Pacer(delay, sleep)
    summary = Summary()
    for index, one in enumerate(slices, 1):
        logger.info("[%d/%d] %s (%s products)", index, len(slices), one.label, one.count or "?")
        snapshot = Snapshot(directory / one.key)
        fetched, skipped = fetch_slice(
            fetcher,
            snapshot,
            one.selection(options),
            refresh=refresh,
            max_pages=max_pages,
            pace=pace,
            sleep=sleep,
        )
        summary.fetched += fetched
        summary.skipped += skipped
        summary.slices += 1
        if not fits(snapshot.total):
            logger.warning(
                "%s holds %d products: more than %d, the end is cut off",
                one.label,
                snapshot.total,
                config.SLICE_CAPACITY,
            )
            summary.truncated.append(one.key)
    return summary

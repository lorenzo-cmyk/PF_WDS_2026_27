"""Drives a real Chrome with Playwright. The only module that imports Playwright.

idealo.it sits behind Akamai, which answers a plain HTTP client with 403, so the pages are
loaded the way a person's browser loads them: a visible Chrome with its own profile. The page
saved is the server's response body, byte-for-byte, not the DOM after the scripts ran.
"""

import logging
import os
import random
import re
import shutil
import time
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator

from playwright.sync_api import Error as PlaywrightError
from playwright.sync_api import Page as BrowserPage
from playwright.sync_api import sync_playwright

from . import config
from .catalog import Selection, count_items, page_url, selection_of
from .errors import BrowserError, PageRejected
from .fetch import Page
from .plan import Brand, Discovery

logger = logging.getLogger(__name__)

# What the loaded listing says about itself: the pagination bar (the current page is the element
# marked aria-current, the others are links labelled with their number; "pagina successiva" is not
# a number and is dropped) and the product count in the title. A listing of one page has no bar.
_LISTING_JS = """() => {
  const none = {current: null, last: null, total: null};
  if (!document.querySelector('[data-testid="result-item"]')) return none;
  const count = document.querySelector('[data-testid="result-count"]');
  const total = count ? parseInt(count.textContent.replace(/\\D/g, ''), 10) : null;
  const bar = document.querySelector('[data-testid="pagination"]');
  if (!bar) return {current: 1, last: 1, total};
  const number = (el) => parseInt(el.getAttribute('aria-label'), 10);
  const labels = [...bar.querySelectorAll('[aria-label]')].map(number).filter(Number.isFinite);
  const current = bar.querySelector('[aria-current]');
  const now = current ? number(current) : null;
  // The link to the next page is labelled "pagina successiva", not with its number, so on a
  // two-page listing the bar shows "1" only: a next link still means one more page.
  if (now !== null && bar.querySelector('a[rel="next"]')) labels.push(now + 1);
  return {current: now, last: labels.length ? Math.max(...labels) : null, total};
}"""

# One filter option, clicked like a person would: the box is found by its heading, opened when
# closed, and the full list is shown ("Elenco completo") when it is the brands. `index` picks the
# n-th option (names repeat: "AGM", "Hammer"/"HAMMER"), -1 picks by `label`. `list` returns the
# options with their counts, `click` the label of the option it clicked (null: nothing found).
_FILTER_JS = """async ([group, label, index, action]) => {
  const wait = (ms) => new Promise((resolve) => setTimeout(resolve, ms));
  const find = () => [...document.querySelectorAll('[data-testid="filter-box"]')]
    .find((box) => box.innerText.trim().startsWith(group));
  const box = find();
  if (!box) return null;
  const inputs = () => [...box.querySelectorAll('[data-testid="checkbox"] input')];
  if (!inputs().length) {
    box.querySelector('button, summary, [role=button], h2, h3')?.click();
    await wait(800);
  }
  const more = [...box.querySelectorAll('button, a, [role=button]')]
    .find((el) => /Elenco completo/i.test(el.innerText));
  if (more) { more.click(); await wait(1500); }
  const options = inputs();
  if (action === 'list') {
    return options.map((input) => {
      const spans = input.parentElement.querySelectorAll('a span');
      const text = spans.length ? spans[spans.length - 1].textContent : '';
      return {name: input.getAttribute('aria-label'), count: parseInt(text.replace(/\\D/g, ''), 10) || 0};
    });
  }
  const target = index >= 0 ? options[index]
    : options.find((input) => input.getAttribute('aria-label') === label);
  if (!target) return null;
  target.click();
  return target.getAttribute('aria-label');
}"""

_COOKIE_ACCEPT = "#usercentrics-cmp-ui button#accept"
_USED_SWITCH = '[data-testid="switch"] input[type="checkbox"]'
_USED_SWITCH_LABEL = '[data-testid="switch"] label'


def find_chrome(explicit: str | None = None) -> str:
    """The Chrome/Chromium executable: --chrome, then $CHROME_PATH, then the usual names."""
    candidate = explicit or os.environ.get("CHROME_PATH")
    if candidate:
        if not Path(candidate).is_file():
            raise BrowserError(f"Chrome not found at {candidate}")
        return candidate
    for command in config.CHROME_COMMANDS:
        found = shutil.which(command)
        if found:
            return found
    raise BrowserError("no Chrome found: install it or pass --chrome PATH (or set CHROME_PATH)")


class ChromeFetcher:  # pylint: disable=too-few-public-methods
    """Loads addresses in one Chrome tab."""

    def __init__(self, tab: BrowserPage):
        self._tab = tab

    def prepare(self) -> str:
        """Accept the cookies, turn "Mostra prodotti usati" off; return the options suffix.

        Done on the first page, loaded without filters. Turning the switch off navigates to
        the same page with the filter in its address, and that suffix is what the next
        pages need.
        """
        first = self.get(page_url(1))
        if first.status != 200 or count_items(first.body) == 0:
            raise PageRejected(f"HTTP {first.status}, no product tiles (a challenge page?)")
        self._accept_cookies()
        try:
            switch = self._tab.locator(_USED_SWITCH)
            switch.wait_for(state="attached", timeout=config.ELEMENT_TIMEOUT_MS)
            if (switch.get_attribute("aria-label", timeout=5_000) or "").endswith(": Sì"):
                self._tab.locator(_USED_SWITCH_LABEL).click(timeout=10_000)
            self._tab.wait_for_function(
                f"document.querySelector('{_USED_SWITCH}')"
                "?.getAttribute('aria-label')?.endsWith(': No')",
                timeout=config.NAVIGATION_TIMEOUT_MS,
            )
            self._tab.wait_for_url(
                re.compile(rf"/cat/{config.CATEGORY_ID}o"), timeout=config.NAVIGATION_TIMEOUT_MS
            )
        except PlaywrightError as error:
            raise PageRejected(f'could not turn "Mostra prodotti usati" off: {error}') from error
        options = selection_of(self._tab.url).options
        if not options:
            raise PageRejected(f"no filter in the address after the switch: {self._tab.url}")
        logger.info("cookies accepted, used products hidden (options %s)", options)
        return options

    def discover(self, options: str) -> Discovery:
        """Read the filter ids of the years and of every brand, by clicking the options.

        idealo gives the ids only in the address a click leads to. Years: each is clicked once
        and the id that appears is its own. Brands: each is clicked on a fresh load of the page
        with all the years selected, and the id that appears is the brand's. It starts from a
        load of its own, so a retry after a failure never meets a half-clicked page.
        """
        self._load(page_url(1, Selection((), options)))
        if selection_of(self._tab.url) != Selection((), options):
            raise PageRejected(f"not on the unfiltered page with the options {options}")
        years: dict[int, int] = {}
        known: set[int] = set()
        for year in config.YEARS:
            ids, _ = self._click_filter(config.YEAR_FILTER, str(year))
            years[year] = _the_new_id(ids, known, f"year {year}")
            known = ids
        with_years = self._tab.url
        self._wait_for_years_in_title()
        total = self._tab.evaluate(_LISTING_JS)["total"]
        logger.info("years: %s (%s products)", years, total)
        options_list = self._filter_script(config.BRAND_FILTER, "", -1, "list")
        if not options_list:
            raise PageRejected(f"no {config.BRAND_FILTER!r} filter on the page")
        brands: list[Brand] = []
        for index, entry in enumerate(options_list):
            if index:
                time.sleep(
                    random.uniform(
                        config.DISCOVERY_PAUSE, config.DISCOVERY_PAUSE * config.DELAY_JITTER
                    )
                )
                self._load(with_years)
            ids, clicked = self._click_filter(config.BRAND_FILTER, index=index)
            if clicked != entry["name"]:  # the list moved under us: the id would be another brand's
                raise PageRejected(f"clicked {clicked!r} where {entry['name']!r} was expected")
            brand_id = _the_new_id(ids, known, f"brand {entry['name']}")
            brands.append(Brand(entry["name"], entry["count"], brand_id))
            logger.info(
                "  brand %d/%d: %s (%d) = %d",
                index + 1,
                len(options_list),
                entry["name"],
                entry["count"],
                brand_id,
            )
        return Discovery(years, brands, total)

    def _wait_for_years_in_title(self) -> None:
        """The address changes before the listing is redrawn; the title (which holds the count)
        names every selected filter once the new results are in."""
        try:
            self._tab.wait_for_function(
                """(years) => {
                  const title = document.querySelector('[data-testid="result-title-container"]');
                  return !!title && years.every((year) => title.textContent.includes(year));
                }""",
                arg=[str(year) for year in config.YEARS],
                timeout=config.NAVIGATION_TIMEOUT_MS,
            )
        except PlaywrightError as error:
            raise PageRejected(f"the listing did not show the selected years: {error}") from error

    def _filter_script(self, group: str, label: str, index: int, action: str):
        try:
            return self._tab.evaluate(_FILTER_JS, [group, label, index, action])
        except PlaywrightError as error:
            raise PageRejected(f"filter {group!r}: {error}") from error

    def _click_filter(self, group: str, label: str = "", index: int = -1) -> tuple[set[int], str]:
        """Click one option; return the filter ids the address carries once the page followed,
        and the label of the option that was clicked."""
        before = self._tab.url
        clicked = self._filter_script(group, label, index, "click")
        if clicked is None:
            raise PageRejected(f"filter option not found: {group!r} {label or index}")
        try:
            self._tab.wait_for_function(
                "(url) => location.href !== url", arg=before, timeout=config.NAVIGATION_TIMEOUT_MS
            )
        except PlaywrightError as error:
            raise PageRejected(
                f"the address did not change after clicking {label or index}"
            ) from error
        return set(selection_of(self._tab.url).ids), clicked

    def _load(self, url: str) -> None:
        try:
            self._tab.goto(url, wait_until="load", timeout=config.NAVIGATION_TIMEOUT_MS)
        except PlaywrightError as error:
            raise PageRejected(f"navigation failed: {error}") from error

    def _accept_cookies(self) -> None:
        """Click "Accetta" on the cookie banner, if it shows up (it is in a shadow root)."""
        button = self._tab.locator(_COOKIE_ACCEPT)
        try:
            button.wait_for(state="visible", timeout=config.COOKIE_BANNER_TIMEOUT_MS)
        except PlaywrightError:
            logger.info("no cookie banner")
            return
        try:
            button.click(timeout=10_000)
            self._tab.wait_for_selector(_COOKIE_ACCEPT, state="detached", timeout=10_000)
        except PlaywrightError as error:
            raise PageRejected(f"the cookie banner could not be accepted: {error}") from error

    def get(self, url: str) -> Page:
        """Navigate to `url`; return the server's HTML and what the listing says about itself."""
        logger.debug("GET %s", url)
        try:
            response = self._tab.goto(url, wait_until="load", timeout=config.NAVIGATION_TIMEOUT_MS)
            if response is None:
                raise PageRejected("navigation produced no response")
            body = response.body()
            # A challenge or error page has no product tiles: for the caller to judge.
            try:
                self._tab.wait_for_selector(
                    '[data-testid="result-item"]',
                    state="attached",
                    timeout=config.ELEMENT_TIMEOUT_MS,
                )
                numbers = self._tab.evaluate(_LISTING_JS)
            except PlaywrightError as error:
                if _is_closed(error):
                    raise
                numbers = {"current": None, "last": None, "total": None}
            logger.debug(
                "%s: HTTP %s, %d bytes, listing %s", url, response.status, len(body), numbers
            )
            return Page(
                response.status, body, numbers["current"], numbers["last"], numbers["total"]
            )
        except PlaywrightError as error:
            if _is_closed(error):  # retrying cannot help: nobody is there
                raise BrowserError("Chrome was closed during the run") from error
            raise PageRejected(f"navigation failed: {error}") from error


def _is_closed(error: PlaywrightError) -> bool:
    """True when Playwright says the page, context or browser is gone."""
    return "has been closed" in str(error)


def _the_new_id(ids: set[int], known: set[int], what: str) -> int:
    """The one filter id a click added to the address."""
    added = ids - known
    if len(added) != 1 or not known <= ids:
        raise PageRejected(f"clicking {what} changed the address's ids from {known} to {ids}")
    return next(iter(added))


def _close(target) -> None:
    """Close a tab or context; it may already be gone if Chrome was closed by hand."""
    try:
        target.close()
    except PlaywrightError as error:
        logger.debug("closing failed, probably already closed: %s", error)


@contextmanager
def open_chrome(
    *,
    chrome: str | None = None,
    headless: bool = False,
    cdp_url: str | None = None,
    profile_dir: Path = config.PROFILE_DIR,
) -> Iterator[ChromeFetcher]:
    """Start (or attach to) Chrome and yield a fetcher; Chrome is closed on exit.

    By default Chrome is launched with a dedicated profile in `profile_dir`, visible, so the
    cookies Akamai hands out are kept between runs. With `cdp_url` the script attaches to a
    Chrome you started yourself (chrome --remote-debugging-port=9222 --user-data-dir=...) and
    leaves it running.
    """
    try:
        with sync_playwright() as playwright:
            if cdp_url:
                logger.info("attaching to Chrome at %s", cdp_url)
                browser = playwright.chromium.connect_over_cdp(cdp_url)
                context = browser.contexts[0] if browser.contexts else browser.new_context()
                tab = context.new_page()
                try:
                    yield ChromeFetcher(tab)
                finally:
                    _close(tab)
                return
            profile_dir.mkdir(parents=True, exist_ok=True)
            logger.info("launching Chrome (headless=%s, profile %s)", headless, profile_dir)
            context = playwright.chromium.launch_persistent_context(
                str(profile_dir),
                executable_path=find_chrome(chrome),
                headless=headless,
                locale="it-IT",
                timezone_id="Europe/Rome",
                ignore_default_args=["--enable-automation"],
                args=["--disable-blink-features=AutomationControlled"],
            )
            try:
                yield ChromeFetcher(context.pages[0] if context.pages else context.new_page())
            finally:
                _close(context)
    except PlaywrightError as error:
        logger.debug("Chrome could not be started or reached", exc_info=True)
        raise BrowserError(f"could not start or reach Chrome: {error}") from error

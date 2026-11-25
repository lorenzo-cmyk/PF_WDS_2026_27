"""
`discover`: find the devices announced in a year range -> data/phones.tsv.

Reads gsmarena.com's brand index, then every page of each brand's listing (50 devices a
page, newest first; BrandReader explains the unlinked last page and --heuristic). A brand's
pages are taken in one pass (a listing shifts by one slot whenever a phone is announced).
Each device's type comes from the listing blurb ("... Android smartphone. Announced Oct
2026. ..."); some watches are described as phones, so names with Watch/Band, and
plain-"phone" devices on the brand's smartwatch filter, count as watches. Devices
announced in the year range go into phones.tsv (rumored, undated ones are skipped).
Tablets and watches are listed but never fetched.

`--new` only tops phones.tsv up (see discover_new): it reads the first pages of each brand
and adds what is new, instead of reading every page again.

This is the minimal parse the filters need; parsers/listings.py parses the same saved pages
fully and checks that it agrees with phones.tsv.
"""

from __future__ import annotations

import logging
import re
import sys
from dataclasses import dataclass
from html import unescape

from .checks import is_listing_page, norm_brand, valid_slug
from .config import BASE, DATA, LISTINGS_DIR, PHONES_TSV
from .errors import Offline, Unavailable
from .net import Net
from .store import read_tsv, write_atomic, write_meta, write_tsv
from .util import iso, sha256, text, utcnow

logger = logging.getLogger(__name__)

PAGE_SIZE = 50  # devices on a listing page


def brands_from_index(html: str) -> list[dict]:
    """Return the brands of makers.php3, sorted by name, with their device count.

    Each brand is {brand, id, name, url, devices}; `devices` ("N devices") is None if the
    count is only in the menu. Brands are keyed by id: the same brand can be linked under
    two spellings (ulefone-phones-124 in the table, ulefone_-phones-124 in the menu)."""
    brands: dict[str, dict] = {}
    pattern = r'<a href="?([^"\s>]+-phones-(\d+)\.php)"?>([^<]+)(?:<br><span>(\d+) devices)?'
    for m in re.finditer(pattern, html):
        href, bid, name, count = m.groups()
        b = brands.setdefault(
            bid,
            {
                "brand": href.split("-phones-")[0],
                "id": bid,
                "name": unescape(name).strip(),
                "url": href,
                "devices": None,
            },
        )
        if count and b["devices"] is None:
            b["devices"] = int(count)
    return sorted(brands.values(), key=lambda b: b["name"].lower())


def classify(blurb: str, name: str = "") -> tuple[str, str]:
    """Return ('phone'|'tablet'|'watch', device word) from a blurb's first sentence.

    'Realme C01 Android smartphone.' -> ('phone', 'smartphone'),
    'Nokia 110 4G (2024) phone.' -> ('phone', 'phone'). Some watches are described as
    phones ('Huawei Watch Fit 4 phone.'), so a device named "... Watch ..." or
    "... Band ..." is a watch whatever the blurb says. (parsers/listings.py classifies the
    same way and checks that it agrees with phones.tsv.)"""
    first = blurb.split(". Announced")[0].split(". ")[0].strip().rstrip(".")
    word = (first.split() or [""])[-1]  # name first, device word last
    if "tablet" in word.lower():
        return "tablet", word
    if "watch" in word.lower() or re.search(r"\b(watch|band)\b", name, re.I):
        return "watch", "watch"
    return "phone", word


def phones_from_listing(html: str) -> tuple[list[dict], int]:
    """Return every device on one listing page, and the highest page the page bar links to.

    Each device is {slug, kind, type, year, announced}; `year` is None and `announced` ''
    for 'Not announced yet' rumors."""
    phones = []
    for m in re.finditer(
        r'<li><a href="([^"]+?)\.php">(<img[^>]*>)<strong><span>(.*?)</span>', html, re.S
    ):
        slug, img, name = m.groups()
        slug = unescape(slug)
        if not valid_slug(slug):
            logger.warning("    skipping unexpected listing link: %r", slug)
            continue
        name = unescape(re.sub(r"<[^>]+>", " ", name)).strip()
        t = re.search(r'title="([^"]*)"', img)
        blurb = unescape(t.group(1)) if t else ""
        # "Announced Oct 2026." / "Announced Q4 2001." / "Announced  2000." / "Not announced yet."
        ann = re.search(r"Announced\s+(?:([A-Z][a-z]{2}|Q[1-4]|[1-4]Q)\s+)?(\d{4})", blurb)
        kind, type_words = classify(blurb, name)
        phones.append(
            {
                "slug": slug,
                "kind": kind,
                "type": type_words,
                "year": int(ann.group(2)) if ann else None,
                "announced": f"{ann.group(2)} {ann.group(1) or ''}".strip() if ann else "",
            }
        )
    nav = re.search(r'class="nav-pages">(.*?)</div>', html, re.S)
    pages = [int(p) for p in re.findall(r"-p(\d+)\.php", nav.group(1))] if nav else []
    return phones, max(pages, default=1)


@dataclass(frozen=True)
class Scope:
    """What `discover` looks for: devices announced from `first_year` to `last_year`
    (inclusive), reading every listing page or, with `heuristic`, fewer."""

    first_year: int
    last_year: int
    heuristic: bool = False


def slugs_of(html: str) -> list[str]:
    """Return the slugs of the devices on a listing page, in order. Two versions of a page
    list the same devices when these are equal; the rest of the page (the visitor's country,
    cache-busting numbers, ...) changes with every request and says nothing."""
    return [p["slug"] for p in phones_from_listing(html)[0]]


def in_year_range(phones: list[dict], scope: Scope) -> list[dict]:
    """Return the devices announced in the scope's years.

    "Not announced yet" rumors (no date) are skipped: many are years old and never
    launched."""
    return [
        p
        for p in phones
        if p["year"] is not None and scope.first_year <= p["year"] <= scope.last_year
    ]


def page_path(brand: dict, page: int) -> str:
    """Return the URL path of a brand's listing page."""
    if page == 1:
        return brand["url"]
    return f'{brand["brand"]}-phones-f-{brand["id"]}-0-p{page}.php'


def listing(net: Net, path: str, name: str, refresh: bool) -> str:
    """Return a listing page as text: data/listings/<name>.html, or downloaded and saved.

    `refresh` downloads it even if saved. Raises Unavailable if gsmarena returns something
    else than a listing page."""
    f = LISTINGS_DIR / f"{name}.html"
    if f.exists() and not refresh:
        return text(f.read_bytes())
    url = BASE + path
    data = net.live(url, is_listing_page)
    if not is_listing_page(text(data)):
        raise Unavailable(f"{url}: unexpected page")
    write_atomic(f, data)
    write_meta(
        f.with_suffix(".json"),
        {"url": url, "source": "live", "downloaded_at": iso(utcnow()), "sha256": sha256(data)},
    )
    return text(data)


def smartwatch_slugs(net: Net, brand: dict, refresh: bool) -> set[str] | None:
    """Return the slugs on the brand's own "Show only the smartwatches" filter (all its
    pages); None if that page is not available offline."""
    slugs, path, n = set(), f'{brand["brand"]}-phones-f-{brand["id"]}-20.php', 1
    while path:
        try:
            html = listing(net, path, f'{brand["brand"]}-watches-p{n}', refresh)
        except Offline:
            return None
        slugs |= {p["slug"] for p in phones_from_listing(html)[0]}
        nxt = re.search(r'href="([^"]+)" class="prevnextbutton" title="Next page"', html)
        path, n = (nxt.group(1), n + 1) if nxt else (None, n)
    return slugs


def mark_smartwatches(net: Net, brand: dict, devices: list[dict], refresh: bool) -> bool:
    """Turn plain "phone" devices found on the brand's smartwatch filter into watches.

    A plain "phone" blurb can hide a watch (e.g. Xiaomi Black Shark GS3). Returns False if
    the filter page is not available offline."""
    watches = smartwatch_slugs(net, brand, refresh)
    for p in devices:
        if watches and p["kind"] == "phone" and p["slug"] in watches:
            p["kind"], p["type"] = "watch", "watch"
    return watches is not None


class BrandReader:
    """Reads one brand's listing pages.

    The page bar rounds the page count down: a brand with 1,472 devices links 29 pages
    and leaves the 30th (22 devices) unlinked. So the count is taken from the brand
    index too. With the scope's `heuristic`, paging stops once a page has nothing in range and
    something older (plus a safety page), then the tail is read backwards, because the
    last page collects stragglers out of date order.

    Raises Offline from the constructor if page 1 is not saved (--offline); run() reports
    a later page that is not saved instead.
    """

    def __init__(self, net: Net, brand: dict, scope: Scope, refresh: bool):
        """Read page 1 of `brand` (an entry of brands_from_index) for `scope`; `refresh`
        downloads the pages even if saved."""
        self.html = lambda page: listing(
            net, page_path(brand, page), f'{brand["brand"]}-p{page}', refresh
        )
        self.scope = scope
        self.seen, self.linked = phones_from_listing(self.html(1))
        self.pages = max(self.linked, -(-(brand["devices"] or 0) // PAGE_SIZE))
        self.page, self.tail = 1, self.pages

    def _read(self, page: int) -> list[dict] | None:
        """Return the devices on `page`; None if it is an unlinked page that doesn't exist."""
        try:
            return phones_from_listing(self.html(page))[0]
        except Unavailable:
            if page > self.linked:
                return None
            raise

    def _forward(self) -> int:
        """Read pages from the first on; return the last page read (the head)."""
        misses, phones = 0, self.seen  # page 1, read by __init__
        while True:
            in_range = in_year_range(phones, self.scope)
            older = any(p["year"] and p["year"] < self.scope.first_year for p in phones)
            misses = misses + 1 if (not in_range and older) else 0
            if (self.scope.heuristic and misses == 2) or self.page == self.pages:
                return self.page  # stop page + safety page, or the end
            self.page += 1
            phones = self._read(self.page)
            if phones is None:  # the index total was off: no such page
                self.pages = self.page = self.page - 1
                return self.page
            self.seen += phones

    def _backward(self, head: int) -> None:
        """With --heuristic, read the tail backwards until a page has nothing in range."""
        self.tail = self.pages
        while self.scope.heuristic and self.tail > head:
            phones = self._read(self.tail)
            if phones is not None:
                self.seen += phones
                if not in_year_range(phones, self.scope):
                    break
            self.tail -= 1

    def run(self) -> tuple[list[dict], str, str | None]:
        """Read the brand; return (every device on the pages read, a note saying which
        pages, the URL of the first page that was not saved with --offline, if any)."""
        missing, head = None, None
        try:
            head = self._forward()
            self._backward(head)
        except Offline as e:
            missing = str(e.args[0])
            if head is None:  # failed while paging forward: no tail read
                head, self.tail = self.page - 1, self.pages + 1
            else:  # failed in the tail: tail..pages not read
                self.tail += 1
        note = f"{head} of {self.pages}"
        if self.scope.heuristic and head < self.tail <= self.pages:
            note += f", tail p{self.tail}-p{self.pages}"
        if self.pages > self.linked:
            note += f" (p{self.linked + 1}-p{self.pages} not linked by gsmarena)"
        return list({p["slug"]: p for p in self.seen}.values()), note, missing


def discover_brand(
    net: Net, brand: dict, args, rows: dict[str, dict], issues: dict[str, list[str]]
) -> dict[str, dict]:
    """Read one brand and replace its rows in phones.tsv; return the updated rows.

    `args` carries from_year, to_year, heuristic and refresh. Problems are appended to
    `issues` ('incomplete': needs the network; 'short': fewer devices than the index says).
    """
    # A brand's pages are only reused from disk if the whole brand finished in one pass
    # (marker file); otherwise all of them are downloaded again, together.
    marker = LISTINGS_DIR / f'{brand["brand"]}.done'
    refresh = (args.refresh or not marker.exists()) and not net.offline
    if refresh:  # dropped first: an interrupted refresh must not mix old and new
        marker.unlink(missing_ok=True)
    scope = Scope(args.from_year, args.to_year, args.heuristic)
    try:
        devices, note, missing = BrandReader(net, brand, scope, refresh).run()
    except Offline as e:  # not even page 1 is saved
        issues["incomplete"].append(f'{brand["name"]}: {e.args[0]}')
        logger.warning("  %s: skipped, page 1 not saved locally", brand["name"])
        return rows
    if missing:
        # Keep the marker: once online, only the missing page needs downloading (pages
        # read after the others can only repeat a device, never miss one).
        issues["incomplete"].append(f'{brand["name"]}: {missing}')
        note += f"; INCOMPLETE, not saved locally: {missing}"
    kept = in_year_range(devices, scope)
    # Only in-range plain-"phone" devices trigger the smartwatch filter request; older
    # plain-"phone" devices are feature phones (checked by hand).
    if any(p["kind"] == "phone" and p["type"] == "phone" for p in kept):
        if not mark_smartwatches(net, brand, devices, refresh):
            issues["incomplete"].append(f'{brand["name"]}: smartwatch filter page missing offline')
    # Read in full, the brand's rows are replaced, so devices that left the listing or the
    # year range don't linger. With a page missing (offline), the devices on it were not seen,
    # not removed: the brand's rows are only added to.
    if not missing:
        rows = {k: v for k, v in rows.items() if v["brand"] != brand["brand"]}
    rows.update({p["slug"]: {**p, "brand": brand["brand"]} for p in kept})
    write_tsv(rows, PHONES_TSV)
    if not missing and refresh:  # all of the brand's pages were downloaded in this pass
        write_atomic(marker, f"{iso(utcnow())}\tpages read: {note}\n".encode())
    if not missing and not scope.heuristic and brand["devices"] not in (None, len(devices)):
        issues["short"].append(f'{brand["name"]} {len(devices)}/{brand["devices"]}')
    counts = {k: sum(p["kind"] == k for p in kept) for k in ("phone", "tablet", "watch")}
    logger.info(
        "  %s: %d phones, %d tablets, %d watches in range; %d devices read; pages read: %s",
        brand["name"],
        counts["phone"],
        counts["tablet"],
        counts["watch"],
        len(devices),
        note,
    )
    return rows


def read_new_pages(
    net: Net, brand: dict, scope: Scope, rows: dict[str, dict]
) -> tuple[list[dict], bool, tuple[int, int]]:
    """Download a brand's first listing pages, for `discover --new`.

    Page 1, then the next pages while the page just read still holds devices in the scope
    that are not in `rows`. Returns (every device read, whether the devices listed on a saved
    page changed, (pages read, pages the brand has))."""
    seen: list[dict] = []
    changed, page, pages, linked = False, 1, 1, 1
    while page <= pages:
        name = f'{brand["brand"]}-p{page}'
        saved = LISTINGS_DIR / f"{name}.html"
        before = text(saved.read_bytes()) if saved.exists() else None
        try:
            html = listing(net, page_path(brand, page), name, True)
        except Unavailable:
            if page > linked:  # an unlinked page that doesn't exist
                break
            raise
        changed |= before is None or slugs_of(before) != slugs_of(html)
        if changed:  # at once: a failure further down must not leave a mix marked as complete
            (LISTINGS_DIR / f'{brand["brand"]}.done').unlink(missing_ok=True)
        phones, bar_max = phones_from_listing(html)
        if page == 1:
            linked = bar_max
            pages = max(bar_max, -(-(brand["devices"] or 0) // PAGE_SIZE))
        seen += phones
        if all(p["slug"] in rows for p in in_year_range(phones, scope)):
            break  # nothing new on this page, so nothing further down
        page += 1
    return seen, changed, (min(page, pages), pages)


def discover_new(
    net: Net, brand: dict, scope: Scope, rows: dict[str, dict], issues: dict[str, list[str]]
) -> dict[str, dict]:
    """Top up phones.tsv with the brand's new devices (`discover --new`); return the rows.

    New devices are added (see read_new_pages for which pages are read); existing rows are
    left untouched, nothing is replaced or removed. This relies on new devices appearing on
    the first pages: a device that gsmarena lists late, with an old announcement, can be
    missed (a full `--refresh` finds it).

    A page whose list of devices changed (not just its boilerplate, see slugs_of) makes the
    brand's saved pages a mix of old and new ones, so its `.done` marker is removed as soon as
    it happens (a plain `discover` then reads the brand again in full) and the brand is added
    to issues['mixed']."""
    seen, changed, (read, pages) = read_new_pages(net, brand, scope, rows)
    new = [p for p in in_year_range(seen, scope) if p["slug"] not in rows]
    new = list({p["slug"]: p for p in new}.values())
    if any(p["kind"] == "phone" and p["type"] == "phone" for p in new):
        mark_smartwatches(net, brand, new, True)  # a plain "phone" blurb can hide a watch
    if new:
        rows = {**rows, **{p["slug"]: {**p, "brand": brand["brand"]} for p in new}}
        write_tsv(rows, PHONES_TSV)
    if changed:
        issues["mixed"].append(brand["name"])
    counts = {k: sum(p["kind"] == k for p in new) for k in ("phone", "tablet", "watch")}
    logger.info(
        "  %s: %d new phones, %d tablets, %d watches; pages read: %d of %d",
        brand["name"],
        counts["phone"],
        counts["tablet"],
        counts["watch"],
        read,
        pages,
    )
    return rows


def report_issues(issues: dict[str, list[str]]) -> None:
    """Print what `discover` ran into; raise Unavailable (exit status 1) if some brands
    could not be read at all, so that the run is repeated (the brands done are kept)."""
    if issues["short"]:
        logger.warning(
            "devices read differ from the brand index count: %s", ", ".join(issues["short"])
        )
    if issues["mixed"]:
        logger.warning(
            "listing pages changed for %d brand(s), so the saved pages are "
            "a mix of old and new: run `discover --refresh` once more before the parsers "
            "(parsers.listings reads those pages): %s",
            len(issues["mixed"]),
            ", ".join(issues["mixed"]),
        )
    if issues["incomplete"]:
        logger.warning("%d item(s) need the network:", len(issues["incomplete"]))
        for i in issues["incomplete"]:
            logger.warning("  %s", i)
    if issues["failed"]:
        raise Unavailable(
            f"{len(issues['failed'])} brand(s) could not be read, run it again: "
            + ", ".join(issues["failed"])
        )


def cmd_discover(net: Net, args) -> None:
    """Run `discover`: find the devices announced in the year range -> data/phones.tsv."""
    if args.new and (args.refresh or args.heuristic or net.offline):
        sys.exit("--new needs the network and can't be combined with --refresh or --heuristic.")
    brands = brands_from_index(
        listing(net, "makers.php3", "makers", (args.refresh or args.new) and not net.offline)
    )
    if args.brand:
        want = {norm_brand(b) for b in args.brand}
        brands = [
            b for b in brands if norm_brand(b["brand"]) in want or norm_brand(b["name"]) in want
        ]
        if not brands:
            sys.exit(f"no such brand(s): {' '.join(args.brand)}")
    rows = read_tsv(PHONES_TSV)
    mode = "all pages"
    if args.heuristic:
        mode = "heuristic (stop early by announcement year)"
    if args.new:
        mode = "new devices only (first pages of each brand, added to phones.tsv)"
    logger.info(
        "%d brand(s), mode: %s; keeping devices announced "
        "%s-%s (rumored, not-yet-announced devices are skipped)",
        len(brands),
        mode,
        args.from_year,
        args.to_year,
    )
    issues: dict[str, list[str]] = {"incomplete": [], "short": [], "mixed": [], "failed": []}
    scope = Scope(args.from_year, args.to_year)
    for b in brands:
        try:
            if args.new:
                rows = discover_new(net, b, scope, rows, issues)
            else:
                rows = discover_brand(net, b, args, rows, issues)
        except Unavailable as e:  # one brand's page failing must not stop the others
            issues["failed"].append(b["name"])
            logger.error("  %s: FAILED (%s)", b["name"], e)
    phones = sum(r["kind"] == "phone" for r in rows.values())
    logger.info(
        "%s: %d devices in range, %d phones", PHONES_TSV.relative_to(DATA.parent), len(rows), phones
    )
    report_issues(issues)

"""Where things live and how the idealo.it notebook catalogue is addressed."""

from ..common.paths import DATA_DIR

PROFILE_DIR = DATA_DIR / "chrome-profile"  # Chrome's user data dir, kept between runs

SITE = "https://www.idealo.it"
CATEGORY_ID = 3751
CATEGORY_SLUG = "notebook"
# Page n >= 2 is /cat/<id><F...>I16-<PAGE_STEP * (n - 1)><options>/<slug>.html (checked against
# the page's own pagination: the fetcher refuses a page whose current number is not n).
PAGE_STEP = 15
TILES_PER_PAGE = 36
# A listing is served up to page 14 only: anything deeper is answered with page 1, whatever the
# pagination bar or the announced count suggest.
MAX_PAGES = 14
# Page 1 of a listing sometimes carries one sponsored tile ("Sponsorizzato"): an advert for one
# shop's offer, not a product, in one of its 36 places (seen on one load of the unfiltered
# listing, not on another; pages 2-14 never had one). The capacity assumes it is there.
SPONSORED_TILES = 1
# One slice therefore holds at most this many products.
SLICE_CAPACITY = TILES_PER_PAGE * MAX_PAGES - SPONSORED_TILES

# The notebooks to keep: the "Introduzione sul mercato" years of the Notebookcheck datasheets.
YEARS = (2023, 2024, 2025, 2026)
YEAR_FILTER = "Introduzione sul mercato"
BRAND_FILTER = "Produttore"
DISCOVERY_PAUSE = 2.0  # seconds between two page loads while the filter ids are collected

DELAY_SECONDS = 4.0  # pause between two pages; the actual pause is DELAY..DELAY * JITTER
DELAY_JITTER = 1.5
RETRY_WAITS = (15, 45, 120)  # seconds waited before each retry of an invalid page

CHROME_COMMANDS = ("google-chrome-stable", "google-chrome", "chromium", "chromium-browser")
NAVIGATION_TIMEOUT_MS = 45_000
ELEMENT_TIMEOUT_MS = 15_000  # how long to wait for a page element (product tiles, a switch)
COOKIE_BANNER_TIMEOUT_MS = 10_000

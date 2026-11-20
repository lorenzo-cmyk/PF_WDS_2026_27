# Prices

Part of the `gsmarena-datasheets` repository, next to `Datasheets/` and `Phone-Finder/`. A snapshot
of the **raw HTML** of the idealo.it smartphone catalogue
(<https://www.idealo.it/cat/19116/cellulari-e-smartphone.html>), one file per listing page.
There is no parsing yet: pages are kept byte-for-byte as the server sent them, so parsing can be
written and redone offline.

```
Prices/
  src/scraper/
    __main__.py     the entry point: uv run python -m src.scraper COMMAND
    cli.py          arguments, wiring, exit statuses, `status`
    fetch.py        the loop: prepare the session, plan, every slice, every page, resume, retries
    plan.py         which slices the catalogue is read in (brands, split by year when too big)
    browser.py      Chrome through Playwright (the only module that imports it)
    catalog.py      page addresses, filter selections, checks that need no HTML parser
    store.py        a slice folder (page files + manifest.json) and the plan, atomic writes
    config.py       paths, category, years, delays
    errors.py       the exceptions that end a run
  tests/            pytest suite (offline: a fake site, synthetic pages)
  data/             the snapshots and the Chrome profile (not in git)
```

Managed with [uv](https://docs.astral.sh/uv/) (`pyproject.toml`, `uv.lock`; Python 3.10+), started as a
module from `Prices/`. It needs Google Chrome (or Chromium) installed: Playwright drives that
browser, so there is nothing to `playwright install`.

## Fetch

```sh
uv run python -m src.scraper fetch              # the catalogue -> data/snapshots/YYYY-MM-DD/
uv run python -m src.scraper status             # slices done / to fetch / cut off
```

A Chrome window opens and **must stay open** (closing it stops the run with an error; run the
command again to resume). What a run does:

1. loads the first page, **accepts the cookie banner**, and turns **"Mostra prodotti usati" off**.
   idealo puts every filter in the address (`/cat/19116oE2oJ0/…`), and the script reads the
   suffix back from the page it landed on instead of hard-coding it;
2. **plans the slices** (see below) the first time, clicking the filter options to learn their ids
   (~9 minutes for the ~90 brands; written to `plan.json`, so reruns skip it);
3. saves every page of every slice. Each page is refused unless the pagination says it is page
   *n* **and** its HTML says used products are off. A refused page (a challenge, a 403, a timeout)
   is retried after 15, 45 and 120 s, then the run stops with exit status 2. Requests are
   spaced 4–6 s apart.

A snapshot is named after the day, so a new day is a new snapshot (prices change, history is the
point) and rerunning on the same day resumes. A page already saved is not fetched again unless
`--refresh`. A slice made with other filters is refused rather than mixed (`--refresh` replaces
it). Layout of a snapshot:

```
data/snapshots/2026-11-20/
  plan.json                 the slices and the options suffix
  samsung-1860041-2025/     one folder per slice: page-0001.html ... and its manifest.json
```

A slice's `manifest.json` records the filter ids it was fetched with, the product count the site
announced, whether the site confirmed where the listing ends (`ended`), and per page the address,
size, SHA-256, number of product tiles and fetch time.

How many pages a slice has is decided by the larger of what the pagination bar shows and what the
announced count takes (`ceil(products / 36)`): a two-page listing shows "1" only in its bar. A
page that comes back as page 1 is the end of the listing; where the count says there should be
more, it is asked again after 15, 45 and 120 s and only then believed (with a warning).
`status` uses the same rule, so a slice with missing pages is never reported complete.

| Option | What |
|---|---|
| `--snapshot NAME` | another snapshot than today's |
| `--only KEYS` | only the slices whose key starts with one of these (`apple,xiaomi-3063404-2025`) |
| `--refresh` | download saved pages again |
| `--max-pages N` | stop each slice after page N (for trying) |
| `--delay SECONDS` | pause between requests (default 4, randomised up to ×1.5) |
| `--chrome PATH` | Chrome executable (or `CHROME_PATH`); default: the first of `google-chrome-stable`, `google-chrome`, `chromium`, `chromium-browser` on `PATH` |
| `--cdp-url URL` | attach to a Chrome you started (`--remote-debugging-port`) instead of launching one |
| `--headless` | no window — **idealo answers 403**, kept for other sites/tests only |

## Slices: the 14-page limit

One listing is **14 pages × 36 tiles = 504 products at most**. The category says "3.376 prodotti"
and its pagination bar ends at "112", but any page from 15 on is answered with page 1 (checked
with and without filters); the scraper reads that as the end of the listing, not as a failure.
So the catalogue is read in slices that each fit:

- **Years.** Only the phones introduced in 2023–2026 (the "Introduzione sul mercato" filter), the
  years of the datasheets snapshot, are wanted: 3,440 products.
- **Brands.** One slice per brand ("Produttore") with the four years selected. A brand announcing
  more than 504 products (Samsung, Xiaomi) is split further, one slice per year.
- **Checks.** A slice whose announced count still exceeds 504 is logged and listed by `status` as
  *cut off*: its end is missing. The plan also records the product count of the whole 2023–2026
  catalogue (3,434 at the time of writing, all of them in a brand slice), and both the plan step
  and `status` say how many products fall in no slice.

## Why a real browser

idealo.it is behind Akamai: `curl` gets a 403, and so does a *headless* Chrome. A visible Chrome
with a persistent profile (`data/chrome-profile/`, so the cookies it is given are kept between
runs) passes; the very first request of an empty profile is often answered with a challenge page,
which the retry takes care of. The page saved is the server's response body, not the DOM after
the scripts ran: the 36 product tiles are already in it.

## Tests

```sh
uv run pytest --cov     # offline; browser.py is excluded: it needs a real Chrome
uv run pylint src tests
uv run black --check src tests
```

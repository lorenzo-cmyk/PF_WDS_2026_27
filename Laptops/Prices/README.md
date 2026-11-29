# Prices

Part of the `notebookcheck-datasheets` repository. A snapshot of the **raw HTML** of the idealo.it
notebook catalogue (<https://www.idealo.it/cat/3751/notebook.html>), one file per listing page.
Pages are kept byte-for-byte as the server sent them, so parsing can be redone offline: the
parsers read the saved pages into typed JSON Lines and never touch them.

This is the notebook version of the `Prices/` subproject of `gsmarena-datasheets` (smartphones):
the scraper, the store, the plan and the product/page/slice parsers are the same code, with the
category changed; the description parser is new (notebooks have a labelled list of specs), and
sponsored tiles are handled (see below). There is no matching stage yet.

```
Prices/
  src/scraper/
    __main__.py     the entry point: uv run python -m src.scraper COMMAND
    cli.py          arguments, wiring, exit statuses, `status`
    fetch.py        the loop: prepare the session, plan, every slice, every page, resume, retries
    plan.py         which slices the catalogue is read in (brands, split by year when too big)
    browser.py      Chrome through Playwright (the only module that imports it)
    catalog.py      page addresses, filter selections, checks that need no HTML parser
    store.py        a slice folder (page files + manifest.json) and the plan
    config.py       category, years, delays, Chrome
    errors.py       the exceptions that end a run
  src/parsers/
    products.py     parses a snapshot -> data/parsed/<date>/{slices,pages,products}.jsonl
    tiles.py        one product tile of a page -> its fields; tells the sponsored tile
    specs.py        the description under the title ("Notebook AI, 16 Pollici, WUXGA, ...") <-> fields
    models.py       Pydantic models of the three documents (the JSON Schemas come from them)
    text.py         Italian numbers, whitespace
  src/common/       what the stages share
    paths.py        where the files are
    files.py        writing files all or nothing, the newest snapshot folder, JSON Lines
    documents.py    pruning, validating with the model, reporting
    logs.py         the logging setup the command lines call (stderr, once)
    errors.py       InputError: a missing input, turned into an exit by the command lines
    base_models.py  shared base model and field types
  src/schemas.py    writes schema/ from every model (--check: fail if out of date)
  schema/           JSON Schemas of every output document (generated)
  tests/            pytest suite (offline: a fake site, synthetic pages)
  data/             the snapshots and the Chrome profile (not in git)
```

Managed with [uv](https://docs.astral.sh/uv/) (`pyproject.toml`, `uv.lock`; Python 3.10+), started as
a module from `Prices/`. It needs Google Chrome (or Chromium) installed: Playwright drives that
browser, so there is nothing to `playwright install`.

## Fetch

```sh
uv run python -m src.scraper fetch              # the catalogue -> data/snapshots/YYYY-MM-DD/
uv run python -m src.scraper status             # slices done / to fetch / cut off
```

A Chrome window opens and **must stay open** (closing it stops the run with an error; run the
command again to resume). What a run does:

1. loads the first page, **accepts the cookie banner**, and turns **"Mostra prodotti usati" off**.
   idealo puts every filter in the address (`/cat/3751oE2oJ0/…`), and the script reads the
   suffix back from the page it landed on instead of hard-coding it. The very first request of
   an empty Chrome profile is often answered with a challenge page; the run waits 15 s and tries
   again;
2. **plans the slices** (see below) the first time, clicking the filter options to learn their ids
   (one page load per brand, ~30 brands; written to `plan.json`, so reruns skip it);
3. saves every page of every slice. Each page is refused unless the pagination says it is page
   *n* **and** its HTML says used products are off. A refused page (a challenge, a 403, a timeout)
   is retried after 15, 45 and 120 s, then the run stops with exit status 2. Requests are
   spaced 4–6 s apart.

A snapshot is named after the day, so a new day is a new snapshot (prices change, history is the
point) and rerunning on the same day resumes. A page already saved is not fetched again unless
`--refresh`. A slice made with other filters is refused rather than mixed (`--refresh` replaces
it). Layout of a snapshot:

```
data/snapshots/2026-11-29/
  plan.json                 the slices and the options suffix
  apple-1701234/            one folder per slice: page-0001.html ... and its manifest.json
```

A slice's `manifest.json` records the filter ids it was fetched with, the product count the site
announced, whether the site confirmed where the listing ends (`ended`), and per page the address,
size, SHA-256, number of tiles (sponsored ones included) and fetch time.

How many pages a slice has is decided by the larger of what the pagination bar shows and what the
announced count takes (`ceil(products / 36)`). A page that comes back as page 1 is the end of the
listing; where the count says there should be more, it is asked again after 15, 45 and 120 s and
only then believed (with a warning). `status` uses the same rule, so a slice with missing pages is
never reported complete.

| Option | What |
|---|---|
| `--snapshot NAME` | another snapshot than today's |
| `--only KEYS` | only the slices whose key starts with one of these (`apple,lenovo-1234-2025`) |
| `--refresh` | download saved pages again |
| `--max-pages N` | stop each slice after page N (for trying) |
| `--delay SECONDS` | pause between requests (default 4, randomised up to ×1.5) |
| `--chrome PATH` | Chrome executable (or `CHROME_PATH`); default: the first of `google-chrome-stable`, `google-chrome`, `chromium`, `chromium-browser` on `PATH` |
| `--cdp-url URL` | attach to a Chrome you started (`--remote-debugging-port`) instead of launching one |
| `--headless` | no window — idealo answers 403, kept for other sites/tests only |

## Uploading the data

`data/` (git ignores it) is kept in an S3 bucket with rclone, under
`notebookcheck-datasheets/Prices/data`: every snapshot (the raw pages) and its parsed files. The
Chrome profile stays local. `sync` makes the bucket equal to the folder, so look at what it would
delete first with `--dry-run` (only the newest snapshot is kept, on disk and in the bucket: delete
an old one locally and the next sync removes it from the bucket too):

```sh
rclone sync data REMOTE:BUCKET/notebookcheck-datasheets/Prices/data --dry-run -v \
  --exclude "chrome-profile/**"
```

Then the same command without `--dry-run`, and `rclone check` with the same arguments (use
`--one-way`) to confirm that no file differs. Upload after the parsers have run, so that
`parsed/<snapshot>/` is complete. The 2026-11-29 snapshot is 146 files, 93 MiB.

## Slices: the 14-page limit

One listing is **14 pages × 36 tiles = 504 tiles at most**. The category says "6.451 prodotti"
and its pagination bar ends at "112", but any page from 15 on is answered with page 1 (checked:
page 14 is page 14, page 15 is page 1); the scraper reads that as the end of the listing, not as a
failure. So the catalogue is read in slices that each fit:

- **Years.** Only the notebooks introduced in 2023–2026 (the "Introduzione sul mercato" filter)
  are wanted: 3,080 products on 2026-11-29 (used products hidden).
- **Brands.** One slice per brand ("Produttore") with the four years selected: 30 brands on
  2026-11-29, which add up to exactly the 3,080 of the four years. A brand announcing more than
  the capacity is split further, one slice per year.
- **Capacity: 503, not 504.** Page 1 sometimes carries a sponsored tile that takes one of its 36
  places (see Parsers), so a slice fits when it announces at most 503 products.
- **Checks.** A slice whose announced count still exceeds the capacity (a brand-and-year that is
  too big) is logged and listed by `status` as *cut off*: its end is missing. A plan also records
  the product count of the whole 2023–2026 catalogue, and both the plan step and `status` say how
  many products fall in no slice. The parser compares what each slice holds with what it announced.

## Parsers

```sh
uv run python -m src.parsers.products                       # the latest snapshot
uv run python -m src.parsers.products --snapshot 2026-11-29
uv run python -m src.schemas --check                # schema/ is up to date?
```

Offline, from `data/snapshots/<date>/`, into `data/parsed/<date>/`:

| File | One document per | Holds |
|---|---|---|
| `products.jsonl` | product | id, name, url, brand, description and its typed `specs`, price, offers, rating, energy class, badges, image URLs, `occurrences` (slice, file, page, position), `warnings` |
| `pages.jsonl` | saved page | file, url, fetched_at, bytes, sha256, announced count, the product ids in page order, `sponsored` (when the page has a sponsored tile) |
| `slices.jsonl` | slice | key, brand, year (for slices split by year), announced count, pages, products |

The parse is meant to be lossless: every piece of a tile goes into a typed field, fields the tile
does not show are **omitted, never null**, and the description under the title is rebuilt from the
parsed fields and compared with the original, so what a parse could not place is a `warnings`
entry in the product (`specs.other` for items it did not recognize), never silent. Every document
is validated with the Pydantic models in `models.py` before anything is written: if one is invalid,
nothing is written.

**The description** is a list of items in a fixed order, any of which can be missing (a notebook
idealo knows little about has only a category, a size and a weight):

```
Notebook AI, 16 Pollici, WUXGA, Formato immagine 16:10, Frequenza d'aggiornamento 144 Hz,
Processore AMD Ryzen AI 7 350, RAM 32 GB, Dimensione SSD 1.000 GB, Scheda video NVIDIA GeForce
RTX 5070 Ti, Memoria video 12 GB, Windows 11 Home, 2,1 kg
```

becomes `category`, `display` (`inches`, `resolution`, `aspect_ratio`, `hz`), `processor`, `ram`,
`ssd` (or `hdd`, "Capacità hard-disk"), `graphics`, `video_memory` (or `video_memory_kind` for
"Memoria condivisa" / "Unified Memory"), `os`, `ai` ("Intelligenza artificiale integrata"),
`battery_hours` and `weight_kg`. Two items have no label and are told apart by what they look
like: the display resolution (`Full HD`, `WUXGA`, `Retina`, `3K`) and the operating system
(`Windows 11 Home`, `macOS Tahoe`, `Free DOS`, and `senza`, which idealo writes when there is
none and is kept as written). Processor, graphics and the rest are strings as idealo writes them,
not normalised: that is for the stage that matches them to Notebookcheck.

**Sponsored tiles.** Page 1 of a listing sometimes carries one tile marked "Sponsorizzato": the
advert of one shop's offer, with no product id, no description and no offer count (it was there
on some loads of the unfiltered listing and not on others; pages 2–14 never had one). It is not
a product, so it is counted (`sponsored` in the page's document) and not parsed, and the checks
account for it: tiles of a page = products + sponsored, and the products are the ids the page's
analytics data announces. A tile with a sponsored badge **and** a product id is kept as a product
with a warning.

A tile's `badges` are `bestseller` ('Più venduto'), `black_friday` (only a logo) and `discount`
(the '-14 %' label, with `discount_percent`). A product's `warnings` also report an element of the
tile that the parser does not read, so a change in idealo's markup shows up instead of being lost.

What the pages do not hold:

- **The pictures.** The tile has only the address on `cdn.idealo.com` (`image.url`, and `url_2x`
  from the srcset), so that is what is kept; nothing is downloaded.
- **`url` of some products.** A few tiles link through a POST form with a session token instead
  of a link; their `url` is absent (the id is always there).
- **Sellers, shipping, price history.** Only the lowest price and the number of offers: the rest
  is on each product's page, which is not fetched.
- **Brand and year** are those of the slice the tile was found in (the tile does not say).

Exit status: 0 if all is well, 1 if validation failed (nothing written) or a problem was reported
(files written): a page that no longer matches its manifest's sha256, a tile count that differs
from the manifest's or from the product ids the page announces, a slice whose products do not add
up to the count the site announced.

## What was checked against the real site (2026-11-29)

The offline suite uses synthetic pages. Against the live category, once, with the same
`ChromeFetcher` the `fetch` command uses: the first-request challenge and its retry, the cookie
banner, the used-products switch (`oE2oJ0`), two listing pages saved (1.2 MB each), the four year
filters, the 30 brand options (counts add up to the announced 3,080) and clicking one of them;
the 72 products of the two pages parse and validate with no warning and no unrecognized item.
**Not run:** the full fetch (discovery of every brand, all slices) and a parse of a whole
snapshot. Do that first, and look at which slices `status` calls cut off.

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

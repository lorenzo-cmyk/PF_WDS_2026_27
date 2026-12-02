# Prices

Part of the `gsmarena-datasheets` repository, next to `Datasheets/` and `Phone-Finder/`. A snapshot
of the **raw HTML** of the idealo.it smartphone catalogue
(<https://www.idealo.it/cat/19116/cellulari-e-smartphone.html>), one file per listing page.
Pages are kept byte-for-byte as the server sent them, so parsing can be redone offline: the
parsers read the saved pages into typed JSON Lines and never touch them.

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
    tiles.py        one product tile of a page -> its fields
    specs.py        the description under the title ("Smartphone 5G, 6,3 pollici, ...") <-> fields
    models.py       Pydantic models of the three documents (the JSON Schemas come from them)
    text.py         Italian numbers, whitespace
  src/common/       what the stages share (they depend on it, and on nothing of each other
                    but the parsers on the scraper's snapshot format)
    paths.py        where the files are
    files.py        writing files all or nothing, the newest snapshot folder, JSON Lines
    tables.py       the cells and the text of the CSV tables
    documents.py    pruning, validating with the model, reporting
    logs.py         the logging setup the command lines call (stderr, once)
    errors.py       InputError: a missing input, turned into an exit by the command lines
    base_models.py  shared base model and field types
  src/schemas.py    writes schema/ from every model (--check: fail if out of date)
  src/matching/
    cli.py          `uv run python -m src.matching`: match, apply overrides, validate, write
    match.py        decides per product: matched, ambiguous or unmatched
    score.py        a phone's fit to a product: the name, then the facts both sides give
    pool.py         the GSMArena side: Datasheets' parsed phones, reduced to what is compared
    variants.py     what idealo adds to a model's name (memory, colours), learned from idealo
    names.py        names as tokens; brand words stripped so that both sites meet
    overrides.py    reads overrides.tsv
    documents.py    what a match document says about a decision (idealo's and Amazon's share it)
    models.py       the match document (the JSON Schema comes from it)
  src/amazon/       the extra: Amazon.it listings scraped elsewhere (see "Amazon, an extra")
    products.py     the scraped catalogue -> data/extra/amazon/parsed/products.jsonl
    titles.py       a listing's title -> the phone's name, memory, display, battery
    makers.py       the maker of a listing in GSMArena's words ('POCO', 'Redmi' -> Xiaomi)
    matching.py     idealo's matcher on the listings -> matches.jsonl, matches.csv
    models.py       the two documents (the JSON Schemas come from it)
  overrides.tsv     matches decided by a person (in git)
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
data/snapshots/2026-11-23/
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

## Parsers

```sh
uv run python -m src.parsers.products                       # the latest snapshot
uv run python -m src.parsers.products --snapshot 2026-11-23
uv run python -m src.schemas --check                # schema/ is up to date?
```

Offline, from `data/snapshots/<date>/`, into `data/parsed/<date>/`:

| File | One document per | Holds |
|---|---|---|
| `products.jsonl` | product | id, name, url, brand, description and its typed `specs`, price, offers, rating, energy class, badges, image URLs, `occurrences` (slice, file, page, position), `warnings` |
| `pages.jsonl` | saved page | file, url, fetched_at, bytes, sha256, announced count, the product ids in page order |
| `slices.jsonl` | slice | key, brand, year (for slices split by year), announced count, pages, products |

The parse is meant to be lossless, as in `Datasheets/`: every piece of a tile goes into a typed
field, fields the tile does not show are **omitted, never null**, and the description under the
title is rebuilt from the parsed fields and compared with the original, so what a parse could not
place is a `warnings` entry in the product (`specs.other` for items it did not recognize), never
silent. Every document is validated with the Pydantic models in `models.py` before anything is
written: if one is invalid, nothing is written.

A tile's `badges` are `bestseller` ('Più venduto'), `black_friday` (only a logo) and `discount`
(the '-14 %' label, with `discount_percent`). A product's `warnings` also report an element of the
tile that the parser does not read, so a change in idealo's markup shows up instead of being lost.

What the pages do not hold:

- **The pictures.** The tile has only the address on `cdn.idealo.com` (`image.url`, and `url_2x`
  from the srcset), so that is what is kept; nothing is downloaded.
- **`url` of some products.** About a fifth of the tiles link through a POST form with a session
  token instead of a link; their `url` is absent (the id is always there).
- **Sellers, shipping, price history.** Only the lowest price and the number of offers: the rest
  is on each product's page, which is not fetched.
- **Brand and year** are those of the slice the tile was found in (the tile does not say).

Exit status: 0 if all is well, 1 if validation failed (nothing written) or a problem was reported
(files written): a page that no longer matches its manifest's sha256, a tile count that differs
from the manifest's or from the product ids the page announces, a slice whose tiles do not add up
to the count the site announced.

## Matching to GSMArena

```sh
uv run python -m src.matching                          # the latest parsed snapshot
uv run python -m src.matching --snapshot 2026-11-23
```

`--datasheets PATH` and `--overrides PATH` point it at other inputs (defaults: `../Datasheets/data/parsed/`,
`overrides.tsv`).

Offline: reads `data/parsed/<date>/products.jsonl` and the phones of `../Datasheets/data/parsed/`
(`devices.jsonl`, `datasheets.jsonl`; the two subprojects meet at those files, not at imports),
and writes `matches.jsonl` (one document per product, `schema/match.schema.json`), `matches.csv`
(the same as a table, with the idealo name, link and price next to the GSMArena phone and its link)
and `review.tsv` next to them.

**Many products, few phones.** Most idealo products are one phone in a colour and a memory size
(`Apple iPhone 17 256GB Black`), so many products map to one `gsmarena_id`. Memory and colour are
not part of the match: memory is a fact that is checked, colours are words learned from idealo
itself (what a product adds to the shorter name of one with the same display, battery and
chipset).

**How a product is scored against the phones of its brand** (`score.py`, every figure is kept in
the document as `facts`):

- *name*: how much of the phone's name the product's name holds; what is left over costs a little
  (more for a word like Pro or Ultra, more still for a model number: 'A14' is not 'M13'). A phone
  with another model number than the product never matches by facts alone.
- *facts both sides give*: display (±0.15"), battery (±7%), chipset, memory combinations, camera,
  announcement year, regional version, and 4G/5G **only when the product's name says it**
  (idealo's category 'Smartphone 4G' is wrong for a fifth of the phones: it calls an iPhone 16e
  a 4G smartphone). A fact only one side gives is not counted; a conflict weighs more than an
  agreement.
- Phones that differ only by region (`(China)`) are one model unless the product says its market;
  for the one that is the pick, the version sold in Italy comes first (`(Global)`, `(Europe)`), then
  the one with no region in its name, then any other, unless it scores clearly lower.
- A phone sold with more than one chipset (Galaxy A14 5G: Exynos 1330 or Dimensity 700; the S24
  and S26 too) agrees with a product that has any of them.
- Idealo's year can be a year early (a phone announced in January 2024 listed as 2023), so a
  phone announced up to two years before the product's year, or one year after, still agrees.
- 'Fort1' and 'Fort 1' are the same name: a phone is a candidate when the product's first words,
  written with other spaces, are its name.
- What is sold with a phone (`... Black + Charger + Headphones`) is not part of its name.
- A brand the two sites name differently (idealo's Caterpillar is GSMArena's Cat) is an alias in
  `names.py`; the other brand differences are found through the model's name.
- An Oppo 'FS' is an 'F' sold under another name (a case the name rule above does not decide, and
  `overrides.tsv` does: no code of its own). When GSMArena has no FS of that generation (Reno12, 13
  and 14), the F with the same display, battery and chipset is the match, checked by hand. Where it
  has both (Reno15), they are two phones.

**When facts are not enough.** If exactly one phone has the product's name (a colour or an
edition after it is fine, 'Pro' or a number is not) and display, battery, chipset and generation
do not contradict it, that phone is the match even when a look-alike with another name has better
facts: 'Reno15 F' is not 'Reno15 FS' for sharing a battery. A phone far ahead of all the others
(by 4 points) is a match even when little is known about it, as for a phone not yet out.

**`status`**: `matched` (best phone scores high enough and clearly beats the next different
one; `confidence` is `high` when the phone's whole name is in the product's and what is left is
only memory, generation or a known colour), `ambiguous` (a close call: the best phones are in
`candidates`), `unmatched` (`reason`: `no_candidate`, no phone of the brand shares a word, as for
brands GSMArena does not have; or `low_score`).

**`memory`: which version of its phone a product is** (`memory.py`). Once a product is matched
(by the algorithm or an override), its sizes choose one of the memory configurations of the
phone's GSMArena datasheet (`memory.internal`; never the listing's single pair, which is no line
of a datasheet), written as GSMArena's: `{"ram_gb": 8, "storage_gb": 256}` (1 TB is 1024; no
`ram_gb` where GSMArena gives no RAM), also the `gsmarena_memory` column of `matches.csv`
(`8/256 GB`, `4 MB` below 1 GB). The sizes are idealo's description's and its name's ('OPPO Reno12 256GB Astro
Silver' has none in the description; '1000GB' is 1 TB, as in the descriptions; '12/1TB' is 12 GB
and 1 TB; a single size under 32 GB in a name is RAM, unless the description gives it as the
storage; what is sold with the phone, after ' + ', is not read, and a name with more than two
sizes is not believed; `Galaxy S23+` is a name, not a RAM). The configuration is the one with both sizes, or the one with that storage when it is
the only one with that storage and either the product gives no RAM or that pair has none to contradict. No configuration when idealo gives no storage (its
listing of the model as a whole), when its description and name disagree ('Galaxy Z Fold6 1TB'
described as 512 GB), when GSMArena lists the storage with several RAMs and idealo gives none, or
when the sizes are not one of GSMArena's (GSMArena lists them only partly, and idealo is
sometimes wrong). The match itself does not depend on it. On the 2026-11-23 snapshot: 2,453 of
the 2,959 matched products.

**Overrides.** `overrides.tsv` (in git) holds what a person decided: `idealo_id`, `gsmarena_id` or
`none`, a note. It always wins, and keeps the answer across snapshots. Work through `review.tsv`
(ambiguous products and near misses), add lines to `overrides.tsv`, run again. The 2026-11-20
review decided every product that was left open (TCL 50 Pro NxtPaper, Vivo
Y28 4G, Telekom T-Phone Pro = T-Mobile REVVL 6 Pro) by hand, from GSMArena's pages: idealo's data
for some of them is wrong (Vivo Y28 shows the specs of the 2014 phone).

Exit status: 0 if all is well, 1 if validation failed (nothing written) or an override names a
phone GSMArena does not have (files written). Products that are ambiguous or unmatched are the
review list, not a failure.

There is no ground truth to measure against: the score is checked by reading samples, and by the
parser's own consistency (variants of a model get the same phone).

## Amazon, an extra

Amazon.it listings sit beside idealo, never in it. This project has no Amazon scraper and is not
getting one: the catalogue is scraped elsewhere and dropped in as
`data/extra/amazon/snapshot/scraped-catalogue.json` (a JSON list, one object per listing: `asin`,
`url`, `amazon_title`, `price_eur`, the scraper's own `brand`, `model` and `storage`,
`discovery_query`, `dedup_key`, `timestamp_utc`, and sometimes `amazon_first_available`). Idealo
stays the reference: Amazon has its own folder, its own documents and its own schemas
(`amazon.product/1`, `amazon.match/1`), and nothing is written to `data/parsed/<date>/`, so
whatever reads idealo's files does not see it.

```sh
uv run python -m src.amazon.products     # the scraped catalogue -> data/extra/amazon/parsed/products.jsonl
uv run python -m src.amazon.matching     # products.jsonl -> matches.jsonl, matches.csv
```

Options: `products` takes `--input` and `--output`; `matching` takes `--directory` (where `products.jsonl`
is), `--datasheets` and `--idealo` (the idealo snapshot to learn colours from).

**Parsing** is offline and follows the same rules as idealo's: typed fields, nothing null, every
document validated with its model before anything is written, and what could not be placed is a
`warnings` entry (a field the parse does not read, a scraper's storage that the title contradicts)
and never silent. The scraper's `brand` and `model` are kept as written, but they are mostly the
title's first words (`Redmi`, `POCO`, `Note`, `Smartphone`), so the parse reads the title itself
(`titles.py`):

- `name`: the phone's name as the title opens with it, cut at the first separator, parenthesis
  (`Nothing Phone (3)` keeps its own) or figure of the description; without the words that say what
  the thing is (`Smartphone`), a word said twice, and the manufacturer's model code (`SM-A176`,
  `XT2503-4`, `CPH2683`, Samsung's `A576` before `Galaxy`). `'Apple iPhone 17 256 GB: display 6,3"
  con ProMotion, ...'` is `Apple iPhone 17`.
- `specs`: RAM and storage (`8+256`, `8/256GB`, `6G RAM 256G ROM`, `128Go/6Go`, a card or a limit
  like `fino a 1TB` not counted), display size and battery, as far as the title states them; the
  scraper's storage stands in where the title gives none.
- `price` (euro), `scraped_at` (UTC, to the second), `first_available`, `discovery_query`,
  `dedup_key`.

**Matching** is idealo's matcher and nothing else: the same scoring, the same facts, the same
memory configurations of the datasheet (`matching/documents.py` is shared with idealo's match
documents). A listing is only put in the shape of an idealo product first, which is what
`matching.py` does:

- its name is the one read from the title, and its facts are those the title states;
- its maker is looked up from the name (`makers.py`), because the scraper's is often a line:
  `POCO C95 Pro` is searched among Xiaomi's phones. Makers and lines are learned from GSMArena's
  own names (a word that opens the names of at least three phones, 95% of them one maker's);
- what a colour or an edition is comes from idealo's products (the latest parsed snapshot, or
  `--idealo`), which are many; without them the run goes on and colours cost a little score;
- there is no year to compare, and there are **no overrides**: Amazon is not critical, so what is
  ambiguous stays ambiguous (`candidates` says between which).

`matches.jsonl` is one `amazon.match/1` per listing, with the fields of idealo's (`status`,
`confidence`, `gsmarena_id`, `slug`, `memory`, `facts`, `candidates`, `reason`) and the listing's
`asin` in place of idealo's id; `reason` has one more value, `no_name` (the title gives none).
`matches.csv` is the same as a table, the listing's title, link and price beside the phone.

On the 2026-11-24 file, 354 listings: 274 matched (66 with high confidence), 41 ambiguous, 39
unmatched (27 where no phone of the maker shares a word with the name: brands GSMArena does not
have, Google's Pixel codenames, titles that name no model; 12 where the closest phone scored too
low), and 229 of the 274 matched with a memory configuration. As for idealo there is no ground truth: 239 of the 274 phones are also matched on
idealo, and for the 208 listings whose phone and memory configuration idealo has too, the Amazon
price is 1.11 times idealo's lowest at the median.

What the listings do not give: a seller, a condition (new or refurbished), or more than one price
(there is one listing per `dedup_key`, which is brand, model and storage). A title that does not say 4G or 5G
cannot choose between a phone and its other generation (`Redmi 15C` and `Redmi 15C 5G`): that is
an ambiguous match, as it is for idealo. And titles are written by sellers: a few say a RAM or a
storage no phone has (the `storage` warning lists the ones where the scraper read another).

## Uploading the data

`data/` (git ignores it) is kept in the same S3 bucket as Datasheets' data, with rclone, under
`gsmarena-datasheets/Prices/data`: every snapshot (the raw pages) and its parsed files, the
matches included, and `extra/` (Amazon's scraped catalogue and what is parsed from it). The Chrome
profile stays local. `sync` makes the bucket equal to the folder, so
look at what it would delete first with `--dry-run` (only the newest snapshot is kept, on disk
and in the bucket: delete an old one locally and the next sync removes it from the bucket too):

```sh
rclone sync data REMOTE:BUCKET/gsmarena-datasheets/Prices/data --dry-run -v \
  --exclude "chrome-profile/**"
```

Then the same command without `--dry-run`, and `rclone check` with the same arguments (use
`--one-way`) to confirm that no file differs. Upload after the parsers and the matching have run,
so that `parsed/<snapshot>/` is complete.

## Slices: the 14-page limit

One listing is **14 pages × 36 tiles = 504 products at most**. The category says "3.376 prodotti"
and its pagination bar ends at "112", but any page from 15 on is answered with page 1 (checked
with and without filters); the scraper reads that as the end of the listing, not as a failure.
So the catalogue is read in slices that each fit:

- **Years.** Only the phones introduced in 2023–2026 (the "Introduzione sul mercato" filter), the
  years of the datasheets snapshot, are wanted: about 3,400 products.
- **Brands.** One slice per brand ("Produttore") with the four years selected. A brand announcing
  more than 504 products (Samsung, Xiaomi) is split further, one slice per year.
- **Checks.** A slice whose announced count still exceeds 504 is logged and listed by `status` as
  *cut off*: its end is missing. A plan made by the current code also records the product count of
  the whole 2023–2026 catalogue, and both the plan step and `status` say how many products fall in
  no slice. The final snapshot, 2026-11-23, records 3,428 and its slices hold exactly 3,428
  products, each counted by the parser against what its slice announced: no slice is cut off and
  none is missing. (The 2026-11-20 plan predates that field; its slices held 3,434.)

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

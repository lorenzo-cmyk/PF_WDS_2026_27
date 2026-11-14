# gsmarena-datasheets

A local snapshot of the raw GSMArena datasheet page and main picture of every phone
announced 2023–2026, and parsers for the saved brand and spec pages. GSMArena is the source of
truth; pages are kept byte-for-byte, so parsing can be redone without new requests.

- `scrape.py` — downloads (Python 3.10+, standard library only). Parses only what its
  filters need (TSV as working format).
- `parse_listings.py` — parses the saved brand pages into typed JSON Lines, as
  losslessly as possible; every document is validated with the Pydantic models in
  `models.py`, which also generate the JSON Schemas in `schema/`.
- `parse_datasheets.py` (+ `datasheet_fields.py`) — parses the saved spec pages the same
  way, validated with `datasheet_models.py` (→ `schema/datasheet.schema.json`). Only the
  datasheet: what changes with the capture date (popularity, offers, news, opinions) is
  ignored. A token check reports any word or number of a cell missing from the result.

## Usage

```sh
python3 scrape.py discover        # find the phones   -> data/phones.tsv
python3 scrape.py fetch           # download them     -> data/phones/, data/images/
python3 scrape.py status          # progress: saved / missing, by source and brand
```

Parser (offline, needs a venv):

```sh
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
.venv/bin/python parse_listings.py   # brand pages -> data/parsed/{brands,pages,devices}.jsonl
.venv/bin/python parse_datasheets.py # spec pages -> data/parsed/datasheets.jsonl (after the above)
.venv/bin/python models.py           # regenerate schema/ from the models (both parsers')
.venv/bin/python models.py --check   # fail if schema/ is out of date
```

Development: `.venv/bin/pip install -r requirements-dev.txt`, then `.venv/bin/black *.py`
and `.venv/bin/pylint *.py` (settings in `pyproject.toml`).

Useful options: `discover --heuristic` (fewer listing pages, see below),
`discover --brand realme apple`, `discover --from 2024 --to 2026`,
`discover --refresh` (pick up newly announced phones), `fetch --limit 50`,
`fetch --brand samsung --brand apple`, `fetch <slug|url|file> ...`, `fetch --refresh`,
`--offline` before any command (never contact any endpoint; work from saved files).

The full run takes hours. In the background:

```sh
nohup sh -c 'python3 scrape.py discover && python3 scrape.py fetch' >> data/run.log 2>&1 &
```

Phones are fetched oldest first (the likeliest to have a capture taken long after release).
Every command resumes where it stopped and never downloads a saved file twice, so
after an interruption or a rate limit just run it again. Exit status: 0 done, 1 a
fatal error, 2 rate-limited or phones left for later (re-run later), 3 `--offline`
needed a file that is not saved.

## How it works

**Discovery** — gsmarena.com only, never the Wayback Machine. Reads the brand index,
then each brand's listing pages (newest first, 50 devices per page). Two modes:

- *all pages* (default): every page of every brand. gsmarena's page bar rounds the
  page count down and leaves the last page unlinked (Samsung: 1,472 devices, 29
  pages linked, a 30th with 22), so the count is taken from the brand index total.
  Devices read are checked against that total.
- `--heuristic`: a brand is paged until a page has nothing in range and something
  older, plus one safety page; then the tail is read backwards until a page has
  nothing in range, because the last page collects stragglers out of date order.

A brand's pages are downloaded in one pass, so they reflect the same moment.
Devices count as announced in range by their listing's *Announced* date (*Oct 2026*,
*Q4 2026* or *2026*); rumored *Not announced yet* devices are skipped. The type comes
from the listing blurb; gsmarena describes some watches as phones, so names with
*Watch*/*Band*, and plain-"phone" devices on the brand's smartwatch filter, count as
watches. Devices in range go into `phones.tsv`; tablets and watches are listed but
never fetched. This is the minimal parse the filters need; `parse_listings.py` parses
the same saved pages fully and checks that it agrees with `phones.tsv`.

**Datasheet pages** — for each phone, the newest successful Wayback Machine capture
is used if it is a real spec page taken **at least 6 months after the phone's
release**: the *Released ...* date in that captured page's Status, counted from the end
of the day, month, quarter or year it gives. A capture with no release date (*Coming
soon*, *Cancelled*, ...) is not used, and one taken less than 6 months after the
announcement is rejected without downloading it. Otherwise the page is downloaded from
gsmarena.com. The `.json` beside each page records which rule applied.

**Pictures** — the main image shown on the spec page, from gsmarena's image server,
falling back to the Wayback Machine.

**Politeness** — one request at a time, throttled per host (gsmarena ≥ 6 s apart).
A 429 or 403 from gsmarena defers the phones that need gsmarena to a later run (each
one is logged); a 429 from the Wayback Machine stops the run. When the Wayback index
is down, the lookup gives up after two attempts and gsmarena is used instead.

## Output (`data/`, not in git)

| Path | Contents |
|---|---|
| `phones.tsv` | devices announced in range: slug, brand, kind (phone/tablet/watch), announced |
| `phones/<slug>.html` | raw spec page, bytes as received |
| `phones/<slug>.json` | provenance: source (`wayback`/`live`), snapshot, why, sha256, picture |
| `images/<file>` (+ `.json`) | raw main picture, original file name |
| `listings/` | raw brand index and listing pages used for discovery (+ `.json`) |
| `failed.tsv` | phones that could not be fetched, and why (latest failure each; cleared on success) |
| `parsed/brands.jsonl` | brand index: id, slug, name, devices declared, position, site-menu link |
| `parsed/pages.jsonl` | one per saved listing page: brand, page, devices, page bar, provenance |
| `parsed/devices.jsonl` | one per device, any year, rumors included: identity, announcement, specs from the blurb, derived kind, where it appears; absent fields omitted, never null |
| `parsed/datasheets.jsonl` | one per saved spec page: the spec table and the note above it, typed; unparsed fragments in `notes`/`other`, unknown rows in `unrecognized_rows` |

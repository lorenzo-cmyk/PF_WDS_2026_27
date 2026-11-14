# gsmarena-datasheets

A local snapshot of the raw GSMArena datasheet page and main picture of every phone
announced 2023–2026. GSMArena is the source of truth; nothing is parsed yet, the
pages are kept byte-for-byte for parsing later.

Python 3.10+, standard library only.

## Usage

```sh
python3 scrape.py discover        # find the phones   -> data/phones.tsv
python3 scrape.py fetch           # download them     -> data/phones/, data/images/
python3 scrape.py status          # progress: saved / missing, by source and brand
python3 parse_listings.py         # discovery pages -> typed JSON Lines in data/parsed/ (offline)
```

The document models are Pydantic classes in `models.py`, which also generates the JSON
Schemas in `schema/` (in a venv: `python3 -m venv .venv && .venv/bin/pip install pydantic`):

```sh
.venv/bin/python models.py --check  # regenerate schema/ and validate data/parsed/ with the models
```

Useful options: `discover --heuristic` (fewer listing pages, see below),
`discover --brand realme apple`, `discover --from 2024 --to 2026`,
`discover --refresh` (pick up newly announced phones), `fetch --limit 50`,
`fetch --brand samsung`, `fetch <slug|url|file> ...`, `fetch --refresh`,
`--offline` before any command (never contact any endpoint; work from saved files).

The full run takes hours. In the background:

```sh
nohup sh -c 'python3 scrape.py discover && python3 scrape.py fetch' >> data/run.log 2>&1 &
```

Phones are fetched oldest first (most likely to have a settled Wayback capture).
Every command resumes where it stopped and never downloads a saved file twice, so
after an interruption or a rate limit just run it again.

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
watches. Every device read goes into `all_devices.tsv`, those in range into
`phones.tsv`; tablets and watches are listed but never fetched.

**Datasheet pages** — for each phone, the newest successful Wayback Machine capture
is used if it is a real spec page and either

- at most 30 days old (`--max-age`), or
- taken at least one year after the phone was announced;

otherwise the page is downloaded from gsmarena.com.

**Pictures** — the main image shown on the spec page, from gsmarena's image server,
falling back to the Wayback Machine.

**Politeness** — one request at a time, throttled per host (gsmarena ≥ 6 s apart).
A 429 or 403 from gsmarena defers the remaining gsmarena downloads to a later run; a 429
from the Wayback Machine stops the run.

## Output (`data/`, not in git)

| Path | Contents |
|---|---|
| `phones.tsv` | devices announced in range: slug, brand, kind (phone/tablet/watch), announced, name, type |
| `all_devices.tsv` | every device on the listing pages read, any year, same columns |
| `phones/<slug>.html` | raw spec page, bytes as received |
| `phones/<slug>.json` | provenance: source (`wayback`/`live`), snapshot, why, sha256, picture |
| `images/<file>` (+ `.json`) | raw main picture, original file name |
| `listings/` | raw brand index and listing pages used for discovery (+ `.json`) |
| `failed.tsv` | what could not be fetched, and why |
| `parsed/{brands,pages,devices}.jsonl` | listing pages parsed into typed documents (absent fields omitted, never null), any year, rumors included; schemas in `schema/` |

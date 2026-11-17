# Datasheets

A local snapshot of the raw GSMArena datasheet page and main picture of every phone
announced 2023–2026, and parsers for the saved brand and spec pages. GSMArena is the source of
truth; pages are kept byte-for-byte, so parsing can be redone without new requests.

```
Datasheets/
  src/
    scraper/scrape.py      downloads (Python 3.10+, standard library only); parses only
                           what its filters need (TSV as working format)
    parsers/               offline parsers of the saved pages -> data/parsed/*.jsonl
      listings.py          brand pages, validated with listing_models.py
      datasheets.py        spec pages, one parser per row in datasheet_fields.py,
                           validated with datasheet_models.py
      combos.py            CA / EN-DC combos list, validated with combo_models.py
      schemas.py           writes schema/ from the models
      base_models.py       shared base model and field types
      text.py              shared text helpers
  schema/                  JSON Schemas of every output document (generated)
  data/                    the snapshot (not in git, see Output)
```

Every command below runs from `Datasheets/`.

Both parsers aim to be lossless and validate every document with Pydantic. A document
that fails validation is left out of the output (and reported, exit status 1) without
holding back the others. The datasheet
parser covers only the datasheet: what changes with the capture date (popularity,
offers, news, opinions) is ignored. A token check reports any word or number of a cell
missing from the result.

## Usage

```sh
python3 src/scraper/scrape.py discover        # find the phones   -> data/phones.tsv
python3 src/scraper/scrape.py fetch           # download them     -> data/phones/, data/images/
python3 src/scraper/scrape.py status          # progress: saved / missing, by source and brand
python3 src/scraper/scrape.py combos          # CA / EN-DC combos list -> data/combos/
```

Parsers (offline, need a venv):

```sh
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
.venv/bin/python -m src.parsers.listings          # brand pages -> data/parsed/{brands,pages,devices}.jsonl
.venv/bin/python -m src.parsers.datasheets        # spec pages -> data/parsed/datasheets.jsonl (after the above)
.venv/bin/python -m src.parsers.datasheets SLUG   # print one phone's document, write nothing
.venv/bin/python -m src.parsers.combos            # combos list -> data/parsed/combos.jsonl (after listings)
.venv/bin/python -m src.parsers.schemas           # regenerate schema/ from the models
.venv/bin/python -m src.parsers.schemas --check   # fail if schema/ is out of date
```

Development: `.venv/bin/pip install -r requirements-dev.txt`, then `.venv/bin/black .`
and `.venv/bin/pylint src` (settings in `pyproject.toml`).

Useful options: `discover --heuristic` (fewer listing pages, see below),
`discover --brand realme apple`, `discover --from 2024 --to 2026`,
`discover --refresh` (pick up newly announced phones), `fetch --limit 50`,
`fetch --brand samsung --brand apple`, `fetch <slug|url|file> ...`,
`fetch --refresh [file]` (download the pages again; an old page is replaced only when the
new download succeeds, pictures are kept; e.g. `fetch --refresh data/refresh.txt`, one slug
per line), and the global flags, which go before or after the command:

- `--offline`: never contact any endpoint; work from saved files.
- `--wayback-only` / `--no-wayback`: never contact gsmarena / never contact the Wayback
  Machine (pages and pictures come from the other one only). They exclude each other.
- `--socks5 FILE|LIST`: send all traffic through SOCKS5 proxies, a file with one
  `[user:pass@]host[:port]` per line (`#` comments, IPv6 as `[::1]:1080`) or a
  comma-separated list. The first proxy is used until it stops answering or two requests
  in a row fail, then the next one; a gsmarena block or a Wayback 429 also swaps the proxy
  (the limit is per IP). When none is left the run stops with status 2.

The full run takes hours. In the background:

```sh
nohup sh -c 'python3 src/scraper/scrape.py discover && python3 src/scraper/scrape.py fetch' >> data/run.log 2>&1 &
```

Phones are fetched oldest first (the likeliest to have a capture taken long after release).
Every command resumes where it stopped and never downloads a saved file twice, so
after an interruption or a rate limit just run it again. Exit status: 0 done, 1 a
fatal error, 2 rate-limited, every `--socks5` proxy dropped, or phones left for later
(re-run later), 3 `--offline` needed a file that is not saved.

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
never fetched. This is the minimal parse the filters need; `parsers/listings.py` parses
the same saved pages fully and checks that it agrees with `phones.tsv`.

**Datasheet pages** — for each phone, the newest successful Wayback Machine capture
is used if it is a real spec page taken **at least 1 month after the phone's
release** (about the time it takes for errors to be found and fixed): the *Released ...* date in that captured page's Status, counted from the end
of the day, month, quarter or year it gives. A capture with no release date (*Coming
soon*, *Cancelled*, ...) is not used, and one taken less than 1 month after the
announcement is rejected without downloading it. Otherwise the page is downloaded from
gsmarena.com. The `.json` beside each page records which rule applied.

**Pictures** — the main image shown on the spec page, from gsmarena's image server,
falling back to the Wayback Machine.

**Politeness** — one request at a time, throttled per host (gsmarena ≥ 6 s apart).
A 429 or 403 from gsmarena defers the phones that need gsmarena to a later run (each
one is logged); a 429 from the Wayback Machine stops the run. When the Wayback index
is down, the lookup gives up after two attempts and gsmarena is used instead.

**CA / EN-DC combos** — [aizhen-93's list](https://aizhen-93.github.io/Telecom/SpectrumInfo466_v1/)
of what each phone aggregates on Taiwan's networks (Chunghwa, Far EasTone, Taiwan
Mobile): most LTE carriers, NR NSA, EN-DC combos, mmWave. Their bands are largely
Italy's (B1, B3, B7, B28, n1, n28, n38, n78; not B20, B32, B40), so it reads as how much a
modem aggregates. Each phone is matched to a GSMArena device by name, preferring the
global variant; names that cannot be matched, or match several devices, are reported.
A GSMArena phone is matched by one row at most: where the list has variants of a name
(*Xperia 1 V XQ-DQ72*, *Phone(3a) Pro(未上市)*), the plain name keeps the match.
A bare *不支援* ("not supported") stands for the combo at its position in the
operator's checklist (FET: n78, n28, n78+n28, n78+n38, n78+n41).
Each phone also gets `capabilities`, independent of the operator: the best of the
three (most LTE carriers, NR NSA, the EN-DC combos merged with the most LTE carriers
seen, NR bands, NR CA within a band and across bands). Only what is supported is
listed; network limits (FET and TWM aggregate at most 4 LTE carriers) make the figures
lower bounds.

## Output (`data/`, not in git)

| Path | Contents |
|---|---|
| `phones.tsv` | devices announced in range: slug, brand, kind (phone/tablet/watch), announced |
| `phones/<slug>.html` | raw spec page, bytes as received |
| `phones/<slug>.json` | provenance: source (`wayback`/`live`), snapshot, why, sha256, picture |
| `images/<file>` (+ `.json`) | raw main picture, original file name |
| `listings/` | raw brand index and listing pages used for discovery (+ `.json`) |
| `combos/phone-combo-data.js` (+ `.json`) | raw combos list, bytes as received |
| `failed.tsv` | phones that could not be fetched, and why (latest failure each; cleared on success) |
| `parsed/brands.jsonl` | brand index: id, slug, name, devices declared, position, site-menu link |
| `parsed/pages.jsonl` | one per saved listing page: brand, page, devices, page bar, provenance |
| `parsed/devices.jsonl` | one per device, any year, rumors included: identity, announcement, specs from the blurb, derived kind, where it appears; absent fields omitted, never null |
| `parsed/datasheets.jsonl` | one per saved spec page: the spec table and the note above it, typed; unparsed fragments in `notes`/`other`, unknown rows in `unrecognized_rows` |
| `parsed/combos.jsonl` | one per phone of the combos list: capabilities whatever the operator, and per operator LTE CA, NR NSA, EN-DC combos; the matching GSMArena slug |

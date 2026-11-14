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
```

Useful options: `discover --brand realme apple`, `discover --from 2024 --to 2026`,
`discover --refresh` (pick up newly announced phones), `discover --all-pages`
(read every listing page, no early stop), `fetch --limit 50`,
`fetch --brand samsung`, `fetch <slug|url|file> ...`, `fetch --refresh`.

The full run takes hours. In the background:

```sh
nohup sh -c 'python3 scrape.py discover && python3 scrape.py fetch' >> data/run.log 2>&1 &
```

Every command resumes where it stopped and never downloads a saved file twice, so
after an interruption or a rate limit just run it again.

## How it works

**Discovery** — gsmarena.com only, never the Wayback Machine. Reads the brand index,
then each brand's listing pages (newest first, 50 devices per page), keeping devices
whose listing says *Announced 2023–2026* (any of gsmarena's date forms: *Oct 2026*,
*Q4 2026*, *2026*; rumored *Not announced yet* devices are skipped). A brand is
paged until a page has nothing in range and something older, plus one safety page.
The last page breaks the date order (it collects stragglers), so for a brand that
stopped early the tail is also read backwards until a page has nothing in range.
All of a brand's pages are downloaded in one pass so they reflect the same moment.
The device type comes from the listing's blurb; gsmarena describes some watches as
phones, so names with *Watch*/*Band*, and plain-"phone" devices that appear on the
brand's smartwatch filter, count as watches. Tablets and smartwatches are recorded
in `phones.tsv` (`kind` column) but not fetched.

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
| `phones.tsv` | slug, brand, kind (phone/tablet/watch), announced, name, type |
| `phones/<slug>.html` | raw spec page, bytes as received |
| `phones/<slug>.json` | provenance: source (`wayback`/`live`), snapshot, why, sha256, picture |
| `images/<file>` (+ `.json`) | raw main picture, original file name |
| `listings/` | raw brand index and listing pages used for discovery (+ `.json`) |
| `failed.tsv` | what could not be fetched, and why |

# Datasheets

A local snapshot of the raw GSMArena datasheet page and main picture of every phone
announced 2023–2026, and parsers for the saved brand and spec pages. GSMArena is the source of
truth; pages are kept byte-for-byte, so parsing can be redone without new requests.

```
Datasheets/
  src/
    scraper/               downloads the snapshot (standard library only)
      __main__.py          the entry point: uv run python -m src.scraper COMMAND
      cli.py               arguments, wiring, exit statuses
      discover.py          `discover`: brand listings -> data/phones.tsv
      fetch.py             `fetch`: spec pages and pictures
      status.py            `status`: what is saved and missing
      combos.py            `combos`: the CA / EN-DC combos list
      net.py               the sources and their policy (gsmarena, CDN, Wayback, other)
      transport.py         one request: pacing, retries, proxies
      socks5.py            SOCKS5 client, proxy list, urllib handlers
      rules.py             the Wayback acceptance rule and its date arithmetic
      checks.py            what is a spec page / listing / picture / safe slug
      store.py             atomic writes, provenance files, phones.tsv, failed.tsv
      config.py            endpoints, paths, delays, headers
      errors.py            the exceptions that end a run
      util.py              log, time and hash helpers
    proxycheck/            standalone helper (not part of the scraper): keep only the proxies
                           of a list that work end to end, TLS certificate check included
                           (uv run python -m src.proxycheck FILE)
    parsers/               offline parsers of the saved pages -> data/parsed/*.jsonl
      listings.py          brand pages, validated with listing_models.py
      datasheets.py        spec pages, one parser per row (datasheet_fields.py, field_camera.py,
                           field_misc.py, with field_helpers.py), validated with
                           datasheet_models.py
      combos.py            CA / EN-DC combos list, validated with combo_models.py
      schemas.py           writes schema/ from the models
      base_models.py       shared base model and field types
      text.py              shared text helpers
  tests/                   pytest suite (offline, synthetic fixtures)
  schema/                  JSON Schemas of every output document (generated)
  data/                    the snapshot (not in git, see Output)
```

The project is managed with [uv](https://docs.astral.sh/uv/) (`pyproject.toml`, `uv.lock`; Python 3.10+).
Everything is started as a module, from `Datasheets/` (`uv run python -m src.scraper ...`,
`uv run python -m src.parsers.listings`, ...): there are no scripts to run by path. `uv run` creates
`.venv` and installs what is locked on first use; the scraper itself uses only the standard library,
the parsers need Pydantic.

## Scraper

```sh
uv run python -m src.scraper discover        # find the phones   -> data/phones.tsv
uv run python -m src.scraper fetch           # download them     -> data/phones/, data/images/
uv run python -m src.scraper status          # progress: saved / missing, by source and brand
uv run python -m src.scraper combos          # CA / EN-DC combos list -> data/combos/
```

A saved file is never downloaded again
unless you pass `--refresh`. Every command resumes where it stopped, so after an
interruption or a rate limit just run it again. The full run takes hours; in the background:

```sh
nohup sh -c 'uv run python -m src.scraper discover && uv run python -m src.scraper fetch' >> data/run.log 2>&1 &
```

Progress goes to stderr.

### Global options

They go before or after the command (`--offline discover` or `discover --offline`).

| Option | Effect |
|---|---|
| `--offline` | Never contact any endpoint; work only from files already saved. A command that needs a file that is not saved stops with status 3. Useful to re-derive `phones.tsv` from the saved listing pages; a brand with a page not saved is reported as incomplete and its rows are only added to, never removed (the phones on the missing page were not seen). |
| `--wayback-only` | `fetch` only: never contact gsmarena; pages and pictures come from the Wayback Machine only. Phones with no acceptable capture are left for later. Not allowed with `discover` (listings come from gsmarena only) or `--no-wayback`. |
| `--no-wayback` | Never contact the Wayback Machine: pages and pictures come straight from gsmarena, with no capture-date rule. Not allowed with `--wayback-only`. |
| `--socks5 FILE\|LIST` | Send all traffic through SOCKS5 proxies: a file with one `[user:pass@]host[:port]` per line (`#` comments and blank lines allowed, an optional `scheme://` is ignored, IPv6 as `[::1]:1080`) or a comma/space-separated list. The port defaults to 1080. A lone word that is not an existing file but looks like a path or ends in `.txt` is reported as a missing file, not taken for a host name. See Proxies. `uv run python -m src.proxycheck FILE` prunes a proxy list to the proxies that work end to end, 256 at a time: TCP connection, SOCKS5 tunnel to www.gsmarena.com:443, and a TLS handshake whose certificate verifies, which drops the proxies that intercept HTTPS (see its `--help`: `-o/--output`, `-t/--timeout`, `--tls-timeout`, `-b/--batch`, `--target`, `--tcp-only`). |

### `discover`

Finds the devices announced in a year range and writes `data/phones.tsv`.
Gsmarena only, never the Wayback Machine.
If a brand's pages cannot be read (for example a proxy keeps returning junk), that brand is
skipped and named, the others carry on, and the run ends with status 1: run it again.

| Option | Effect |
|---|---|
| `--from YEAR`, `--to YEAR` | The year range, inclusive (default 2023 to 2026). A device counts by its listing's *Announced* year. |
| `--brand B [B ...]` | Only these brands, by slug or name (`--brand realme apple`). |
| `--refresh` | Download all listing pages again, in full (about 380 gsmarena requests, roughly 40 minutes), and rebuild the brand's rows from them. Without it, brands already read in one complete pass are reused from disk. Use it for the final, consistent pass. |
| `--new` | Quick top-up: only look for new devices. Per brand, download page 1 of the listing, then the next pages only while a page still shows in-range devices not yet in `phones.tsv` (usually one request per brand). New devices are added; existing rows are never changed or removed. Needs the network; not combinable with `--refresh`, `--heuristic` or `--offline`. See "`--new` and consistency" below. |
| `--heuristic` | Read fewer listing pages: a brand is paged until a page holds only devices older than `--from` (plus one safety page), then the tail is read backwards. Default: every page. |

### `fetch`

Downloads each phone's raw spec page and main picture. Only devices of kind `phone` in
`phones.tsv` are fetched (tablets and watches are listed, never fetched), oldest
announcement first.

| Argument / option | Effect |
|---|---|
| `TARGET ...` | Fetch these instead of `phones.tsv`: slugs (`realme_c01-15025`), spec page URLs, or files listing them one per line (`#` comments allowed; text after a tab is ignored). |
| `--brand B` | Only this brand of `phones.tsv`, by slug or name (`sony_ericsson`, `"Sony Ericsson"`); repeat for more. Not combinable with targets. |
| `--limit N` | Work on at most N pending phones, e.g. to try a few. |
| `--refresh` | Download the pages again (all, or the targets given). An old page is replaced only when the new download succeeds. Pictures are kept unless missing: delete one to get it again. |

A phone is *complete* when its page, its provenance file and its picture (or a note that
the page has none) are saved; only incomplete phones are pending. Phones that failed are
listed with the reason in `data/failed.tsv`, and retried on the next run.

### `status` and `combos`

`status` reads files only: devices listed, phone pages saved (by source), missing,
saved without a picture, failing, and the missing ones by brand.
`combos` downloads the CA / EN-DC combos list once (`--refresh` to download it again).

### Exit status

| Status | Meaning |
|---|---|
| 0 | Done. |
| 1 | Fatal error: no source gave a valid file, or contradictory flags or a malformed `--socks5` (a plain usage error of the argument parser exits with 2). |
| 2 | Rate-limited (HTTP 429 from the Wayback Machine, or gsmarena blocking us), every `--socks5` proxy dropped, or phones left for later: re-run later. |
| 3 | `--offline` needed a file that is not saved. |
| 130 | Interrupted (Ctrl-C). Saved files are kept. |

## Updating an existing snapshot

Everything resumes and never downloads a saved file twice, so updating is running the same
commands again. Two ways, depending on how much you want to re-verify. Add
`--socks5 FILE` to any scraper command if gsmarena blocks you; a command that exits with
status 2 can simply be run again.

First, in both cases: keep a copy of `data/` outside the repository (`data/` is not in git,
and the refreshes below replace files), and check that `uv run` works for the parsers.

### Quick update (new phones only)

Downloads only what changed; a few dozen minutes.

```sh
uv run python -m src.scraper discover --new     # new devices -> phones.tsv (about one request per brand)
uv run python -m src.scraper discover           # reads in full only the brands --new flagged
uv run python -m src.scraper fetch              # pages and pictures of the new phones
uv run python -m src.scraper combos --refresh   # the combos list again (one request)
```

1. `discover --new` adds the new devices and removes the `.done` marker of every brand whose
   first listing pages list different devices (the rest of a page, such as the visitor's
   country, changes with every request and is ignored); it ends by naming those brands.
2. A plain `discover` then downloads the flagged brands again in full (all their pages)
   and reads every other brand from disk, so the saved listing pages are consistent
   again. Skip it and `parsers.listings` reports `problem: phones.tsv: ... is not on the
   parsed brand pages` for known phones that slid between two pages.
3. `fetch` downloads only the phones that are not complete (see `fetch` above).
4. Then run the parsers (see Parsers) and upload `data/parsed/`.

What it does not do: it will not find a device that gsmarena lists late with an old
announcement date, and it does not check the brand index counts. For that, use the full
update.

### Full update (re-verify everything)

For a final snapshot. About 380 gsmarena requests for the listings, roughly 40 minutes; run it
in one go, so that all the listing pages come from the same moment.

```sh
uv run python -m src.scraper discover --refresh   # every listing page again, brands rebuilt
uv run python -m src.scraper fetch                # pages and pictures of what is missing
uv run python -m src.scraper combos --refresh
```

Check that `data/listings/*.json` all have the same `downloaded_at` day and that
`discover` reports no, or fewer, "devices read differ from the brand index count" lines.

### Uploading the snapshot

The whole of `data/` is kept in an S3 bucket with rclone, as it is on disk (the proxy lists,
`refresh.txt`, the parser reports and any backup folder stay local). `sync` makes the bucket
equal to the folder; look at what it would delete first with `--dry-run`:

```sh
rclone sync data REMOTE:BUCKET/gsmarena-datasheets/Datasheets/data --dry-run -v \
  --exclude "alive*.txt" --exclude "proxies.txt" --exclude "refresh.txt" \
  --exclude "parse_*.out" --exclude "parsed.prev-*/**" --exclude "*.part"
```

Then the same command without `--dry-run`, and `rclone check` with the same arguments (use
`--one-way`) to confirm that no file differs.

### Always finish with the parsers

Rerun `parsers.listings`, `parsers.datasheets` and `parsers.combos`, in that order, whenever
anything was downloaded (the parsed files are derived from `data/`, they do not update
themselves). Read the reports: exit status 1 means problems were reported, and a document
that fails validation is left out. Then upload `data/parsed/`. `status` and the checks in
the parsers' reports tell you what is still missing; `failed.tsv` lists the phones that
could not be fetched, with the reason.

## How the scraper works

**Layers.** `cli` builds a `Net` over a `Transport` over an optional `ProxyPool`, and
hands it to the command. A layer only knows the ones below it. `Transport` sends one
request politely; `Net` knows the sources (which server, which headers, what a block
looks like, what to do when a source refuses); the commands (`discover`, `fetch`,
`status`, `combos`) decide what to ask for; `rules`, `checks` and `store` are plain
functions with no network.

**Discovery.** Reads the brand index, then each brand's listing pages (newest first, 50
devices per page). A brand's pages are downloaded in one pass, so they reflect the same
moment (a listing shifts by one slot whenever a phone is announced); a marker file
`data/listings/<brand>.done` records that a pass finished, and an interrupted pass is
redone entirely rather than mixed with old pages. In the default *all pages* mode every
page of every brand is read. gsmarena's page bar rounds the page count down and leaves
the last page unlinked (Samsung: 1,472 devices, 29 pages linked, a 30th with 22), so the
page count is taken from the brand index total, and the devices read are checked against
that total (a shortfall is reported). With `--heuristic` a brand is paged until a page
has nothing in range and something older, plus one safety page; then the tail is read
backwards until a page has nothing in range, because the last page collects stragglers
out of date order.

**`--new` and consistency.** `--new` exists because a full `--refresh` downloads pages that
did not change. It is safe for `phones.tsv`, but it has two limits. (1) It trusts the
listing order: new devices appear on the first pages. A device gsmarena adds late with an
old announcement date can be missed; a full `--refresh` finds it. (2) A new phone shifts
every later device down a slot, so a refreshed page 1 no longer matches the saved pages 2
and onwards: the saved pages of a brand that changed are a mix of old and new, and some
devices fall between two pages. `--new` therefore removes that brand's `.done` marker (so
a plain `discover` reads it again in full) and ends by naming those brands. Because
`parsers.listings` parses the saved pages, run a plain `discover` before the parsers if `--new`
reported any brand; for the final snapshot use `--refresh` anyway.

A device's *Announced* date (*Oct 2026*, *Q4 2026* or *2026*) decides whether it is in
range; rumored *Not announced yet* devices are skipped. The type comes from the listing
blurb (`... Android smartphone. Announced ...`); gsmarena describes some watches as
phones, so names with *Watch*/*Band*, and plain-"phone" devices on the brand's
smartwatch filter page, count as watches. This is the minimal parse the filters need;
`parsers/listings.py` parses the same saved pages fully and checks that it agrees with
`phones.tsv`.

**Datasheet pages.** For each phone, the newest successful (HTTP 200) Wayback Machine
capture is used if it is a real spec page taken **at least 1 month after the phone's
release** (about the time it takes for errors to be found and fixed). The release date is
the *Released ...* text in the captured page's Status, counted from the end of the day,
month, quarter or year it gives. A capture with no release date (*Coming soon*,
*Cancelled*, ...) or with an impossible one is not used, and one taken less than 1 month
after the announcement is rejected without downloading it. Wayback may serve a
neighbouring capture, so the one actually served is checked. Otherwise the page is
downloaded from gsmarena.com. Either way the page must be this phone's: one whose canonical
link names another phone (a redirect to a merged page) is refused, so it is never saved under
the wrong slug (a capture falls back to gsmarena, a gsmarena page fails the phone). The `.json` beside each page records which rule applied
(`source`, `snapshot`, `accepted_because` or `wayback_note`). The page is saved before
its picture: a phone whose picture fails keeps its page and is reported as failed.

**Pictures.** The main image shown on the spec page, from gsmarena's image server,
falling back to the Wayback Machine (not with `--no-wayback`). Files keep the original
name, so variants of a phone share one picture; every file must pass a magic-bytes check.

**Politeness and retries.** One request at a time, throttled per kind of server (gsmarena
at least 6 s apart, the Wayback index 2 s, its archive 4.5 s, the picture CDN 1.5 s, with
a little jitter). HTTP 5xx, and network errors without `--socks5`, are retried with a
15 s, 30 s, ... backoff (with `--socks5`, network errors are the proxy's problem, see
Proxies) (4 attempts for gsmarena and Wayback pages, 3 for pictures and other sites, 2 for the
Wayback index, which is only a lookup: when it is down gsmarena is used instead). Other
HTTP errors are not retried.

**Blocks.** If gsmarena answers 429/403 or a block page during `fetch`, the run carries
on with phones that have an acceptable Wayback capture, leaves the rest for later, and
exits with status 2 so you know to re-run. A 429 from the Wayback Machine stops the run.

**Proxies (`--socks5`).** The standard library has no SOCKS5, so `socks5.py` implements
the client (no-auth and user/password) and plugs it into urllib; the proxy resolves host
names. One proxy is used at a time, in order. A network error is charged to the proxy and
the request is retried at once, on the same proxy the first time and on the next one once
it is dropped. A proxy is dropped immediately if it cannot be reached within 2.5 s, refuses
the handshake, or fails the TLS certificate check (a proxy that intercepts HTTPS is never
trusted, and certificate verification is never switched off); otherwise after two
failed requests in a row. A dropped proxy is never used again. These retries do not use
up the request's attempts, so a run ends only when no proxy is left (status 2), never
because several bad proxies came in a row; HTTP 5xx still use the attempts and the backoff.
So does a proxy that answers CONNECT with "network/host unreachable", "connection refused" or
"TTL expired": it works, the site does not, so it keeps its place and the request ends in
"unavailable" after its attempts (the Wayback CDX index down falls back to gsmarena instead of
burning the whole list).
A page from gsmarena that is not the kind asked for (a listing page, a spec page) is more
likely a proxy returning junk than what gsmarena serves, so the proxy is dropped and the
request retried on the next one, up to 3 proxies; if the page is still wrong it is rejected
(a phone is then reported in `failed.tsv`, a brand by `discover`).
A block is per IP, so a gsmarena block or a Wayback 429 only swaps the proxy (after a 30 s
pause, so the whole list is not burnt in seconds) instead of ending the run. System proxy
variables are ignored.

**Safety.** Every file is written through a `.part` file and renamed, so an interrupted
write never leaves a partial file. Slugs and picture names become file names only after a
check (no path separators, quotes, spaces, `..` or leading dots). A page, listing or
picture is saved only if it passes its check, and an unreadable provenance file just means
the phone is downloaded again.

**CA / EN-DC combos.** [aizhen-93's list](https://aizhen-93.github.io/Telecom/SpectrumInfo466_v1/)
of what each phone aggregates on Taiwan's networks (Chunghwa, Far EasTone, Taiwan
Mobile): most LTE carriers, NR NSA, EN-DC combos, mmWave. Their bands are largely
Italy's (B1, B3, B7, B28, n1, n28, n38, n78; not B20, B32, B40), so it reads as how much a
modem aggregates. The scraper downloads the file as is; `parsers.combos` does the rest.
Each phone is matched to a GSMArena device by name, preferring the global variant; names
that cannot be matched, or match several devices, are reported. A GSMArena phone is
matched by one row at most: where the list has variants of a name (*Xperia 1 V XQ-DQ72*,
*Phone(3a) Pro(未上市)*), the plain name keeps the match. A bare *不支援* ("not
supported") stands for the combo at its position in the operator's checklist (FET: n78,
n28, n78+n28, n78+n38, n78+n41). Each phone also gets `capabilities`, independent of the
operator: the best of the three (most LTE carriers, NR NSA, the EN-DC combos merged with
the most LTE carriers seen, NR bands, NR CA within a band and across bands). Only what is
supported is listed; network limits (FET and TWM aggregate at most 4 LTE carriers, CHT 5) make
the figures lower bounds.

## Parsers

Offline (they never contact any endpoint); they need Pydantic, which `uv run` installs:

```sh
uv run python -m src.parsers.listings          # brand pages -> data/parsed/{brands,pages,devices}.jsonl
uv run python -m src.parsers.datasheets        # spec pages -> data/parsed/datasheets.jsonl (after the above)
uv run python -m src.parsers.datasheets SLUG   # print the documents of the given phones (SLUG...), write nothing
uv run python -m src.parsers.combos            # combos list -> data/parsed/combos.jsonl (after listings)
uv run python -m src.parsers.schemas           # regenerate schema/ from the models
uv run python -m src.parsers.schemas --check   # fail if schema/ is out of date
```

Run them in that order after any download. Every parser aims to be lossless and validates
every document with Pydantic. Exit status and what is written:

| Parser | Validation fails (or a row cannot be read) | Other problems |
|---|---|---|
| `listings` | nothing is written, exit 1; a missing or unreadable provenance file is reported as a `problem:` and fails validation (sha256 and `downloaded_at` are required) | `problem:` lines (unexpected or incomplete set of saved pages, `phones.tsv` disagreeing with the parse): written, exit 1. Brands whose devices differ from the index count are a `warning:`, exit 0 |
| `datasheets` | the valid documents are written, the failing ones (also a page that cannot be read) are left out and named: exit 1, so that one phone does not hold back the rest | warnings are kept in the document (`warnings`) and counted in the report |
| `combos` | nothing is written, exit 1 (also for a row that cannot be read, or a hand-made table entry, `ALIASES` or `DUPLICATE_ROWS`, that no longer fits) | a value not known is lost: exit 1. Phones not matched to GSMArena are listed; `--show-toggled` lists those matched by adding or removing "5G" in the name |

The datasheet parser covers only the datasheet: what changes with the capture date
(popularity, offers, news, opinions) is ignored. A token check reports any word or number
of a cell missing from the result; rows it does not know are kept in `unrecognized_rows`.
A link to something that is not a gsmarena page, or a value that a later row replaces, is
reported in the document's `warnings`, never dropped silently.

`battery.type` lists the variants of the *Battery / Type* row, and what reads one battery
takes the first. Its order is the page's, with one exception: when no variant names a market
(`5300 mAh or 6510 mAh`), the capacity gsmarena headlines above the table
(`data-spec="batsize-hl"`) goes first. The alternatives of one `or` share the chemistry the
first names (`Si/C Li-Ion 5300 mAh or 6510 mAh` is two Si/C Li-Ion batteries).

## Development

`uv sync` installs the runtime and dev dependencies (`uv.lock` pins them). Settings for every tool are in
`pyproject.toml`; no file other than generated ones (`schema/`, `uv.lock`) may exceed 1000 lines.

```sh
uv run black .                  # format
uv run pylint src tests         # lint: must report nothing
uv run pytest --cov             # tests; fails below 90 % coverage of src/
```

The tests never touch the network or `data/`: they build small synthetic pages in a temporary folder.

## Known limits

- **7 brands read fewer devices than the brand index declares** (Apple 153/154, Google 45/46,
  Honor 355/359, Huawei 557/558, Motorola 710/712, Samsung 1470/1472, vivo 632/633: 12
  devices). They are not duplicates and the saved pages are complete (checked on every parse);
  the likely cause is products that gsmarena withdrew or renamed. `parsers.listings` prints it
  as a `warning:` and does not change its exit status. Not looked into any further.
- **The combos list** (aizhen-93's) changes now and then: `uv run python -m src.scraper combos
  --refresh`, then `parsers.combos`. A row that is not matched to a GSMArena phone shows up
  under "not matched" and needs an entry in `ALIASES` or `DUPLICATE_ROWS` in
  `parsers/combos.py`.
- **Pages from two different days.** Rebuilding the snapshot with `discover --new` alone leaves each
  brand's later listing pages from an earlier run (same devices listed); a plain `discover` afterwards re-reads
  the brands that changed, and a full `discover --refresh` gives pages that all come from one day.
- **Not tested against the real sites** beyond the runs that built the snapshot: the test suite
  (`tests/`) uses synthetic pages and fake transports only.

## Final snapshot: 2026-11-23

The snapshot of 2026-11-23 is final. It was made with a full update (`discover --refresh`,
`fetch`, `combos --refresh`), and then the parsers were run on it.

- **Listings:** 127 brands, the brand index and 379 listing pages, all downloaded on
  2026-11-23; every brand has its `.done` marker.
- **Devices:** 14,999 on the brand pages; 2,870 announced 2023–2026 (2,300 phones, 570 tablets
  and watches, which are listed but not fetched).
- **Spec pages:** 2,300 of 2,300 phones, 1,947 from the Wayback Machine and 353 from gsmarena,
  each with its picture (2,153 picture files, some shared by more than one phone). No phone
  failed, and every page matches the sha256 in its provenance file. The 11 phones whose listing
  showed specs newer than their saved page were downloaded again from gsmarena
  (`fetch --refresh --no-wayback`).
- **Combos:** the list updated on 2026/11/11 (downloaded on 2026-11-23): 563 phones, 554 matched
  to a GSMArena slug; the other 9 are variants of a phone of the list.
- **Parsers:** all exit with status 0, with no validation errors. `datasheets.jsonl` has 2,300
  documents, with no parser errors and no unrecognized rows. The warnings that remain are the
  12-device count gap (see Known limits), 4 device warnings, 9 datasheet warnings (prices in
  another country, the review rows) and 1 combos item.

## Output (`data/`, not in git)

| Path | Contents |
|---|---|
| `phones.tsv` | devices announced in range: slug, brand, kind (phone/tablet/watch), announced |
| `phones/<slug>.html` | raw spec page, bytes as received |
| `phones/<slug>.json` | provenance: source (`wayback`/`live`), snapshot, `accepted_because` / `wayback_note`, sha256, picture |
| `images/<file>` (+ `.json`) | raw main picture, original file name |
| `listings/` | raw brand index and listing pages used for discovery (+ `.json`); `<brand>.done` marks a brand whose pages were all read in one pass |
| `combos/phone-combo-data.js` (+ `.json`) | raw combos list, bytes as received |
| `failed.tsv` | phones that could not be fetched, and why (latest failure each; cleared on success) |
| `parsed/brands.jsonl` | brand index: id, slug, name, devices declared, position, site-menu link |
| `parsed/pages.jsonl` | one per saved listing page: brand, page, devices, page bar, provenance |
| `parsed/devices.jsonl` | one per device, any year, rumors included: identity, announcement, specs from the blurb, derived kind, where it appears; absent fields omitted, never null |
| `parsed/datasheets.jsonl` | one per saved spec page: the spec table and the note above it, typed; unparsed fragments in `notes`/`other`, unknown rows in `unrecognized_rows` |
| `parsed/combos.jsonl` | one per phone of the combos list: capabilities whatever the operator, and per operator LTE CA, NR NSA, EN-DC combos; the matching GSMArena slug |

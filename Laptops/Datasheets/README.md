# Datasheets

Part of the `notebookcheck-datasheets` repository. A local snapshot of the raw pages of
[Notebookcheck](https://www.notebookcheck.net), kept byte-for-byte so that parsing can be redone
without new requests. It is the laptop counterpart of the `Datasheets/` subproject of
`gsmarena-datasheets` and reuses its structure and its network code: the SOCKS5 proxy support, the
polite transport, the Wayback Machine fallback, the standalone proxy checker.

**Where it is now.** The scraper retrieves two kinds of page: the Notebook Library index,
<https://www.notebookcheck.net/Sorting-by-manufacturer.2670.0.html>, the list of every device with
a review by manufacturer and series, and the page of each notebook that is asked for. A parser
turns the index into one document per entry (`data/parsed/library.jsonl`), and `../Prices/`
matches the idealo notebooks to those entries and lists the pages worth downloading
(`pages.tsv`, see Prices' README): only what idealo sells, unlike the phone project, which dumped
the whole of GSMArena first. A second parser turns each saved notebook page into one document
(`data/parsed/pages.jsonl`): the specifications as written and typed, the reviews, the scores.

```
Datasheets/
  src/
    scraper/               downloads the snapshot (standard library only)
      __main__.py          the entry point: uv run python -m src.scraper COMMAND
      cli.py               arguments, wiring, exit statuses
      discover.py          `discover`: the library index -> data/library/
      pages.py             `pages`: the page of each notebook asked for -> data/pages/
      parallel.py          `pages --workers N`: N downloads at once, a proxy each
      status.py            `status`: what is saved
      net.py               the sources and their policy (the site, Wayback, other); the
                           site-then-Wayback rule both commands use
      transport.py         one request: pacing, retries, proxies, gzip/zstd bodies
      socks5.py            SOCKS5 client, proxy list, urllib handlers
      rules.py             the Wayback acceptance rule
      checks.py            what is the library index / a block page
      store.py             atomic writes, provenance sidecars
      config.py            endpoints, paths, delays, headers
      errors.py            the exceptions that end a run
      util.py              log, time and hash helpers
    proxycheck/            standalone helper (not part of the scraper): keep only the proxies
                           of a list that work end to end, TLS certificate check included, and optionally a real page
                           (uv run python -m src.proxycheck FILE [--fetch URL])
    parsers/               offline parsers of the saved pages -> data/parsed/*.jsonl
      library.py           the library index -> library.jsonl, validated with library_models.py
      library_models.py    the Pydantic model of an entry (the JSON Schema comes from it)
      pages.py             the notebook pages -> pages.jsonl: orchestration, intro, images,
                           score, structured data, the text blocks, the checks, the command
      pages_specs.py       the specifications block: rows as written, typed reading, rebuild()
      pages_reviews.py     the reviews listed on a page, line by line
      pages_related.py     article lists, related articles, suggested devices
      pagetools.py         helpers shared by those (numbers, dates, taking text as placed)
      htmltree.py          a small forgiving HTML tree (standard library) with placed-text marks
      pages_models.py      the Pydantic model of a page document
      base_models.py       shared base model and field types
    schemas.py             writes schema/ from the models (--check: fail if out of date)
  schema/                  JSON Schemas of every output document (generated)
  tests/                   pytest suite (offline: scripted transports, a fake SOCKS5 server)
  data/                    the snapshot (not in git, see Output)
```

Managed with [uv](https://docs.astral.sh/uv/) (`pyproject.toml`, `uv.lock`; Python 3.10+),
started as a module from `Datasheets/`. The scraper and proxycheck use only the standard library;
the parsers need Pydantic.

## Scraper

```sh
uv run python -m src.scraper discover        # the library index -> data/library/
uv run python -m src.scraper pages FILE      # the pages a list names -> data/pages/
uv run python -m src.scraper status          # what is saved, from where
```

A saved page is never downloaded again unless you pass `--refresh` (the old one is replaced only
when the new download succeeds). Progress goes to stderr.

### Global options

They go before or after the command (`--offline discover` or `discover --offline`).

| Option | Effect |
|---|---|
| `--offline` | Never contact any endpoint; work only from files already saved. A command that needs a file that is not saved stops with status 3. |
| `--wayback-only` | Never contact notebookcheck.net: the page comes from the Wayback Machine only. Not allowed with `--no-wayback`. |
| `--no-wayback` | Never contact the Wayback Machine: the page comes straight from the site. Not allowed with `--wayback-only`. |
| `--socks5 FILE\|LIST` | Send all traffic through SOCKS5 proxies: a file with one `[user:pass@]host[:port]` per line (`#` comments and blank lines allowed, an optional `scheme://` is ignored, IPv6 as `[::1]:1080`) or a comma/space-separated list. The port defaults to 1080. See "Proxies". `uv run python -m src.proxycheck FILE` prunes a list to the proxies that work end to end, 256 at a time: TCP connection, SOCKS5 tunnel to www.notebookcheck.net:443, and a TLS handshake whose certificate verifies, which drops the proxies that intercept HTTPS; with `--fetch URL` (a notebook's page) the proxies that pass are also asked for that page and kept only if the real page comes back, which drops those the site blocks and those that return junk (`-o/--output`, `-t/--timeout`, `--tls-timeout`, `-b/--batch`, `--target`, `--tcp-only`, `--fetch`, `--fetch-timeout`). |

### `discover`

Downloads the library index and saves it as received, with a provenance sidecar.

1. The page is requested from notebookcheck.net (through the `--socks5` proxies, if given).
2. If the site blocks us (HTTP 403/429, a challenge page), fails (HTTP 5xx, after retries) or
   answers something that is not the library index, the **Wayback Machine** is used instead (not
   with `--no-wayback`): the newest of the last 3 captures that is the page, with its age kept in
   the provenance (`snapshot`, and why the site was not used in `live_note`; captures that were
   skipped are named in `wayback_skipped`).
3. With `--wayback-only`, step 1 is skipped.

If the site is blocking us and Wayback has nothing usable, the page is left for later and the
command exits with status 2.

### `pages`

```sh
uv run python -m src.scraper pages ../Prices/data/parsed/2026-11-29/pages.tsv --socks5 proxies.txt --workers 12
uv run python -m src.scraper pages 815767 https://www.notebookcheck.net/Acemagic-AX15.815767.0.html
```

Downloads the page of each notebook named and saves it as received (`data/pages/<id>.html`) with a
provenance sidecar (`<id>.json`). A target is a page address, its number (the id in
`Name.815767.0.html`: the site redirects any name to the real one) or a file listing them, the
first tab-separated column of each line (`#` comments and blank lines are skipped). There is no
default list: the library has 14,502 entries and only the ones idealo sells are wanted, which is
what Prices' `pages.tsv` lists, the pages of the matched products first.

1. A page is requested from notebookcheck.net (through the `--socks5` proxies, if given). It must
   say it is that notebook's page: its canonical link carries the id asked for (an address the
   site no longer knows is redirected to another notebook's page, which is not saved).
2. If the site blocks us, fails, or serves something else, the newest of the last 3 **Wayback
   Machine** captures that is that page is used (not with `--no-wayback`), with its age in the
   provenance, as for the index. With `--wayback-only`, step 1 is skipped. A site that blocks
   us keeps blocking for the rest of the run unless `--socks5` swaps the proxy: the remaining
   pages then come from Wayback, or are left for later.
3. A page that cannot be had is named in `data/failed.tsv` (id and reason) and the run goes on; a
   later success removes it. A page that needed the site while it was blocking us, with no
   capture to use, is *left for later*: not a failure, and the run ends with status 2.

**`--workers N`** (needs `--socks5`) downloads N pages at once, each worker on a proxy of its own,
each at the site's pace for its own address (`parallel.py`). When a worker's proxy is dropped
(dead, or blocked by the site) it takes the next proxy nobody used and asks again for the page it
was on; the run ends when the work is done or when every worker is out of proxies (status 2, what
is left is for a later run). Free proxies die within a few hundred requests, so this is how the
765 pages of the matching were downloaded: 12 workers on 77 checked proxies, 65 replacements, a
few minutes instead of 80.

Saved pages are skipped, so the same command resumes where it stopped; `--refresh` downloads them
again (the old page is replaced only by a new one that passes), `--limit N` stops after N pages.
At the site's pacing (6 s between requests, a little jitter) the 765 pages of the matching take
about 80 minutes, a page being 100-200 KB.

### Exit status

| Status | Meaning |
|---|---|
| 0 | Done. |
| 1 | Fatal error: no source gave a valid file, or contradictory flags or a malformed `--socks5` (a plain usage error of the argument parser exits with 2). |
| 2 | Rate-limited (HTTP 429 from the Wayback Machine, or the site blocking us with no capture to use, pages left for later), every `--socks5` proxy dropped: re-run later. |
| 3 | `--offline` needed a file that is not saved. |
| 130 | Interrupted (Ctrl-C). Saved files are kept. |

## Parsers

```sh
uv run python -m src.parsers.library     # the library index -> data/parsed/library.jsonl
uv run python -m src.parsers.pages       # the saved notebook pages -> data/parsed/pages.jsonl
uv run python -m src.parsers.pages 1244083 603237   # only these pages, writes nothing (a check)
uv run python -m src.schemas --check     # schema/ is up to date?
```

Offline (they never contact any endpoint). Every document is validated with its Pydantic model
before anything is written; a field the page does not give is omitted, never null.

**`library.jsonl`** has one document per entry of the index: `id` (the number in the page's
address, `Name.<id>.0.html`) and `url`, `name`, `manufacturer`, `series` (name, and id and url when
the heading links anywhere), `category` (as written: `Gaming`, `Office`, `Convertible`,
`Multimedia`, `Subnotebook`, `Workstation`, `Netbook`, `Handheld / UMPC`, `Desktop`, but also
`Smartphone`, `Tablet`, `Smartwatch`: the library holds every device that was reviewed), `date`
(the date under the name), `display_inches`, `gpu`, `cpu` (as written, with the architecture:
`Raptor Lake-H i7-13620H`), `weight_kg`, `rating_percent`, `reviews`, `ratings`. A value the page
calls `unknown` is absent. The details line is `date, screen, graphics, processor, weight`, with
the commas inside parentheses kept (`Mendocino (Zen 2, Ryzen 7020) R3 7320U`); an item that cannot
be told to be the graphics or the processor is kept in `other`.

On the 2026-11-29 page: **14,502 entries** from 125 manufacturers (3,975 phones, 573 tablets, 5
watches; 9,920 notebooks and the like), every one a link to a page of its own, no id listed twice,
no paragraph of the page left unread. About 10,000 of the entries are notebooks, 4,055 of them
listed from 2022 on. The page's own headline, "17753 notebooks found", is a figure of the whole
site: **the page lists 14,502 of them**, so `notebooks_found` in the provenance is not the number
of entries. The date of an entry is when it was listed (a 2018 notebook can show 2026), never
before the model came out, so the matching uses it only as a lower bound.

Exit status: 0 if all is well, 1 if validation failed (nothing written) or a problem was reported
(the file is written): the page does not match its sha256, a paragraph links to a page of the site
and is not an entry, an id is listed twice, an entry has no date.

**`pages.jsonl`** has one document per saved notebook page (`_schema: notebookcheck.page/1`), in
id order. A page has two layouts: the older one (title, a photo, the specifications) and a newer
one (252 of the 765) that opens with an intro block. Both then hold the specifications, the
average score, the reviews, a 'Comment' on the CPU and GPU, links to related articles and to
similar devices. What a document holds:

- `id`, `url`, `snapshot` (the day it was downloaded), `provenance` (the sidecar: `source`,
  `downloaded_at`, `sha256`, `bytes`, and the Wayback `snapshot`/`snapshot_url`/`live_note` when
  it came from there), `title` (the h1), `spec_id` (the number of the page's comparison button).
- `intro` (newer pages): the summary `text`, `author`, `published`, `translations` (the other
  language editions). `pros`/`cons`. `description`: the page's own paragraphs above the
  specifications.
- `images`: `teaser`, `photo` (beside the specifications) and `gallery`, with absolute `url`,
  `thumbnail`, `srcset`, `full_resolution`, `alt`, `caption`, `credit`.
- `specs`: `header` (device and series), `series` (name, id, url), **`elements`**, the rows of
  the block exactly as written: `label` (`Processor`, `Graphics adapter`, `Memory`, `Display`,
  `Storage`, `Connections`, `Networking`, `Size`, `Battery`, `Operating System`, `Camera`,
  `Additional features`, `Weight`, `Price`, `Links`, and on some pages `Mainboard`, `Soundcard`,
  `Amazon`, `Charging`, `Released`), `text` (spaces collapsed, `<br>` a newline), `links` (text
  and address as written) and `indicators` (the little bar next to a memory or storage size:
  fill and colour). Next to them the typed reading of the common rows, each present only when
  the text could be read: `cpu` (name, id, url, cores, threads, `max_ghz`, `pl1_w`, `pl2_w`),
  `gpu` (name, id, url, `vram_gb`, `core_mhz`, `memory_mhz`, `tdp_w`), `ram` (`size_gb`, `type`,
  `speed_mts`, `soldered`), `storage` (a drive per line: `text`, `size_gb`, `free_gb`),
  `display` (inches, aspect ratio, pixels, ppi, panel, glossy, refresh), `battery` (Wh,
  chemistry, cells), `weight_kg`, `power_supply_g`, `dimensions` (mm), `os`, `price` (amount,
  currency as written), `amazon_price`/`amazon_url`, `released`, `bluetooth`. The typed values are
  extras: the row's text is always there.
- `score` (average percent, label, votes, reviews, and the sub-scores line `ratings` with the
  line as written), `structured_data` (the schema.org blocks: `published`, `modified`,
  `description`, `author`, `images`, the rating).
- `reviews`: Notebookcheck's own (`own`), other sites' (`external`) and `foreign` ones, each with
  `title`, `url`, `source`, `rating_percent`, the flag (`language_icon`, `language`), the
  Translate link, `kind`/`availability`/`length`/`date` (dates are month first on the page and
  written ISO here), `text` (the excerpt), `verdict` (Positive/Negative summary), `ratings`,
  `video`, `archive_url`; a line that fits none of these goes to `other`.
- `comment`: the 'Comment' section under the reviews (CPU/GPU notes), paragraph by paragraph with
  its links. `related`: `device_name`, `series`/`series_name`, `articles` (news and reviews
  linked), `related_articles`, `similar_devices` (the sentence above the list as `group`, name,
  url, id, the grey specs line).
- `unplaced`: text no field took; absent when the page was read completely.

**Nothing silently dropped.** The parse is lossless by construction and checked three ways, for
every page, each time the command runs:

1. *The specifications are rebuilt* (`pages_specs.rebuild`, as the idealo specs parser does): the
   header and every `label`/`text` of the document, written back, must equal the text of the
   page's own markup read independently of the tree (regular expressions, not the parser), and
   the addresses of the links (in order) and the number of indicator bars must match.
2. *Every text node of the content* (the page's main column and the 'devices like this' list)
   is either taken by a field (the parser marks what it uses: whatever is left lands in
   `unplaced`) or is a structural word (`Specifications`, `Foreign Reviews`, `Source:`...).
3. *The document is searched for the text of the page*: a text of the content that is not found
   in the document's strings (numbers and dates compared as typed, short codes such as `DE→EN`
   or `80%` allowed to be split) is a problem. This catches a field filled from the wrong place.

What is not kept is the site's, not the notebook's: menus, footer, the ad slots, the social
buttons, the ajax lists of news (`introa_*`, loaded by script and empty in the saved page), the
scripts and styles, and the price-comparison widget (loaded by script, empty in the page).

On the 2026-11-29 pages: **765 pages, 11,480 specification rows**, every row kept, **0 text
unplaced, 0 review lines in `other`, 0 specifications that do not rebuild, 0 validation errors**.
6,307 reviews (237 own, 3,726 external, 2,344 foreign; 3,440 with a rating, 924 with a video, 686
with a verdict). 1,724 images (251 teasers, 1,050 photos, 423 gallery pictures), 762 pages with at
least one. Typed fields found where the row exists: cpu, gpu 765/765, ram 762/762, display
764/764, storage 739/739 (a drive's size only where the text gives one: 249 of 739),
weight 761/761, dimensions 759/759, battery 755/756 (the one without is `6900 mAh`), price
340/341 (the one without reads `0 2100`). Values are kept as the page has them, mistakes included
(a `1.00 inch` display, `DDR55` memory).

Exit status: 0 if all is well, 1 if validation failed (nothing written) or problems were
reported (the file is written): a page that does not match its sha256 or cannot be parsed, a
specifications block that does not rebuild, text not placed or not found in the document.

## How the scraper works

**Layers.** `cli` builds a `Net` over a `Transport` over an optional `ProxyPool`, and hands it to
the command. A layer only knows the ones below it. `Transport` sends one request politely; `Net`
knows the sources (which server, which headers, what a block looks like, what to do when a source
refuses); `discover` decides what to ask for and in which order; `rules`, `checks` and `store`
are plain functions with no network.

**The page.** The library index is big (about 5.8 MB, 14,502 entries on 2026-11-29). It is
recognised by its title (*Sorting by manufacturer*) and the *N notebooks found* line it carries;
the count is kept in the provenance. A block or challenge page ("Just a moment", "Too Many
Requests", "Access denied", "Attention Required") is small and recognised by its words.

**Politeness and retries.** One request at a time, throttled per kind of server (the site at
least 6 s apart, the Wayback index 2 s, its archive 4.5 s, with a little jitter). HTTP 5xx, and
network errors without `--socks5`, are retried with a 15 s, 30 s, ... backoff (4 attempts for the
site and Wayback pages, 2 for the Wayback index, which is only a lookup). Other HTTP errors are
not retried.

**Bodies.** The site is asked for gzip. The Wayback Machine replays a capture with the encoding
the site used when it was archived, whatever was asked: the newest captures of this page are
`zstd`, older ones `gzip`. gzip is always decoded; zstd where the standard library has it (Python
3.14+). On an older Python a zstd capture is reported as unreadable and the next capture is tried.

**Blocks.** A block is per IP. Without proxies a block ends the live attempts (the Wayback
fallback takes over, or the run ends with status 2). With `--socks5` it swaps the proxy (after a
30 s pause, so the whole list is not burnt in seconds) and asks again.

**Proxies (`--socks5`).** The standard library has no SOCKS5, so `socks5.py` implements the client
(no-auth and user/password) and plugs it into urllib; the proxy resolves host names. One proxy is
used at a time, in order. A network error is charged to the proxy and the request is retried at
once, on the same proxy the first time and on the next one once it is dropped. A proxy is dropped
immediately if it cannot be reached within 2.5 s, refuses the handshake, or fails the TLS
certificate check (a proxy that intercepts HTTPS is never trusted, and certificate verification is
never switched off); otherwise after two failed requests in a row. A dropped proxy is never used
again. These retries do not use up the request's attempts, so a run ends only when no proxy is
left (status 2). A proxy that answers CONNECT with "network/host unreachable", "connection
refused" or "TTL expired" works, the site does not: it keeps its place. A page that is not the one
asked for is more likely a proxy returning junk than what the site serves, so the proxy is dropped
and the request retried on the next one, up to 3 proxies. System proxy variables are ignored.

**Safety.** Every file is written through a `.part` file and renamed, so an interrupted write
never leaves a partial file. A page is saved only if it passes its check, and an unreadable
provenance file just means the page is downloaded again.

## Output (`data/`, not in git)

| Path | Contents |
|---|---|
| `library/sorting-by-manufacturer.html` | the raw library index, bytes as received (decompressed) |
| `library/sorting-by-manufacturer.json` | provenance: `source` (`live`/`wayback`), `snapshot` (the capture, for Wayback), `live_note` (why the site was not used), `downloaded_at`, `sha256`, `bytes`, `notebooks_found` (the page's headline figure, not the number of its entries) |
| `parsed/library.jsonl` | one document per entry of the index (see Parsers) |
| `parsed/pages.jsonl` | one document per saved notebook page: specifications, reviews, scores (see Parsers) |
| `pages/<id>.html` | the raw page of a notebook, bytes as received (decompressed) |
| `pages/<id>.json` | provenance: `id`, `url`, `source` (`live`/`wayback`), `snapshot`, `snapshot_url`, `live_note` and `wayback_skipped` (as for the index), `downloaded_at`, `sha256`, `bytes` |
| `failed.tsv` | the pages that could not be had as of the last run: `failed_at`, `id`, `reason` (removed when none is failing) |

The snapshot of 2026-11-29: from the site, 5,800,901 bytes (checked: the sha256 matches, the page
ends with `</body></html>`), 14,502 entries under a headline of 17,753. The Wayback fallback was run for real once
against this page, saving nothing: the newest capture (2026-08-01, zstd) decodes, passes the
check and announces 17,526 notebooks.

## Development

```sh
uv run black .                  # format
uv run pylint src tests         # lint: must report nothing
uv run pytest --cov             # tests; fails below 90 % coverage of src/
```

The tests never touch the network or `data/`: HTTP is scripted at the transport or `urlopen`
level, SOCKS5 is a fake server on 127.0.0.1, and time is a fake clock.

## Not done yet

- **No proxy list is kept in this repository**; `--socks5` and `proxycheck` are tested against
  fake proxies only, not against real ones.
- **The pictures are not downloaded** (the page's `images` give their addresses). The 765 pages of the 2026-11-29 matching are saved (0 failed).
- **A notebook's page may not be the whole story**: it holds the specifications and links to the
  reviews, which are other pages and are not downloaded.

# Prices

Part of the `notebookcheck-datasheets` repository. A snapshot of the **raw HTML** of the idealo.it
notebook catalogue (<https://www.idealo.it/cat/3751/notebook.html>), one file per listing page.
Pages are kept byte-for-byte as the server sent them, so parsing can be redone offline: the
parsers read the saved pages into typed JSON Lines and never touch them.

This is the notebook version of the `Prices/` subproject of `gsmarena-datasheets` (smartphones):
the scraper, the store, the plan and the product/page/slice parsers are the same code, with the
category changed; the description parser is new (notebooks have a labelled list of specs), and
sponsored tiles are handled (see below). The matching stage is new too, and points the other way
round: the idealo products are the catalogue, and they are matched to the entries of Notebookcheck's
library (`../Datasheets/`), to find which of Notebookcheck's pages are worth downloading.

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
    images.py       `images`: the product pictures from idealo's CDN -> data/images/
    config.py       category, years, delays, Chrome
    errors.py       the exceptions that end a run
  src/parsers/
    products.py     parses a snapshot -> data/parsed/<date>/{slices,pages,products}.jsonl
    tiles.py        one product tile of a page -> its fields; tells the sponsored tile
    specs.py        the description under the title ("Notebook AI, 16 Pollici, WUXGA, ...") <-> fields
    models.py       Pydantic models of the three documents (the JSON Schemas come from them)
    text.py         Italian numbers, whitespace
  src/matching/
    cli.py          `uv run python -m src.matching`: match, apply overrides, validate, write
    match.py        decides per product: matched, ambiguous or unmatched
    score.py        an entry's fit to a product: the name, then the facts both sides give
    pool.py         the Notebookcheck side: the library's notebooks, reduced to what is compared
    names.py        names as tokens; 'Gen 6' is 'g6', 'V 16' is 'v16'; brand words stripped
    overrides.py    reads overrides.tsv
    documents.py    what a match document says about a decision
    models.py       the match document (the JSON Schema comes from it)
  overrides.tsv     matches decided by a person (in git)
  src/common/       what the stages share
    paths.py        where the files are
    files.py        writing files all or nothing, the newest snapshot folder, JSON Lines
    tables.py       the cells and the text of the CSV table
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
uv run python -m src.scraper images             # the product pictures -> data/images/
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

## Matching to Notebookcheck

```sh
uv run python -m src.matching                          # the latest parsed snapshot
uv run python -m src.matching --snapshot 2026-11-29
```

`--library PATH` and `--overrides PATH` point it at other inputs (defaults: `../Datasheets/data/parsed/library.jsonl`,
`overrides.tsv`).

Offline: reads `data/parsed/<date>/products.jsonl` and `../Datasheets/data/parsed/library.jsonl`
(the parsed Notebookcheck library: `uv run python -m src.parsers.library` in `Datasheets/`; the two
subprojects meet at that file, not at imports), and writes `matches.jsonl` (one document per product,
`schema/match.schema.json`), `matches.csv` (the same as a table, with the idealo name, link and
price next to the Notebookcheck entry and its link) and `review.tsv` and `pages.tsv` next to them.

**The direction.** The phone project dumped the whole of GSMArena and matched the two. Here only the
Notebookcheck pages of notebooks that idealo sells are wanted, so the matches are what plans the
download: many idealo products (a notebook in several memory sizes, colours and retail codes) point
at one Notebookcheck page, and most Notebookcheck entries are no product's.

**What is compared.** The pool is the library's notebooks: every entry but phones, tablets and
watches, listed from 2022 on (the library's date is when an entry was listed, never before the model
came out). A product is scored against the entries of its brand (`GigaByte` is `Gigabyte` and
`Aorus`):

- *name* (`score.py`): how much of the entry's name the product's name holds. A word with a digit
  (`e14`, `g6`, `16`) or one that names many models in the library (`yoga`, `elitebook`) counts 1,
  another word half. What the product's name lacks of the entry's costs the same; model-like words
  the product has and the entry does not cost 0.7; an order code or a platform suffix the product
  lacks (`21M3002KGE`, `15AMN7`, Lenovo's bare `AMN`) costs only 0.3; a year, `Intel`, a memory size
  cost nothing. Spellings of one thing are made equal first (`Gen 6`, `Gen6` and `G6`; `V 16` and
  `V16`; `Book 5` and `Book5`; `13.8` and `13,8`; `2-in-1`; Lenovo's `Legion 5 Pro` and `Legion Pro 5`; Dell's `DDC15250` and
  `DC15250`; the `a` of `Slim 5a`, which means AMD, becomes a word `amd` of its own), and the configuration after a comma
  in Notebookcheck's name (`Lenovo IdeaPad 3 15ITL6, i3-1115G4`) is dropped. A retail code in both
  names is +3; codes that are the start of one another (`GU605` and `GU605CW`, `1WH` and
  `1WH93FRC64AH`) are the same word, worth +1.5, unless the longer only adds a letter (`PHN16`
  and `PHN16S` are two models).
- *facts both sides give*: screen size (within 0.5", +1.5 if within 0.15"; a conflict is −3),
  processor and graphics (+1.5 and +1 when they name the same chip, −1 and −0.5 when not:
  Notebookcheck reviewed one configuration of a model and idealo lists them all, so these are soft
  facts; `M5`, `M5 Pro` and `M5 Max`, and `RTX 5070` and `5070 Ti`, are different chips), weight
  (±12%). And of the names themselves, which a model does not change: the *generation* (`G4` and
  `G5`, HP's `G1i` and `G1a`, and the one a Lenovo platform ends with: `15IRX10` is Gen 10), the
  short *model word* (`L14` and `T14`, `M5` and `M6`, `Laptop 6` and `Laptop 7`, `EliteBook 6` and
  `ProBook 4`), the *model number* (`460` and `465`, `5550` and `5531`), the *model code* (`B5605`
  and `B5602CBA`: the number names the model, so `TMP416` is Acer's `P416`, and `…000` writes a
  whole family), the *variant* (the number after the dash: `TMP215-75` and `TMP215-55` are two
  models, `AG16-71` and `AG16-71P` one), a *year* if both have one (−1.5), and *whose platform* it is: Lenovo's `IRU` and
  HP's `G1i` are Intel's, `AMN` and `G1a` AMD's, an `(Intel)` in the name too, against the
  product's processor (−2.5). Three more are only ever a conflict, and a hard one: the *product
  line* (`Pro`, `Max`, `Plus`, `Premium`, `360` that one name has and the other has not, unless a
  code both names have says it is one notebook; or a line word of each: `ZBook Fury` and `ZBook X`,
  `Thin` and `Katana`, `Vector` and `Raider`; after a processor, `Ryzen AI 7 PRO`, these words are
  the chip's, not the model's), the *platform* (the product's processor is AMD's, Intel's or
  Qualcomm's and Notebookcheck's `cpu` is another's, when both names have a code that says which
  platform it is, ASUS's `G814PM` and `G814JZR`, Acer's `-I51` and `-Q51T`, and the two do not belong
  together; a name with no such code, Dell's `Pro 15 Essential` on Intel and on AMD, leaves the
  processor soft, and so do Dell codes that differ in the last digit, `PB16255` and `PB16250`: one
  chassis) and the *size* a Lenovo platform code carries (`16AHP9` is for a 16" screen). A prefix
  code is the same word as the longer one (`b12v` and `b12ve`), but is never worth more than the
  entry that has the very code.
- A fact only one side gives is not counted. Every figure that went into a score is kept in the
  document as `facts`, `left_over`, `missing` and `code`.

**`status`**: an entry that a model-keeping fact rules out (screen size, generation, model word or
number, code, variant, platform, year: the *hard* facts) is never offered, whatever else fits; of the others
the best is `matched` when its name is good (at least 1.5, the codes both names have counting) and
its score at least 3, and it beats the first rival by 1. A rival is an entry that is another model
(a second review of the same one, a configuration of it, `UX5406` and `UX5406 Core Ultra 9`, are
not; the platforms of Lenovo, `14APH9` and `16AHP9`, `15ABR8` and `15IRH10`, are two models) with a name no more than 1 worse than the best's. A name that is the whole of the entry's, with
at most a code or a platform missing, is a match without the score (a processor that Notebookcheck
did not review is no reason). `confidence` is `high` when the entry's whole name is in the product's,
the score is at least 6, the name 2.5, the lead 2 and no fact disagrees at all. `ambiguous` is a
close call (the best entries are in `candidates`); `unmatched` has `reason` `no_candidate` (no entry
of the brand shares a word, as for brands Notebookcheck does not have) or `low_score` (the entries
that came close are another model: they are kept in `candidates`, and in `review.tsv` when they
scored 3 or more). The facts choose between names, they do not make one: two 14-inch notebooks with
the same chip agree on every fact, so a poor name is never a match.

**Overrides.** `overrides.tsv` (in git) holds what a person decided: `idealo_id`,
`notebookcheck_id` (the number in the page's address) or `none`, a note. It always wins, and keeps
the answer across snapshots. Work through `review.tsv` (ambiguous products and near misses), add
lines, run again. 110 of the lines are a later pass (2026-11-30) over the medium matches (96 by processor maker, 14 dropped by hand): a product whose processor maker (Intel, AMD, Qualcomm, MediaTek) is not the one of the Notebookcheck page it was matched to is another platform of the model, so it is `none`. The first sixteen are the 2026-11-29 review: the `ThinkBook Plus G6 Rollable`
(its screen is 14" folded, 16.7" unrolled) and the `Yoga 7 14` of code 83JQ (Notebookcheck's
`Yoga 7 2-in-1 14ILL10`, with the same chip, graphics and weight) are the same notebooks under a
name or a screen size the matcher cannot read; a `Legion 7 Pro 16` (83F5) is another configuration
of the reviewed `Legion Pro 7 16IAX10H`; two `ThinkBook 14 2-in-1 G6` are not the clamshell they
were matched to, and Notebookcheck has no page for them; seven `Surface Laptop 6 13.5` have none
either (it has the later `Surface Laptop 13`). A screen of the library under 9" that is
not a handheld is a typing error of the page (`HP EliteBook 865 G11` is 1.0") and is not used.

**On the 2026-11-29 snapshot** (3,078 products against 4,055 notebooks of the library):

| | products | |
|---|---|---|
| matched | 1,946 | 837 high confidence, 1,102 medium, 7 decided by a person |
| ambiguous | 297 | close calls: no processor to choose with and several variants of the model (`Dell 16` and `16 Plus`, `Book 6 Edge` and `Ultra`, the platforms of a ThinkBook) |
| unmatched | 835 | 119 decided `none` by a person (overrides); 36 with `no_candidate`: 29 from brands Notebookcheck does not list (Captiva, Ninkear, Ankermann, GPD, ...), 5 Medion (Notebookcheck lists Medion: Erazer products are matched) and 2 ASUS; the rest have a near entry that is another generation, size, platform or line |

The 1,946 matched products point at **638 distinct Notebookcheck pages**; the best two candidates of
the ambiguous products add 129 more (767 together; only candidates that scored 3 or more, and the
alternatives offered are the entries that are another model before a second review of the best), against 14,502 entries in the library. Apple's
241 of 258 products collapse into a few dozen pages; Lenovo, ASUS, HP and Acer matched 519, 297,
253 and 146 of 964, 377, 483 and 234.

**How far to believe it.** (The percentages in this paragraph were measured on 2026-11-30, before the last re-run moved about a hundred products from matched to unmatched; they were not recomputed.) There is no ground truth, so the figures that were *not* used to
choose the match are the check. On the matched products the screen size agrees for 100%, the weight
for 98%, the processor for 64% and the graphics for 70%; for random notebooks of the same brand
they agree for 37%, 33%, 5% and 3%. The 837 high-confidence matches agree on every fact; the medium
ones differ in processor and graphics (41% and 50% agree) because Notebookcheck reviewed another
configuration of the same model, and agree on everything a model keeps (screen size 100%, weight
97%). The unmatched and the products that went from ambiguous to unmatched were read by hand:
their nearest entries are other generations, sizes or lines (`G2i` and `G1i`, `14"` and `13.3"`,
`Book 6` and `Book 4`, `M6` and `M5 Pro`, `E14 G8` and `G7`). Not checked by hand: the choice between two reviews of one model (the newer is taken), and the
1,102 medium matches that the review below did not change.

**Second review (2026-11-29, after an independent check).** Every answer the re-run changed was
read: 29 matched became unmatched, 41 ambiguous, 34 pointed to another entry; 39 ambiguous and 4
unmatched became matched. Found: matches across vendors (an AMD ROG Strix G18 `G814PM` on the
Intel `G814JZR`, Zenbook `UX3480AA` on the Snapdragon `UX3480QA`, Vivobook S16 `M3607GA` on
`S3607QA`, ExpertBook `BM1503CDA` on `B1503CVA`, Acer `SFSP14-I51` on `-Q51T`): the 17 ASUS and Acer ones whose
names carry a platform code are refused; the 94 left are the same marketing name on two platforms (Dell
`Pro 15 Essential`, Surface Laptop 7, Lenovo `E14 G5`, Medion Erazer) and stay matches with a
processor that disagrees, which is fine for the page. Product lines taken for one another: 8
`ZBook Fury G1i 16` on `ZBook X G1i 16` (Notebookcheck has no Fury 16), `Thin 15` on `Katana 15`,
`Vector 16` on `Raider 16`, `Dell Pro Max 14` on `Pro 14`, `Galaxy Book 3 15` on `Book3 360 15`,
`Book5 Pro 360` on the one without `360`: refused or moved to the right line. Lenovo's size and
platform words counted as configuration (a 14" `Yoga 7` on a `16AHP9`, `IdeaPad Slim 3 16` on a
`15IRH10`): the size decides now, and the 40 products whose platforms cannot be told apart (`Slim 3
15`, `LOQ 15`, `Legion 5 15`: only the machine type tells `15IRX9` from `15IRX10`, and the library
does not hold it) are ambiguous, no longer the newest. The `Pro` of `Ryzen 5 230 Pro` hid the model
word of `Dell Pro 16 Plus PB16255`, matched to the consumer `Dell 16 Plus`; it is now `Dell Pro 16
Plus PB16250`. Left as they are: `Titan 18 HX Dragon Edition` on `Titan 18 HX AI` (same code
family), Dell's Intel and AMD pairs of one chassis, and the `Chromebook CX3402CBA`, now unmatched
(the library has only the `Plus`).

**What was found by reading the ambiguous and unmatched.** The first version matched 1,540 products
and left 911 ambiguous; reading them showed what the matcher was missing (equivalent entries counted
as rivals, platform codes that carry a vendor and a generation, codes that are prefixes of one
another, an exact name rejected for a soft fact) and, from the other side, what it let through (a
model number or a code that differs, `Laptop 6` for `Laptop 13`, a poor-name entry with good facts).
Each is now a rule above with a test; a re-run of the matches that are no longer made was read too.

**Final review of the unmatched** (before the datasheets are downloaded). All of the then 696 were grouped by
family and read, and the ones whose name fits an entry but a fact rules it out were listed with the
fact. Almost all are what they look like: 2025-26 generations that Notebookcheck has not reviewed
(ThinkPad L14/L16/T16/P16s Gen 5-7, `EliteBook 8 G2i`, `ProBook 4 G1a 16` when only the 14 is there,
`Galaxy Book6 Pro 14` when only the 16 is, the `MacBook Pro 14 M6`) or brands it does not list. The
review found and fixed: a library screen of 1.0" that ruled out `HP EliteBook 865 G11`; an Acer
order code (`53WX`) read as a model word; the series written in two orders (`Legion 5 Pro` and
`Legion Pro 5`, 12 products) and the AMD `a` (`IdeaPad Slim 5a` for `Slim 5 14AGP11`, 9 more);
Dell's `DDC15250`; and, the other way, ten Acer matches made to another variant of the family
(`TMP215-75` for `TMP215-55`, `SFL16-31` for `SFL16-51M`), now refused. Left as they are: families
with no variant to tell them apart (`MSI Thin 15 B13` against five `B13`/`B12` entries), and the
5 Lenovo `Legion 7a`/`Yoga 7a` products that are now ambiguous because a `Legion 7` and a
`Legion 7a` of the same size are both in the library.

**`pages.tsv`** (written next to `matches.jsonl`) lists the Notebookcheck pages to download:
`# url, nbc_id, why, products, name`, the pages of matched products first (the ones the most
products point at first), then `candidate` pages (the best two entries of the ambiguous products
that scored 3 or more). On 2026-11-29: 638 + 129 = 767 pages. `Datasheets` reads it as it is:
`uv run python -m src.scraper pages ../Prices/data/parsed/2026-11-29/pages.tsv`.

## Pictures

Notebookcheck's pages give no usable photo, so the product picture is idealo's. After the parsers:

```sh
uv run python -m src.scraper images [--snapshot DATE] [--refresh] [--limit N] [--delay S]
```

For each product of the parsed snapshot it downloads the larger picture (`image.url_2x`, else
`image.url`; about 300x250 JPEG, 5-20 KB) from `cdn.idealo.com` and saves it as served in
`data/images/<idealo id>.jpg`, with `<idealo id>.json` beside it (`url`, `extension`,
`content_type`, `downloaded_at`, `sha256`, `bytes`). The CDN is plain storage, not the protected
site: no browser, no proxy, 0.3 s between pictures. A saved picture is skipped unless its address
changed or `--refresh` is given (the old file is replaced only by a real image: a block page or
anything not starting like a picture is refused); HTTP 5xx and network errors are retried after
5, 15 and 45 s. A picture that cannot be had is named in `data/images/failed.tsv` and the run goes
on; the exit status is 1 if any failed, and running the command again retries them.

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
`parsed/<snapshot>/` is complete. The 2026-11-29 snapshot is 143 files of about 90 MB, and `parsed/` adds 7. `data/images/` (6,156 pictures written by `images`) lives in the same `data/` folder.

## Slices: the 14-page limit

One listing is **14 pages × 36 tiles = 504 tiles at most**. The category says "6.451 prodotti"
and its pagination bar ends at "112", but any page from 15 on is answered with page 1 (checked:
page 14 is page 14, page 15 is page 1); the scraper reads that as the end of the listing, not as a
failure. So the catalogue is read in slices that each fit:

- **Years.** Only the notebooks introduced in 2023–2026 (the "Introduzione sul mercato" filter)
  are wanted: 3,080 products on 2026-11-29 (used products hidden).
- **Brands.** One slice per brand ("Produttore") with the four years selected: 30 brands on
  2026-11-29, which add up to exactly the 3,080 tiles of the four years (3,078 distinct products: two,
  `210622314` of HP and `206341923` of Lenovo, are listed twice in their slice, the listing shifting
  between two page loads; `products.jsonl` has each once). A brand announcing more than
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
  from the srcset), so that is what `products.jsonl` keeps; `images` (below) downloads them.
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
The full fetch and a parse of a whole snapshot were run afterwards (2026-11-29: 30 brands, 33
slices, 3,078 products).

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

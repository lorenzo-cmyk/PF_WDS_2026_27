# Laptop Finder

Part of the `notebookcheck-datasheets` repository, next to `Datasheets/` (Notebookcheck's pages, parsed) and `Prices/`
(the idealo.it notebook catalogue and its match to those pages): the laptop counterpart of the phone project's
`Phone-Finder/` (`gsmarena-datasheets`). A web app for choosing a laptop from our own catalogue: **the Notebookcheck
datasheets that have a price on idealo.it, 638 laptops on the 2026-11-29 snapshot** (the pages the matching tied at least one
of idealo's 1,946 matched products to). Three surfaces, as in Phone Finder: the **catalogue**, the **datasheet**
(`/laptop/<slug>`) and the **chat**. Only the dataset's values are shown; a missing value reads "Not listed".

**Two sources, each for what it is good at.** Notebookcheck alone gives the name, the brand, the datasheet (every
technical fact: the unit Notebookcheck tested), its category and so the uses. idealo.it gives **prices, offers, links and
pictures**, and for each product the configuration it states (RAM, storage, system): a datasheet matches several idealo products (a configuration, a colour, an edition: the "versions"), and the cheapest is
the laptop's price and its picture. Under the price, the datasheet's "Versions on idealo.it" has one line per idealo product,
cheapest first, with its name as idealo writes it and, when idealo states them, its RAM, storage and system (the datasheet itself stays Notebookcheck's), its
lowest price and number of offers, and, opened, a link to its page on idealo.it (a product the matching was less sure of says so). The
line the price above comes from is marked and always shows. The catalogue (cards, table, filters, sort) shows the cheapest alone. A
laptop with no Notebookcheck page is **not in the catalogue**: idealo's ambiguous (297) and unmatched (835, 119 of them dropped by a person in `overrides.tsv`) products are left out.

This README starts with the design (what is reused, what changes, how the data gets here) and then documents the app.

## Design

### What is reused as it is

A copy of `Phone-Finder/` (same layout, same stack, same conventions), renamed and adapted, so everything that is not
about phones works as it does there:

- the stack: a Python library (`laptopfinder/`: catalogue, DuckDB read-only store, assistant, regression suite) with a
  FastAPI app on top (`app/`), and a Next.js frontend built from the same design system (`src/frontend/design/`, byte for
  byte the phone project's: the components are reused, see "The design system" below);
- the catalogue mechanics: faceted filters (each control's counts and histogram apply every other filter), slider scales
  shared by both sides (`src/shared/scales.json`), search with "did you mean", `relax` for the empty state, 24 per page,
  cards and table views, the datasheet's "At a glance" meters;
- the assistant: the Pydantic AI loop, `describe_schema` / `get_datasheet` / `run_sql` on a read-only DuckDB, the UI
  tools (`show_picks`, `compare`, `show_table`, `show_meter`, `show_chart`, `ask_range`, `ask_choice`,
  `suggest_followups`), the streamed chat events, the limits, the logs and privacy rules, the prompt caching, the
  scripted stub that answers without a key, and the regression suite;
- providers (OpenRouter, Alibaba Model Studio, Ollama, OpenCode Go), sessions, the request limits, the `.env`.

### What changes for laptops

| Phone Finder                                   | Laptop Finder                                                                                                    |
| ---------------------------------------------- | ---------------------------------------------------------------------------------------------------------------- |
| Unit: a GSMArena datasheet (many idealo SKUs)  | The same: **a Notebookcheck datasheet**, its idealo products are the versions under the price                    |
| Versions: memory configurations (RAM, storage) | Versions: idealo's products by name, with the RAM, storage and system idealo states for each; no Amazon.it extra |
| Axes: chipset, camera, battery mAh, charging…  | CPU class, GPU class, RAM, storage, screen size and refresh, weight, battery Wh, system, ports                   |
| Use: none                                      | **Use**: gaming, creator, ultraportable, office, 2-in-1, Chromebook (rules on specs, below)                      |
| Sort: newest first                             | Sort: offers (default), price, performance, battery, screen, weight, RAM, storage, refresh                       |
| Network combos, "New" badge, year filter       | Gone: laptops have no combos and no release date                                                                 |
| Knowledge prompt: camera and chipset rankings  | Knowledge prompt: how to read the classes and uses, and what our data cannot say (no benchmarks)                 |

**CPU and GPU classes.** Our data has no benchmark scores: Notebookcheck's pages name the processor and graphics and
link their benchmark pages, which are not downloaded. So performance is a **class from 1 to 4 read off the model name**
(`laptopfinder/classes.py`, every rule a regular expression): processor 1 Basic, 2 Mainstream, 3 Performance, 4 Top
(Core Ultra 5 / Ryzen 5 / Apple M are 2, the 7s 3, the 9s and the HX parts of a 7 or 9 4; the HX parts of a 5 and the
low-power 9s, Core Ultra 9 V and Ryzen AI 9 without HX, 3…); graphics 1 Integrated, 2 Entry dedicated, 3 Mid
dedicated, 4 High-end dedicated (RTX xx50 is 2, xx60 and xx70 are 3, xx80 and up 4; Apple's graphics follow the chip;
the strong integrated ones are 2, Radeon 8050S and Intel Arc B390, and 3, Radeon 8060S).
It orders a Core Ultra 9 above a Core Ultra 5 and says nothing within a class; the filters, the table's sort
(`perf` = CPU class + GPU class) and the assistant all use it, and say that it is the app's own. Real scores would need
Notebookcheck's CPU and GPU benchmark pages downloaded (an open question, below).

**Uses** are rules on the specs, one per use, a laptop can suit several (`classes.use_cases`): gaming = a mid or high-end
dedicated GPU, or Notebookcheck's Gaming category; creator = 16 GB of RAM or more and a dedicated GPU (class 2+), or an
Apple Pro/Max chip, or a 2.5K+ or OLED screen with a Performance or Top processor; ultraportable = 1.4 kg or less on a
screen of 14.5" or less; 2-in-1 = Notebookcheck's Convertible category, Chromebook = a Chrome OS machine; Workstation also counts as creator and Subnotebook as ultraportable; office = whatever is not gaming.

**Italian prices.** Every price is idealo.it's lowest, in euros, on the snapshot's day (the datasheet's price note says
which, and links to the product's idealo page when we have its URL: 1,841 of 3,078 do). Prices change daily: the dataset
is a snapshot and is rebuilt from a new one.

### How matched, ambiguous and unmatched products are handled

Only products the matching tied to a page appear (as versions). **Ambiguous** and **unmatched** products are not shown at all:
they have no datasheet, and idealo's specs are "a poor source for technical ones" (as in Phone Finder). Each version carries the
matching's confidence: of the 1,946 products, 1,102 were matched with **medium** confidence (name and sizes agree, not every detail)
and 291 of the 638 laptops have only medium products. They are kept, because the price is what the product gives, but the version's
listing says "Medium-confidence match", and the assistant knows (`skus.match_confidence`). Reviewing and promoting the good ones
(`Prices/review.tsv`) is what makes a price firmer.

**Versions and the tested unit.** A page is one tested unit, and one page stands for many idealo products (up to 44, 390 laptops have
more than one): processor, RAM and storage vary between them, and idealo's data is not used to say which. The datasheet's specs, the
filters and the sorts are the page's, so the RAM and storage rows are the tested unit's (Notebookcheck often lists the storage as just
"M.2 PCIe": 209 of 638 laptops have a size). The price is the cheapest product's whatever its configuration, "from" as on phones.

### The data pipeline

```
Prices/data/parsed/<date>/products.jsonl   idealo products: price, offers, specs, picture         ┐
Prices/data/parsed/<date>/matches.jsonl    product -> Notebookcheck page id, status, confidence    ├─ python -m laptopfinder.build (offline)
Datasheets/data/parsed/pages.jsonl         Notebookcheck pages, lossless (schema: Datasheets/schema) │
Prices/data/images/<idealo id>.jpg         idealo's product pictures                               │
Datasheets/data/parsed/library.jsonl       Notebookcheck's category and manufacturer               ┘
                                                  │
                                                  ▼
Laptop-Finder/data/laptops.jsonl           one record per laptop (below), read once by the backend
Laptop-Finder/data/images/<id>.jpg         the cheapest product's picture of each laptop (copied from Prices)
```

`uv run python -m laptopfinder.build` (in `src/backend`) reads, read-only, the newest snapshot of Prices, Datasheets'
`pages.jsonl` and `library.jsonl` (Notebookcheck's category) and Prices' pictures, and writes the two paths above; it needs no network and no Ollama. The backend reads
only `data/` (it refuses to start without it) and never the inputs. `data/` is not in git: like the other folders' data it
goes to S3 (`scaleway:gsmarena-dump/notebookcheck-datasheets/Laptop-Finder/data`), and the demo VM gets it
from there. After a new Prices snapshot or a new parse of the pages: run the build, then restart the backend.

A record of `laptops.jsonl` (`laptopfinder.laptop/1`; optional fields are left out, never null):

```
id (the Notebookcheck page id), slug, brand (Notebookcheck's), name (without the brand), full_name (the page's title)
idealo      the product the price comes from, the cheapest one the matching is sure of: {id, url?, price, offers, snapshot}
skus        [{id, name, url?, price, offers, method, confidence?, config?: {ram_gb, storage_gb, storage_kind, os, os_family}}]  cheapest first: idealo's products, name as idealo writes it
specs       the datasheet's: cpu {name, vendor, class, cores?, threads?, max_ghz?}   gpu {name, kind, class, vram_gb?}
            ram {gb, type?}   storage {gb, kind}   display {inches, aspect_ratio?, width_px?, height_px?, ppi?, panel?, glossy?, refresh_hz?}
            weight_kg   battery {wh?, chemistry?, cells?}   dimensions?   os   bluetooth?
os_family   Windows | macOS | ChromeOS | Linux | None          use  [gaming, creator, ultraportable, office, 2in1, chromebook]
category    Notebookcheck's (Gaming, Office, Multimedia, Subnotebook, Convertible, Workstation), when it has one
notebookcheck  {url, title, rows: [{label, text}], score?, pros?, cons?}
image?      "<id>.jpg" in data/images
```

**The dataset on 2026-11-29:** 638 laptops (all with a price, offers, a datasheet and a picture) and their 1,946 idealo products
(390 laptops have more than one, up to 44); 509 laptops have a Notebookcheck score, 620 the battery in Wh, 584 a refresh rate, 209 a storage
size; 406 have a link to the cheapest product's idealo page.

## Run it

A demo for a few hours, started by hand, as Phone Finder. Everything the browser asks for (the catalogue, datasheets,
pictures and the chat stream) goes through the Next.js server, the only thing that listens on a public address: the backend
stays on `[::1]:8085` (`127.0.0.1` on a machine without IPv6). The dataset is read once, when the backend starts.

**1. Dataset.** From `src/backend`, once and after every new Prices snapshot (offline, a few seconds):

```bash
cd src/backend && uv sync && uv run python -m laptopfinder.build
```

**2. Settings.** Copy `.env.example` to `.env` here (untracked): the backend and the frontend both read it. The variables
are Phone Finder's with the `LAPTOP_FINDER_` prefix (`PROVIDER`, `MODEL`, `TURN_TIMEOUT`, `DATA_COLLECTION`, `ZDR`, `HOST`,
`PORT`, `API_HOST`, `API_PORT`, as there), `OPENROUTER_*`, `ALIBABA_*`, `OPENCODE_*` and `OLLAMA_BASE_URL`, plus:

| Variable                   | What                                                                                       | Default                                   |
| -------------------------- | ------------------------------------------------------------------------------------------ | ----------------------------------------- |
| `LAPTOP_FINDER_DATA_DIR`   | The built dataset: `laptops.jsonl` and `images/`. Read by the backend; required.           | `Laptop-Finder/data`                      |
| `LAPTOP_FINDER_PRICES_DIR` | The build's input: Prices' `data/parsed/` (the newest `<date>/` with products and matches) | `../Prices/data/parsed`                   |
| `LAPTOP_FINDER_PAGES`      | The build's input: Datasheets' `pages.jsonl`                                               | `../Datasheets/data/parsed/pages.jsonl`   |
| `LAPTOP_FINDER_IMAGES`     | The build's input: Prices' pictures                                                        | `../Prices/data/images`                   |
| `LAPTOP_FINDER_LIBRARY`    | The build's input: Datasheets' `library.jsonl` (Notebookcheck's category)                  | `../Datasheets/data/parsed/library.jsonl` |
| `LAPTOP_FINDER_SCALES`     | The slider scales and thresholds shared with the frontend                                  | `src/shared/scales.json`                  |

Without an API key for the provider (and, for every provider but OpenRouter, a model) the chat answers with the
scripted demo (the welcome says so).

**3. Backend** (Python 3.12+, managed with [uv](https://docs.astral.sh/uv/); `uv.lock` pins the dependencies):

```bash
cd src/backend && uv run laptopfinder-api
```

**4. Frontend** (Node 20.12+), in another terminal:

```bash
cd src/frontend && npm install && npm run build && npm start
```

Then open `http://localhost:8080` (or `<LAPTOP_FINDER_HOST>:<LAPTOP_FINDER_PORT>`).

### Development

`npm run dev` instead of build and start, and `uv run uvicorn app.main:app --reload --host ::1 --port 8085` instead of
`laptopfinder-api`. Tests (no network, no key, no Ollama; the assistant runs on scripted stand-in models, and the backend's
tests build their own small dataset from made-up inputs, `tests/synthetic.py`, never from the real data):

```bash
cd src/backend && uv run pytest --cov
cd src/frontend && npm run coverage
```

Both fail below 90% coverage. No file is longer than 1,000 lines (`tests/test_repo.py` checks every text file).

```bash
cd src/backend && uv run black laptopfinder app tests && uv run pylint laptopfinder app tests   # line length 120, as Phone Finder
cd src/frontend && npm run check                                                           # prettier (120), eslint, tsc, tests
```

## Backend API

The responses are Pydantic models (`src/backend/app/schemas.py`): FastAPI checks every response against them and they are
written to `src/shared/openapi.json`, from which the frontend's types are generated. After changing a model:

```bash
cd src/backend && uv run python -m app.openapi && cd ../frontend && npm run api-types
```

| Endpoint                   | What                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                              |
| -------------------------- | ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `GET /api/laptops`         | Catalogue search. Filters `q` (brand, model, processor and graphics names, spaces and punctuation aside), `price=lo-hi`, `brand=a,b`, `chip=a,b` (processor maker), `use=a,b`, `os=a,b`, `screen=lo-hi`, `weight` (kg, at most), `battery=lo-hi` (Wh), `refresh`/`ram`/`storage`/`cpu`/`gpu` (at least; `cpu`/`gpu` are classes 1–4), `f=dgpu,oled,usb4,hdmi,card,wifi7`; `sort` (`offers` default, `price`, `perf`, `battery`, `screen`, `weight`, `ram`, `storage`, `refresh`) and `dir`; `page` (24 per page); `items=0` for counts only. Returns card props and table cells, facets computed on the filtered set, `relax`, `facets.missing` and `didYouMean`. |
| `GET /api/laptops/{slug}`  | The datasheet: header, price note and idealo link, the Notebookcheck link (`reviewUrl`), `versions` (the configurations priced on idealo.it, each with its products), At a glance (six or three meters: price, weight, screen, battery, RAM, storage), the groups (Processor, Graphics, Memory and storage, Display, Body and system, Connectivity, Notebookcheck's review). 404 when the slug is not in the catalogue.                                                                                                                                                                                                                                           |
| `GET /api/cards?slugs=a,b` | Card props for the chat's picks.                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                  |
| `GET /api/chat/info`       | `{"mode": "stub"}` while the scripted demo answers, else `{"mode": "llm", "model": ...}`.                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                         |
| `POST /api/chat`           | The chat turn as Server-Sent Events (400 not JSON, 413 over 16 KB, 422 not a valid turn).                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                         |
| `GET /api/health`          | `{ok, laptops, skus}`                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                             |
| `GET /images/{file}`       | The dataset's pictures (cached for a day).                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                        |

Rules that live in the backend: EUR prices only, rounded (`€1,349`); slider stops and 32-bin histograms on the non-linear
scales (`src/shared/scales.json`: price, battery in Wh, screen, weight in kg); thresholds for RAM, storage, refresh rate
and the two classes; At a glance is three or six meters; a filter on a spec leaves out laptops without that value and
`facets.missing` says how many.

## The assistant

`src/backend/laptopfinder/` is a plain Python library; the API, the regression suite and scripts import the same `Assistant`.

```
laptopfinder/build.py      the offline dataset build (above)
laptopfinder/classes.py    CPU and GPU classes, system family, uses
laptopfinder/catalogue.py  the catalogue in memory: filters, facets, histograms, sort, search, datasheet
laptopfinder/format.py     the small formatters (numbers, cards, table cells)
laptopfinder/datasheet.py  a record as the datasheet's groups of rows
laptopfinder/store.py      DuckDB, in memory: tables laptops (flat facts, same definitions as the filters), skus (idealo products:
                           configuration, price) and datasheets (full nested records). Read-only enforced in code.
laptopfinder/components.py the UI the assistant can produce: validated builders, one chat event each
laptopfinder/turn.py       the chat request (Turn), validated
laptopfinder/agent.py      Assistant, Conversation, tools; prompts/system.md and prompts/knowledge.md are the system prompt
laptopfinder/stub.py       the scripted demo (no key): same events
laptopfinder/regression/   scenarios, checks, runner, CLI
app/                       FastAPI routes, sessions (in memory, 2 h), request limits
```

The tools and their events are Phone Finder's minus `show_combos` and plus `show_versions` (`picks`, `question`, `compare`, `table`, `meter`, `versions`,
`chart`, `notice`, `error`, `done`). The assistant reads `laptops` (one row per laptop: the filter facts,
plus `sku_count`, `score_pct`) and `skus` and `datasheets` (nested). Its prompt tells it where the specs come
from, that the classes are not benchmarks, and which prices belong to which configuration. `prompts/knowledge.md` holds the
recommendation rules, the reading of the classes and uses, and the domain knowledge (processors, graphics, screens, brands), reviewed by the owner.

Sessions, limits, logs, privacy, prompt caching and the regression suite (`uv run python -m laptopfinder.regression run -m
anthropic/claude-sonnet-4.5 -n 3`, scenarios by SQL predicate so they never name a laptop) work as in Phone Finder.

## Frontend structure

`src/frontend/` is Phone Finder's: `design/` (the design system's sources, not edited), `components/pf/` (the design
system's components in typed React, plus the laptop card, table and datasheet pieces in `laptop.tsx`), `components/app/`
(`Catalogue`, `Filters`, `DatasheetView`, `ChatProvider`, `ChatDock`, `AppShell`), `lib/filters.ts` (the catalogue state in
the URL). The theme follows `prefers-color-scheme`. See "The design system" below for what differs.

### The design system

`design/` is the phone project's design system, copied unchanged (so `BRAND.md` there is Phone Finder's brand document and talks about phones); the laptop pieces are built from its tokens and classes.
Departures, all in `components/pf/laptop.tsx` and the end of `app/styles/app.css`: the card's spec rows are processor, graphics,
memory, screen, battery and weight (not chipset and cameras), its meta shows the offer count (no date, "New" or status badge),
and the datasheet shows the uses, a link to Notebookcheck's review and the Versions list (idealo's products with the RAM, storage
and system each states), as the phone datasheet does without Amazon.it, whose support is removed. `NetworkCombos` is not used.
The design system itself has no laptop components yet. As in Phone Finder, `components.css` has no `@import` of Google
Fonts: `next/font` serves Instrument Sans.

## Decisions

- The unit is the Notebookcheck datasheet, as the GSMArena datasheet is for phones; idealo gives prices, versions and pictures. Ambiguous and unmatched products are not in the app.
- Medium-confidence products are kept as versions, flagged, and set the price only when the laptop has no other product (a medium match can be another model: a Latitude at 9,792 euro); the picture is the cheapest product's.
  A laptop whose products are all medium has no better price to use, so a wrong match can show through: on the 2026-11-29 snapshot the Dell Latitude 14 5440 (9,792 euro), the Dell Precision 7780 (13,876 euro) and the Getac X600 (14,520 euro) are such cases, left as they are. Evaluation scenarios should not rest on a price extreme.
- Everything but prices, offers, links, pictures and each product's configuration (RAM, storage, system, shown on the version lines and in `skus`, used for the assistant's recommendation floors) is Notebookcheck's: idealo's other specs and its categories are not used. 536 of the 639 laptops have a product that states its storage, against 209 whose datasheet does.
- Performance is a class read off the model name until benchmark pages are in the data.
- Python formatting is Phone Finder's (black and pylint at 120) rather than the 100 of Datasheets and Prices, so code can move between the two apps.
- Chrome only, internal use, a demo started by hand, no CI: as Phone Finder.
- `data/` is built, not committed; the backend reads only `data/`.

## Open questions

- **Which pages count as "reviewed".** All 638 pages with a matched product are in; 509 have a Notebookcheck score (a review rating), 129 are spec pages without one. Decided: keep all of them.
- **Benchmarks.** Download Notebookcheck's CPU and GPU pages (linked from every page's specs) and use real scores instead of the 1–4 classes?
- **Knowledge prompt.** `prompts/knowledge.md` was reviewed by the owner (2026-11-30); it is the place to add what the assistant should know.
- **The storage, RAM and system filters read the versions too.** A laptop matches "at least N GB" (storage, RAM) when its datasheet or any of its idealo products states that much (an SSD for storage, not an HDD alone), and a laptop whose datasheet names no system takes its products'. The datasheet gives a storage size for 209 laptops, with the products 568; 70 still have none anywhere. RAM and system are known for all 638. The card and the table show the datasheet's values only. The other gaps are the pages': 54 give no refresh rate, 18 no battery capacity in Wh, 4 an "unknown" processor (kept by the class filters), 3 no weight, 2 no screen size.
- **Graphics memory.** A dedicated card's memory is read from the page; where a page gives none, the size that at least 90% of at least three other pages agree on for the same card is used (23 laptops, so 3 dedicated cards still have none). The "At a glance" storage and RAM meters compare the datasheets' own values only, as they describe the tested unit.
- **Unknown classes stay.** A laptop with no known processor or graphics class (4 have no processor on their page) passes the class filters, and the panel says how many are shown anyway; the other filters (RAM, storage, refresh, screen, weight, battery) leave out a laptop that has no value.
- **Default sort.** Most idealo offers first (the laptops shops list most are the ones people look for); price, performance, battery and weight are one click away.
- **Medium matches.** 1,102 of 1,946 products are medium-confidence (name and sizes agree, not every detail). Two passes through Prices' `overrides.tsv` (2026-11-30) dropped 110: 96 whose processor maker differs from the reviewed laptop's (an AMD ThinkPad matched to the Intel review) and 14 read by hand (another model code, generation or edition). The rest were checked by signals only: the name's words and codes, the generation and the facts they share; none was read one by one.
- **Demo VM and S3.** `data/` (639 files, 12 MiB: `laptops.jsonl` and the pictures) was uploaded on 2026-11-30 and again on 2026-12-02 (after the price, class and SQL changes) with `rclone sync data scaleway:gsmarena-dump/notebookcheck-datasheets/Laptop-Finder/data` (dry run first, then `rclone check --one-way`: no differences); upload again after every build. The build clears the pictures of an earlier build, so the folder holds only what the app uses. The demo VM is set up (the phones' VM, next to Phone Finder): the clone is `~/Repositories/notebookcheck-datasheets`, `data/` comes from S3 with `rclone copy scaleway:gsmarena-dump/notebookcheck-datasheets/Laptop-Finder/data data`, the services are `laptopfinder-api` (`[::1]:8086`) and `laptopfinder-web` (port 8080), and its `.env` uses the phones' provider, key and model. The VM has under 1 GB of RAM: it needs its swap file, and `npm ci` froze it once without. Update: `git pull`, `uv sync`, `npm ci` only if `package.json` changed, new `data/` from S3, `npm run build`, restart the api and then the web.

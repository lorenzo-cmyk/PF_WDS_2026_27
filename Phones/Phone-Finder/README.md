# Phone Finder

Part of the `gsmarena-datasheets` repository, next to `Datasheets/` (the scraper and parser whose
output it reads). A web app for choosing a phone from our own catalogue: the phones announced 2023–2026 in the scraped GSMArena
dataset **that have a price on idealo** (654 of the 2,295 on the 2026-11-20 snapshot). Three surfaces: the **catalogue**, the **datasheet** (`/phone/<slug>`) and
the **chat**. The UI implements the Phone Finder design system
(https://claude.ai/artifact/WRBigGmSmwSwf82aQiMaRA); only the dataset's values are shown, and a
missing value reads "Not listed".

**Two sources, each for what it is good at.** Every technical fact comes from the GSMArena datasheets. The
price comes from idealo.it (`../Prices/`), which is a good source for commercial facts and a poor one for
technical ones (its specs are often wrong): from idealo the app takes the **lowest price** and its number of offers, and nothing else. A
datasheet matches many idealo products (one per colour and memory size); the cheapest of them is its price, and
the others are not shown. Next to it goes that product's number of offers; both are in the datasheet's price
note, and the assistant's `phones` table has them as `price_eur` and `idealo_offers`. (idealo's ratings are left out: only
about 290 of 654 phones have enough reviews to mean anything.) A phone with no valid idealo offer is **not in the catalogue at all**: not in the list, the chat, the counts or the
assistant's tables, and `/phone/<slug>` is a 404 (the backend refuses to start without a Prices snapshot).

```
src/backend    phonefinder/: the library (catalogue, DuckDB store, assistant, benchmarks), no web code;
               app/: FastAPI on top of it: search, datasheets, pictures, chat stream
src/frontend   Next.js (App Router, TypeScript): the three surfaces, built from the design system
src/shared     scales.json: slider stops, steps and "at least" thresholds, read by both
```

## Run it

A demo for a few hours, started by hand. Everything the browser asks for (the catalogue, datasheets, pictures
and the chat stream) goes through the Next.js server, so it is the only thing that listens on a public address:
the backend stays on `[::1]:8085` (`127.0.0.1` on a machine without IPv6). The dataset is read once, when the backend starts.

**1. Settings.** Copy `.env.example` to `.env` here (`Phone-Finder/.env`, untracked): the backend and the
frontend both read it.

| Variable                       | What                                                                                                                                                                 | Default                                                                  |
| ------------------------------ | -------------------------------------------------------------------------------------------------------------------------------------------------------------------- | ------------------------------------------------------------------------ |
| `OPENROUTER_API_KEY`           | Turns the LLM assistant on. Without it the scripted demo answers.                                                                                                    | unset                                                                    |
| `OPENROUTER_BASE_URL`          | The server the assistant talks to: OpenRouter, or any server with the same API.                                                                                      | `https://openrouter.ai/api/v1`                                           |
| `PHONE_FINDER_MODEL`           | The model id (it must support tool calling).                                                                                                                         | `anthropic/claude-sonnet-4.5`                                            |
| `PHONE_FINDER_DATA_COLLECTION` | `deny` keeps prompts off providers that may train on them (this rules out OpenRouter's free models), `allow` lifts it.                                               | `deny`                                                                   |
| `PHONE_FINDER_HOST`            | Where clients connect to the frontend: an IPv4 or IPv6 address of the machine, or `0.0.0.0` / `::` for all.                                                          | every address (`::`: IPv4 and IPv6; `0.0.0.0` on a machine without IPv6) |
| `PHONE_FINDER_PORT`            | The frontend's port (above 1024: no root needed); open it in the firewall.                                                                                           | `8080`                                                                   |
| `PHONE_FINDER_API_HOST`        | Where the backend listens. Keep it local: only the frontend talks to it.                                                                                             | `::1` (`127.0.0.1` without IPv6)                                         |
| `PHONE_FINDER_API_PORT`        | The backend's port.                                                                                                                                                  | `8085`                                                                   |
| `PHONE_FINDER_DATA_DIR`        | The scraper's `data/` folder (`parsed/datasheets.jsonl`, `parsed/combos.jsonl`, `images/`).                                                                          | `../Datasheets/data` here                                                |
| `PHONE_FINDER_PRICES_DIR`      | Prices' `data/parsed/` folder: the newest `<date>/` in it (`products.jsonl`, `matches.jsonl`) gives the prices and says which phones are in the catalogue. Required. | `../Prices/data/parsed` here                                             |
| `BACKEND_URL`                  | Where the Next.js server reaches the backend, only if it is somewhere else.                                                                                          | `http://localhost:` plus the API port                                    |

An empty value counts as not set. `src/backend/.env` is still read as a fallback.

**2. Backend** (Python 3.12+, managed with [uv](https://docs.astral.sh/uv/); dependencies are in `src/backend/pyproject.toml`
and pinned in `uv.lock`, `.python-version` pins 3.14). `uv sync` creates `.venv` and installs everything, `uv run`
uses it: nothing to activate.

```bash
cd src/backend && uv sync && uv run phonefinder-api
```

**3. Frontend** (Node 20.12+), in another terminal:

```bash
cd src/frontend && npm install && npm run build && npm start
```

Then open `http://<PHONE_FINDER_HOST>:<PHONE_FINDER_PORT>` (`http://localhost:8080` by default; an IPv6 address
goes in brackets: `http://[2001:db8::1]:8080`). No flags: the defaults are the ones above. To change a setting, edit `.env` and restart; the frontend needs a new
`npm run build` only if `BACKEND_URL` or the API port changed (the proxy's target is fixed at build).

### Development

`npm run dev` instead of build and start (it reads the same `.env`, port included), and
`uv run uvicorn app.main:app --reload` instead of `phonefinder-api`. Tests (no network, no key; the assistant runs on scripted stand-in models):

```bash
cd src/backend && uv run pytest --cov
cd src/frontend && npm run coverage
```

Both fail below 90% coverage (backend: `fail_under` in `pyproject.toml`; frontend: `thresholds` in `vitest.config.ts`).
`uv run pytest` and `npm test` run the tests without the coverage report. The frontend leaves out only the generated
API types, `components/pf/types.ts` (types), `components/pf/index.ts` (a re-export) and the root layout.

The frontend's tests (Vitest, `src/frontend/tests/`) cover the filters' URL state and wording, the chat's event stream
(a mocked `fetch`), the slider scale and every component (jsdom, Testing Library).

No file is longer than 1,000 lines (lock files aside): pylint and ESLint say so as you edit, and
`tests/test_repo.py` checks every text file.

Format and lint, backend (black, line length 120; pylint, configured in `pyproject.toml`):

```bash
cd src/backend && uv run black phonefinder app tests && uv run pylint phonefinder app tests
```

Format, lint and test, frontend (Prettier, print width 120; ESLint with the Next.js, React hooks and
typescript-eslint rules; the typecheck; then the tests with coverage), all with one command:

```bash
cd src/frontend && npm run check
```

`npm run format` rewrites the files; `npm run lint`, `npm run typecheck` and `npm test` run on their own. `design/` (the design
system's sources) and the generated files are left alone. Prettier also formats this README, the TODO, the system
prompt, the benchmark scenarios and `src/shared`. Where a rule is switched off for one line, the comment says why.

The defaults for the data folder and `PHONE_FINDER_SCALES` (the scales file) point into this repository's tree: an
installed copy (a container) sets both. Nothing in the dataset is copied or modified.

## Backend API

The responses are Pydantic models (`src/backend/app/schemas.py`): FastAPI checks every response against them,
and they are written to `src/shared/openapi.json`, from which the frontend's types are generated
(`src/frontend/lib/api-schema.d.ts`, used by `lib/api.ts`). After changing a model:

```bash
cd src/backend && uv run python -m app.openapi && cd ../frontend && npm run api-types
```

`tests/test_schemas.py` fails when the schema file is out of date, and checks that every phone fits the models.
The chat's events (below) are not part of the OpenAPI schema; `src/frontend/lib/chat.ts` describes them.

| Endpoint                   | What                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                      |
| -------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `GET /api/phones`          | Catalogue search. Filters `q`, `price=lo-hi`, `brand=a,b`, `year`, `screen`, `weight` (at most), `battery`, `refresh`/`ram`/`storage` (at least), `f=5g,nfc,esim,wireless,jack,card,ip68`; `sort` (`released`, `price`, `battery`, `screen`, `weight`, `ram`, `storage`, `charging`, `refresh`) and `dir`; `page` (24 per page); `items=0` for counts only. Returns card props and table cells, plus facets computed on the filtered set (each control's counts and histogram apply every _other_ filter), `relax` (phones each filter would bring back if removed, for the empty state), `facets.missing` (phones a filter leaves out because they lack that value; the panel says so), `hiddenBySort` and `didYouMean`. |
| `GET /api/phones/{slug}`   | The datasheet: header fields, At a glance (four SpecMeters), every group with the design system's row labels, and "Network combos" from the `capabilities` block of `combos.jsonl` only. 404 when the slug isn't in the catalogue.                                                                                                                                                                                                                                                                                                                                                                                                                                                                                        |
| `GET /api/cards?slugs=a,b` | Card props for the chat's picks.                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                          |
| `GET /api/chat/info`       | `{"mode": "stub"}` while the scripted demo answers (the welcome says so), else `{"mode": "llm", "model": ...}`.                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                           |
| `POST /api/chat`           | The chat turn as Server-Sent Events. 400 when the body isn't JSON, 413 when it is over 16 KB, 422 when it isn't a valid turn.                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                             |
| `GET /images/{file}`       | The dataset's pictures.                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                   |

Search matches brand and model name, spaces and punctuation aside ("iphone17", "galaxy-s25"). When a
search finds nothing, `didYouMean` offers the closest spelling from the catalogue's names, with its real
count. The backend refuses to start, with a plain message, when the dataset isn't in the data folder.
Pictures are cached for a day (`Cache-Control`), revalidated by ETag after that.

Rules from the design system that live in the backend: EUR prices only, rounded (`€279`), the lowest on idealo.it
(`prices.py`: matched products with at least one offer, the cheapest per phone; the snapshot's day is in the datasheet's
price note, as prices change daily); `new` (released in the last 90 days, worked out per request) for the "New" badge; "Released" from
`launch.status.released`, else "Announced"; Qualcomm part numbers dropped on cards; wired charging first,
else wireless; highest refresh rate; slider stops and 32-bin histograms on the non-linear scales; IP68 or
better = dust 6 and water 8 or 9; a price filter or price sort leaves phones without a € price out and
says how many.

## The assistant

`src/backend/phonefinder/` is a plain Python library; the API, a benchmark script or a notebook all
import the same `Assistant`. The loop, tool schemas, retries, streaming and usage accounting come from
[Pydantic AI](https://pydantic.dev/docs/ai/); the model is reached through OpenRouter.

```
phonefinder/catalogue.py   the catalogue in memory: filters, facets, histograms, sort, search, datasheet
phonefinder/format.py      the small formatters (numbers, dates, cards, table cells)
phonefinder/datasheet.py   a record as the datasheet's groups of rows
phonefinder/store.py       DuckDB, in memory: tables phones (flat facts, same definitions as the filters),
                           datasheets (full nested records), combos. Read-only enforced in code.
phonefinder/components.py  the UI the assistant can produce: validated builders, one chat event each
phonefinder/turn.py        the chat request (Turn), validated: the one way in for the API and scripts
phonefinder/agent.py       Assistant, Conversation, tools; prompts/system.md is the system prompt
phonefinder/stub.py        the scripted demo (no key): same events
phonefinder/bench/         scenarios, checks, runner, CLI
app/                       FastAPI routes, sessions (in memory, 2 h), request limits
```

**Reading data.** The assistant gets `describe_schema`, `get_datasheet` and `run_sql`: any single SELECT
on the tables above. Read-only is a property of the store, not of the prompt: one statement of type
SELECT, file and network access switched off and the configuration locked after loading, a 512 MB
memory cap, a 5 s limit on the caller (a query that ignores the interrupt is abandoned, with an error, after at most
6 s), two queries at a time, each on its own cursor (a slow query never blocks a quick one), 100 rows per result
(with the total count). Everything else (DDL, DML,
COPY, ATTACH, PRAGMA, SET) is refused. A different database later means a different `Store`.

**Showing things.** The assistant answers in text and, when it fits, with a component. Each is a tool
whose arguments are slugs, fields and short notes; the values on screen (cards, table cells, slider
scales and histograms, meters, combos) are filled in from the catalogue, so a number in a component is
never typed by the model. Unknown slugs and out-of-range counts go back to the model as a tool error.

| Tool                                                                    | Event              | Design system component |
| ----------------------------------------------------------------------- | ------------------ | ----------------------- |
| `show_picks` (1–3 phones, one-line note, optional "Show all N" filters) | `picks`            | `PhoneCard compact`     |
| `compare` (2–3 phones)                                                  | `compare`          | `CompareTable`          |
| `show_table` (≤10 phones)                                               | `table`            | `PhoneTable`            |
| `show_meter` (price, battery, screen, weight)                           | `meter`            | `SpecMeter`             |
| `show_combos`                                                           | `combos`           | `NetworkCombos`         |
| `ask_range`, `ask_choice` (ends the turn)                               | `question`         | `ChatQuestion`          |
| `suggest_followups`                                                     | `done.suggestions` | `ChatComposer` chips    |

Events streamed to the UI (Server-Sent Events), one JSON object each:

```
{"type": "typing"}
{"type": "text", "delta": "..."}
{"type": "picks", "items": [{"slug", "note"}], "more": {"count", "href"}}
{"type": "question", "id", "kind": "range"|"choice", "question", "range": {"field", "value"}, "options", "multiple"}
{"type": "compare", "phones": [...], "rows": [...], "note"}
{"type": "table", "items": [card props + "cells"]}
{"type": "meter", "slug", "brand", "name", "label", "value", "at", "min", "max", "bins", "sentence"}
{"type": "combos", "slug", "brand", "name", "capabilities": {...}}
{"type": "error", "message"}
{"type": "done", "suggestions": [...]}
```

A turn is `{"session", "text"}` or `{"session", "text", "answer": {"questionId", "value"}}` (the text is
the answer in words), plus `context` (`slug` of the datasheet open, `lastPicks`). The server keeps the
conversation per `session` in memory (the last 8 turns, and at most 150,000 characters, are sent to the model); "New chat" starts a new session. A request is validated (`turn.py`): wrong types are refused, a longer message is cut, and the page
context is only used for slugs that are in the catalogue. Limits: 16 KB per request, 2,000
characters per message, 4 turns at once, at most 25 model requests and 120k tokens per turn, 90 s per turn.

**From a script.**

```python
from phonefinder import catalogue, config
from phonefinder.store import DuckStore
from phonefinder.agent import Assistant, Conversation

store = DuckStore(catalogue.load(config.DATA_DIR), config.DATA_DIR)
assistant = Assistant(store, model_name="anthropic/claude-sonnet-4.5")   # key from OPENROUTER_API_KEY
result = assistant.run_sync(Conversation(), "Best battery under €300")   # .events .text .usage .tool_calls
```

**Benchmarks.** `phonefinder/bench/scenarios/*.yaml` hold scripted conversations (user lines, answers to the
assistant's questions, page context) and checks computed against the data: picks satisfy a SQL
predicate, slugs exist, the count in the text equals the count a query returns, every number in the text
appears in what the assistant read, no SQL errors, "that isn't in
our data" when asked for reviews or deals, no emoji. A run writes one JSON trace per run (every event and
tool call) and prints pass rate, time, tokens and tool calls per scenario and model.

```bash
cd src/backend && uv run python -m phonefinder.bench run -m anthropic/claude-sonnet-4.5,openai/gpt-5 -n 3
```

`-m test` runs the plumbing offline with a stand-in model (its scenarios fail, as they should).
`python -m phonefinder.bench list` shows the scenarios; `--only a,b` picks some; `-s file.yaml` uses your own.

## Frontend structure

- `design/`: the design system's sources, copied from the artifact: `tokens.json`, `bundle.css`,
  `index.d.ts`, `bundle.reference.js` (the React reference), `BRAND.md`. `npm run tokens` (run by `dev` and
  `build`) generates `app/styles/tokens.css` (light on `:root`, dark on `[data-theme="dark"]`) and copies
  `bundle.css` to `app/styles/components.css`. No Tailwind; `app/styles/app.css` holds page layout and uses
  tokens only.
- `components/pf/`: the 27 components ported to typed React, same markup, classes and focus rules.
- `components/app/`: the surfaces: `Catalogue`, `Filters`, `DatasheetView`, `ChatProvider` (one
  conversation across pages, kept in sessionStorage), `ChatDock`, `AppShell` (`.pf-with-chat`).
- `lib/filters.ts`: catalogue state in the URL, section summaries, active-filter tags, slider settings
  (scales from `src/shared/scales.json`, copied to `lib/scales.json` by `npm run tokens`).
- The catalogue's first page is rendered on the server; later changes are fetched in the browser. The
  filter rail applies changes once a control rests (250 ms), so dragging a slider sends one request.
- Theme follows `prefers-color-scheme` (`data-theme` on `<html>`).

### The design system's version

The source is the artifact <https://claude.ai/artifact/WRBigGmSmwSwf82aQiMaRA> (a Design System, "Phone Finder"). `design/`
was copied from it on 2026-11-15 (commit `49f0fae`). On 2026-11-20 it was compared with the live version
`1795188071-cd5e` (published 2026-11-20 15:21 UTC; the design's own last change, in its index: 2026-11-15 15:09 UTC):
`tokens.json`, `bundle.css` and `index.d.ts` are byte for byte the same; `BRAND.md` is its `README.md` with the
catalogue's size changed (2,295 phones, not 2,149). `bundle.reference.js` (the artifact's `components/bundle.js`) was
not compared.

Departures on purpose: a `new` flag on `Phone` and its badge on cards and datasheets (`components/pf/types.ts`,
`phone.tsx`); prices are "the lowest price on idealo.it", not MSRP or "approximate", on cards, datasheets and in the chat (the
brand book still says "approximate"). The datasheet's own "Price" row (Misc) stays GSMArena's list price.

To bring a newer version in, read these files of the artifact and copy them over, then run `npm run tokens`:

| In the artifact                 | In `design/`          |
| ------------------------------- | --------------------- |
| `project/tokens.json`           | `tokens.json`         |
| `project/components/bundle.css` | `bundle.css`          |
| `project/components/index.d.ts` | `index.d.ts`          |
| `project/components/bundle.js`  | `bundle.reference.js` |
| `project/README.md`             | `BRAND.md`            |

Then port what changed in `bundle.reference.js` and `index.d.ts` into `components/pf/` (the typed React components and
`types.ts`), keep the departures above, and update this section with the new version.

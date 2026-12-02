# Phone Finder

Part of the `gsmarena-datasheets` repository, next to `Datasheets/` (the scraper and parser whose
output it reads). A web app for choosing a phone from our own catalogue: the phones announced 2023–2026 in the scraped GSMArena
dataset **that have a price on idealo** (655 of the 2,300 on the 2026-11-23 snapshot). Three surfaces: the **catalogue**, the **datasheet** (`/phone/<slug>`) and
the **chat**. The UI implements the Phone Finder design system
(https://claude.ai/artifact/WRBigGmSmwSwf82aQiMaRA); only the dataset's values are shown, and a
missing value reads "Not listed".

**Two sources, each for what it is good at.** Every technical fact comes from the GSMArena datasheets. The
price comes from idealo.it (`../Prices/`), which is a good source for commercial facts and a poor one for
technical ones (its specs are often wrong): from idealo the app takes **prices** and their numbers of offers, and nothing else. A
datasheet matches many idealo products (one per colour and memory size: the SKUs); the cheapest of them is its price.
Next to it goes that product's number of offers; both are in the datasheet's price note, and the assistant's
`phones` table has them as `price_eur` and `idealo_offers`. Prices' matching also says which of the phone's memory
configurations on GSMArena (`memory.internal`) each product is, when idealo's sizes tell. Under the price, the
datasheet's "Versions on idealo.it" has one line per configuration, in GSMArena's order ("256 GB · 8 GB RAM": the
lowest price of its products, each colour and edition, and how many they are; tapped, it opens on those products,
each with its own lowest price, its number of offers and a link to its page on idealo.it, which lists the offers
themselves (the shops are not in our data: Prices reads idealo's listing pages only); with none, "Not on
idealo.it", or "No listing matched" when some products' configuration is unknown, as it may be among them), then
"Other listings" for those products (idealo's listing of the model as a whole, mostly); a configuration Prices found
that this datasheet lacks (another parse of it) would get a line of its own before them. The first four lines show,
the rest behind "N more", except the line the price above comes from (the backend marks it, `source`), which always
shows. Every product, with its configuration, its own
lowest price and offers, is a row of the assistant's `skus` table (`get_datasheet` has the lines too); the catalogue
(cards, table, filters, sort) shows the cheapest alone. (idealo's ratings are left out: too
few phones have enough reviews for a rating to mean anything.) A phone with no valid idealo offer is **not in the catalogue at all**: not in the list, the chat, the counts or the
assistant's tables, and `/phone/<slug>` is a 404 (the backend refuses to start without a Prices snapshot).

**An extra: Amazon.it.** Where Prices has matched Amazon.it listings to a phone (`../Prices/data/extra/amazon/parsed/`; see
Prices' README, "Amazon, an extra"), the datasheet's versions list shows them beside idealo's: on a configuration's line,
a second line says how many listings Amazon.it has for it and their lowest price; tapped, the line opens on idealo.it's
products and then on the Amazon.it listings, each with the seller's title (two lines of it; all of it on hover), its price,
the day it was scraped and a link to its page on amazon.it. The heading then reads "Versions on idealo.it and Amazon.it".
It is an extra and stays one: idealo's is the phone's price (the cards, the table, the filters, the sort, the price note and
the line marked `source` are idealo's alone), a phone is in the catalogue for its idealo offer whatever Amazon.it says, a
configuration with no Amazon.it listing says nothing of it (few phones have any: 154 of the 655 on the 2026-11-24 file),
and without the folder the app runs as before. Amazon.it has no number of offers, so none is shown. The assistant reads the
same: the `amazon_skus` table (`slug`, `name` the title, `ram_gb`, `storage_gb`, `price_eur`, `seen`, `url`), the "Versions
on idealo.it and Amazon.it" rows of `get_datasheet`, and the Amazon.it listings in what `show_versions` shows and tells it;
its prompt says that an Amazon.it price is another shop's, never `price_eur`, and to name the shop (and the day, as the two
files are scraped on different days).

```
src/backend    phonefinder/: the library (catalogue, DuckDB store, assistant, regression suite), no web code;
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

| Variable                       | What                                                                                                                                                                                                                                                                                                             | Default                                                                  |
| ------------------------------ | ---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | ------------------------------------------------------------------------ |
| `PHONE_FINDER_PROVIDER`        | Who serves the assistant's model: `openrouter`, `alibaba` (Alibaba Cloud Model Studio), `ollama` or `opencode` (OpenCode Go). The other providers' settings are ignored.                                                                                                                                         | `openrouter`                                                             |
| `PHONE_FINDER_MODEL`           | The model on that provider (it must support tool calling): an OpenRouter id, a Model Studio model (e.g. `qwen-plus`), a model `ollama list` shows (e.g. `qwen3.5:0.8b`), or an id of OpenCode Go's [model list](https://opencode.ai/inference/go/v1/models).                                                     | `anthropic/claude-sonnet-4.5` for `openrouter`; none for the others      |
| `OPENROUTER_API_KEY`           | `openrouter`: turns the LLM assistant on. Without it the scripted demo answers (`ollama` needs no key).                                                                                                                                                                                                          | unset                                                                    |
| `OPENROUTER_BASE_URL`          | `openrouter`: the server the assistant talks to: OpenRouter, or any server with the same API.                                                                                                                                                                                                                    | `https://openrouter.ai/api/v1`                                           |
| `ALIBABA_API_KEY`              | `alibaba`: turns the LLM assistant on (`DASHSCOPE_API_KEY`, the name in Alibaba's docs, also works). Without it the scripted demo answers.                                                                                                                                                                       | unset                                                                    |
| `ALIBABA_BASE_URL`             | `alibaba`: the region's OpenAI-compatible endpoint; a key works only in its own region (Singapore, US Virginia `dashscope-us.aliyuncs.com`, China `dashscope.aliyuncs.com`).                                                                                                                                     | `https://dashscope-intl.aliyuncs.com/compatible-mode/v1`                 |
| `OPENCODE_API_KEY`             | `opencode`: turns the LLM assistant on (with a model). Without it the scripted demo answers.                                                                                                                                                                                                                     | unset                                                                    |
| `OPENCODE_BASE_URL`            | `opencode`: the OpenCode endpoint (the pay-as-you-go one, say). The public model list at `{base}/v1/models` says what each model takes (no temperature, its reasoning field) and which API serves it: Responses for OpenAI's models, Chat Completions for the rest.                                              | `https://opencode.ai/inference/go`                                       |
| `OLLAMA_BASE_URL`              | `ollama`: its OpenAI-compatible API. Ollama gives a model 4,096 tokens of context by default, too few for the assistant's prompt: raise it on the server (`OLLAMA_CONTEXT_LENGTH=32768`). The backend also sends `num_ctx: 12288` with each request, which that endpoint may ignore: rely on the server setting. | `http://127.0.0.1:11434/v1`                                              |
| `PHONE_FINDER_TURN_TIMEOUT`    | The most a chat turn may take, in seconds: a slow local model needs more (e.g. 300).                                                                                                                                                                                                                             | `90`                                                                     |
| `PHONE_FINDER_DATA_COLLECTION` | `openrouter`: `deny` keeps prompts off providers that may train on them (this rules out OpenRouter's free models), `allow` lifts it.                                                                                                                                                                             | `deny`                                                                   |
| `PHONE_FINDER_ZDR`             | `openrouter`: `true` also restricts routing to endpoints with zero data retention (some models have none).                                                                                                                                                                                                       | `false`                                                                  |
| `PHONE_FINDER_HOST`            | Where clients connect to the frontend: an IPv4 or IPv6 address of the machine, or `0.0.0.0` / `::` for all.                                                                                                                                                                                                      | every address (`::`: IPv4 and IPv6; `0.0.0.0` on a machine without IPv6) |
| `PHONE_FINDER_PORT`            | The frontend's port (above 1024: no root needed); open it in the firewall.                                                                                                                                                                                                                                       | `8080`                                                                   |
| `PHONE_FINDER_API_HOST`        | Where the backend listens. Keep it local: only the frontend talks to it.                                                                                                                                                                                                                                         | `::1` (`127.0.0.1` without IPv6)                                         |
| `PHONE_FINDER_API_PORT`        | The backend's port.                                                                                                                                                                                                                                                                                              | `8085`                                                                   |
| `PHONE_FINDER_DATA_DIR`        | The scraper's `data/` folder (`parsed/datasheets.jsonl`, `parsed/combos.jsonl`, `images/`).                                                                                                                                                                                                                      | `../Datasheets/data` here                                                |
| `PHONE_FINDER_PRICES_DIR`      | Prices' `data/parsed/` folder: the newest `<date>/` in it (`products.jsonl`, `matches.jsonl`) gives the prices and says which phones are in the catalogue. Required.                                                                                                                                             | `../Prices/data/parsed` here                                             |
| `PHONE_FINDER_AMAZON_DIR`      | Prices' `data/extra/amazon/parsed/` folder (`products.jsonl`, `matches.jsonl`, no dated folders): Amazon.it listings, an extra beside idealo's. Optional: without it the datasheets show idealo's alone.                                                                                                         | `../Prices/data/extra/amazon/parsed` here                                |
| `PHONE_FINDER_SCALES`          | The scales file shared with the frontend (slider stops, steps and "at least" thresholds).                                                                                                                                                                                                                        | `src/shared/scales.json` here                                            |
| `BACKEND_URL`                  | Where the Next.js server reaches the backend, only if it is somewhere else.                                                                                                                                                                                                                                      | `http://localhost:` plus the API port                                    |

An empty value counts as not set. `src/backend/.env` is still read as a fallback.

**2. Backend** (Python 3.12+, managed with [uv](https://docs.astral.sh/uv/); dependencies are in `src/backend/pyproject.toml`
and pinned in `uv.lock`, `.python-version` pins 3.15). `uv sync` creates `.venv` and installs everything, `uv run`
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
`uv run uvicorn app.main:app --reload --host ::1 --port 8085` instead of `phonefinder-api`. Tests (no network, no key; the assistant runs on scripted stand-in models):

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
system's sources) and the generated files are left alone. Prettier also formats this README, the system
prompt, the regression scenarios and `src/shared`. Where a rule is switched off for one line, the comment says why.

The defaults for the data folder and `PHONE_FINDER_SCALES` (the scales file) point into this repository's tree: an
installed copy (a container) sets both. Nothing in the dataset is copied or modified.

## Decisions

- Chrome only: no other browser is supported or tried.
- For internal use: no spend cap or per-client rate limit beyond the per-turn limits, no CI. The chat's streamed events
  stay described by hand in `lib/chat.ts` (the HTTP responses have generated types, the events do not).
- A demo of a few hours, started by hand (above): no Docker, process manager, CDN or logs beyond the console.
- Every phone has a price: one with no valid idealo offer is not in the catalogue, so the "N hidden, no price" handling
  of the price filter and sort never fires; it is kept in case such a phone is ever let in.
- After a new parse or Prices snapshot: work through the snapshot's `review.tsv` (`../Prices/README.md`; a phone the
  matching misses silently drops out of the catalogue), then restart the backend.
- The assistant is left as free as possible: its only limits are the per-turn ones and the read-only store; nothing
  limits how many questions it asks. Its quirks (repeating a sentence after `show_picks`, answering "compare the top
  two" with a question) are the model's choices and are left alone.
- The default model is still `anthropic/claude-sonnet-4.5`. Which model to use is to be decided with `../Evaluation/`, on
  whether the phone a simulated user buys is a right one; the regression suite (below) stays the check that it does not break the app.
- The assistant is told the date each turn ("Today is ...", in the per-turn instructions with the page context), so
  "this year", "new" or "just came out" mean something: the day of the turn in the web app; a script fixes it with
  `Assistant(..., today=...)` (Evaluation tells it the day of the prices, as it tells the bare LLM).
- The assistant runs at temperature 0 (`TEMPERATURE` in `agent.py`, on the assistant's agent only: Evaluation's
  simulated users and extractors keep their own). A model whose Pydantic AI profile says it takes no temperature is
  sent none (`sampling_settings`): one that always reasons (OpenAI's gpt-5 and o-series), or a Claude that refuses
  sampling settings (Opus 4.7, the 5.5 family). A model given by name is built first, so its profile decides too, and
  a temperature it was built with (`settings`) is kept.

## Backend API

The responses are Pydantic models (`src/backend/app/schemas.py`): FastAPI checks every response against them,
and they are written to `src/shared/openapi.json`, from which the frontend's types are generated
(`src/frontend/lib/api-schema.d.ts`, used by `lib/api.ts`). After changing a model:

```bash
cd src/backend && uv run python -m app.openapi && cd ../frontend && npm run api-types
```

`tests/test_schemas.py` fails when the schema file is out of date, and checks that every phone fits the models.
The chat's events (below) are not part of the OpenAPI schema; `src/frontend/lib/chat.ts` describes them.

| Endpoint                   | What                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                   |
| -------------------------- | ---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `GET /api/phones`          | Catalogue search. Filters `q`, `price=lo-hi`, `brand=a,b`, `chip=a,b` (chipset vendor), `year`, `screen`, `weight` (at most), `battery`, `refresh`/`charging`/`ram`/`storage` (at least), `f=5g,nfc,esim,wireless,jack,card,ip68,oled`; `sort` (`released`, `price`, `battery`, `screen`, `weight`, `ram`, `storage`, `charging`, `refresh`) and `dir`; `page` (24 per page); `items=0` for counts only. Returns card props and table cells, plus facets computed on the filtered set (each control's counts and histogram apply every _other_ filter), `relax` (phones each filter would bring back if removed, for the empty state), `facets.missing` (phones a filter leaves out because they lack that value; the panel says so), `hiddenBySort` and `didYouMean`. |
| `GET /api/phones/{slug}`   | The datasheet: header fields, At a glance (six SpecMeters: price, battery, screen, weight, wired charging, RAM; three when the phone lacks some values, none below three), every group with the design system's row labels, "Network combos" from the `capabilities` block of `combos.jsonl` only, and `versions` (the memory configurations priced on idealo.it, for the list under the price). 404 when the slug isn't in the catalogue.                                                                                                                                                                                                                                                                                                                             |
| `GET /api/cards?slugs=a,b` | Card props for the chat's picks.                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                       |
| `GET /api/health`          | `{ok, phones, combos}`: whether the catalogue loaded, and how many phones and combos it holds.                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                         |
| `GET /api/chat/info`       | `{"mode": "stub"}` while the scripted demo answers (the welcome says so), else `{"mode": "llm", "model": ...}`.                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                        |
| `POST /api/chat`           | The chat turn as Server-Sent Events. 400 when the body isn't JSON, 413 when it is over 16 KB, 422 when it isn't a valid turn.                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                          |
| `GET /images/{file}`       | The dataset's pictures.                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                |

Search matches brand and model name, spaces and punctuation aside ("iphone17", "galaxy-s25"). When a
search finds nothing, `didYouMean` offers the closest spelling from the catalogue's names, with its real
count. The backend refuses to start, with a plain message, when the dataset isn't in the data folder.
Pictures are cached for a day (`Cache-Control`), revalidated by ETag after that.

Rules from the design system that live in the backend: EUR prices only, rounded (`€279`), the lowest on idealo.it
(`prices.py`: matched products with at least one offer, the cheapest per phone; the snapshot's day is in the datasheet's
price note, as prices change daily, and the note links to the cheapest product's page on idealo.it when idealo has one:
`priceUrl`, only an `https://www.idealo.it/` address); `new` (released in the last 90 days, worked out per request) for the "New" badge; "Released" from
`launch.status.released`, else "Announced"; Qualcomm part numbers dropped on cards; wired charging first,
else wireless; highest refresh rate; slider stops and 32-bin histograms on the non-linear scales; IP68 or
better = dust 6 and water 8 or 9; OLED = any display technology with "OLED" in it (AMOLED, LTPO OLED...); the chipset
filter names the datasheet's chipset vendors as buyers know them (`CHIP_MAKERS`: Samsung Exynos, Apple Silicon, Google
Tensor, Huawei Kirin) while the cards keep the chip as the datasheet writes it; At a glance is three or six meters;
the datasheet has no price of its own (GSMArena's is left out, so the page has one price: idealo's); a price filter or price sort leaves phones without a € price out and
says how many.

## The assistant

`src/backend/phonefinder/` is a plain Python library; the API, the regression suite, Evaluation or a notebook all
import the same `Assistant`. The loop, tool schemas, retries, streaming and usage accounting come from
[Pydantic AI](https://pydantic.dev/docs/ai/); the model is reached through the configured provider (OpenRouter by default).

```
phonefinder/catalogue.py   the catalogue in memory: filters, facets, histograms, sort, search, datasheet
phonefinder/format.py      the small formatters (numbers, dates, cards, table cells)
phonefinder/datasheet.py   a record as the datasheet's groups of rows
phonefinder/store.py       DuckDB, in memory: tables phones (flat facts, same definitions as the filters),
                           skus (idealo products: configuration, price), amazon_skus (the same for the Amazon.it
                           listings), datasheets (full nested records), combos. Read-only enforced in code.
phonefinder/amazon.py      Amazon.it listings from Prices' extra (optional, never a phone's price)
phonefinder/components.py  the UI the assistant can produce: validated builders, one chat event each
phonefinder/turn.py        the chat request (Turn), validated: the one way in for the API and scripts
phonefinder/agent.py       Assistant, Conversation, tools; prompts/system.md and prompts/knowledge.md (in that order) are the system prompt
phonefinder/stub.py        the scripted demo (no key): same events
phonefinder/regression/    scenarios, checks, runner, CLI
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
never typed by the model. A chart's arguments are a SELECT, a title and a unit: the query runs on the same read-only
store and its rows become the bars (2 to 12, a label then a value of zero or more), which are also returned to the model
to quote. Unknown slugs, out-of-range counts and a query of the wrong shape go back to the model as a tool error.

| Tool                                                                    | Event              | Design system component |
| ----------------------------------------------------------------------- | ------------------ | ----------------------- |
| `show_picks` (1–3 phones, one-line note, optional "Show all N" filters) | `picks`            | `PhoneCard compact`     |
| `compare` (2–3 phones)                                                  | `compare`          | `CompareTable`          |
| `show_table` (≤10 phones)                                               | `table`            | `PhoneTable`            |
| `show_meter` (price, battery, screen, weight)                           | `meter`            | `SpecMeter`             |
| `show_combos`                                                           | `combos`           | `NetworkCombos`         |
| `show_versions` (one phone; optionally `storage_gb`, `ram_gb`)          | `versions`         | `VersionsCard`          |
| `show_chart` (a SELECT: label, value; 2–12 rows)                        | `chart`            | `BarChart`              |
| `ask_range`, `ask_choice` (ends the turn)                               | `question`         | `ChatQuestion`          |
| `suggest_followups`                                                     | `done.suggestions` | `ChatComposer` chips    |

Events streamed to the UI (Server-Sent Events), one JSON object each:

```
{"type": "typing"}
{"type": "text", "delta": "..."}
{"type": "picks", "items": [{"slug", "note"}], "more": {"count", "href"}}
{"type": "question", "id", "kind": "range"|"choice", "question", "context", "range": {"field", "value"}, "options", "multiple"}
{"type": "compare", "phones": [...], "rows": [...], "note"}
{"type": "table", "items": [card props + "cells"]}
{"type": "meter", "slug", "brand", "name", "label", "value", "at", "min", "max", "bins", "sentence"}
{"type": "combos", "slug", "brand", "name", "capabilities": {...}}
{"type": "versions", "slug", "brand", "name", "href", "versions": [{"label", "price", "detail", "source", "listings": [{"name", "price", "offers", "href"}], "amazon"?: {"price", "detail", "listings"}}]}
{"type": "chart", "title", "bars": [{"label", "value", "display"}], "note"}
{"type": "notice", "message"}
{"type": "error", "message"}
{"type": "done", "suggestions": [...]}
```

The model's text is held until its response is complete, then kept or dropped by what the step called (`Voice` in
`agent.py`): the "I'll check the catalogue" between data tools and the filler after a card never reach the stream, and
the text that does arrives in one piece per step, not token by token.

While a turn waits for the model (it may think for a while before its first token), the stream carries a
`: keep-alive` comment line every 10 s, which the browser ignores: a proxy that drops idle connections keeps this one
open. Next.js's proxy does so after 30 s by default; `next.config.ts` raises it to 30 s above `PHONE_FINDER_TURN_TIMEOUT` (120 s for the default 90 s), so the proxy never cuts a turn the backend still allows.
A stream the browser or a proxy closes mid-turn stops the turn and its model request; the log says `error=ClientGone`.

A turn is `{"session", "text"}` or `{"session", "text", "answer": {"questionId", "value"}}` (the text is
the answer in words), plus `context` (`slug` of the datasheet open, `lastPicks`) and `resume` (an earlier turn in the browser's thread got an answer). The server keeps the
conversation per `session` in memory (the last 8 turns, and at most 150,000 characters, are sent to the model); "New chat" starts a new session.
A conversation is gone after 2 h idle or a backend restart while the browser still shows it (sessionStorage): a
turn with `resume` that finds no history starts with a `notice` event, shown as its own message, saying that the
assistant no longer remembers the messages above and answers this one on its own. A request is validated (`turn.py`): wrong types are refused, a longer message is cut, and the page
context is only used for slugs that are in the catalogue. Limits: 16 KB per request, 2,000
characters per message, 4 turns at once, at most 64 model requests and 512k tokens per turn, 16k output tokens per response (OpenRouter holds a request's
worst case against the key's credit), 90 s per turn. A key out of credit gets its own message in the chat.

**From a script.**

```python
from phonefinder import catalogue, config
from phonefinder.store import DuckStore
from phonefinder.agent import Assistant, Conversation

store = DuckStore(catalogue.load(config.DATA_DIR, config.PRICES_DIR, config.AMAZON_DIR), config.DATA_DIR)
assistant = Assistant(store, model_name="anthropic/claude-sonnet-4.5")   # on PHONE_FINDER_PROVIDER, key from OPENROUTER_API_KEY
result = assistant.run_sync(Conversation(), "Best battery under €300")   # .events .text .usage .tool_calls
```

**Logs and privacy.** The backend logs to the console only, nothing to disk: one line per turn with the
conversation's own random id (cut to 8 characters, never the browser's session id), the model, requests, tokens (and how
many of the input tokens were read from and written to the prompt cache), tool
calls, cost and seconds, plus the error's class when the turn failed; never the user's text, the answer or the tool
arguments. A failed turn also logs the exception, as before. Conversations live in memory only, for 2 h after their last turn. OpenRouter is
asked for each request's cost (`usage.include`) and, by default, to keep prompts off providers that may train on them
(`PHONE_FINDER_DATA_COLLECTION=deny`); `PHONE_FINDER_ZDR=true` also restricts routing to endpoints with zero data
retention, which narrows the providers (some models have none). The providers' own retention is theirs: check it on
OpenRouter for the model you choose.

**Prompt caching.** Every request asks for it (`make_model`): the tool definitions, the fixed system prompt (up to the
per-turn page context) and the conversation up to its last message are marked for caching, with five-minute entries.
Pydantic AI marks them only where the model takes them (Claude through OpenRouter); models that cache on their own,
such as OpenAI's, get no marks. The largest saving is inside a turn: each of its up to 64 requests starts with the
whole of the one before. Past 8 turns, dropping the oldest one changes the prefix and the cache is written again once.

**Regression suite.** It checks that the assistant's answers are right, not whether they lead to a right phone (that is
`../Evaluation/`). `phonefinder/regression/scenarios/*.yaml` hold scripted conversations (user lines, answers to the
assistant's questions, page context) and checks computed against the data: picks satisfy a SQL
predicate, slugs exist, the count in the text equals the count a query returns, every number in the text
appears in what the assistant read or is worked out from it (a rounding within 2%, or a difference, sum, ratio or
percentage of two read numbers that the same answer states), no SQL errors, a chart's bars
equal to a query's rows, a version's widget and price equal to the lowest in `skus` for it (halves rounded up, as the
app does), "that isn't in our data" when asked for reviews or deals, no emoji. A run writes one JSON trace per run (every event and
tool call) and prints pass rate, time, tokens, the share of input tokens read from the prompt cache, tool calls
and cost per run (USD, as OpenRouter reports it; "-" for
an offline model) per scenario and model, and what each model cost in all.

```bash
cd src/backend && uv run python -m phonefinder.regression run -m anthropic/claude-sonnet-4.5,openai/gpt-5 -n 3
```

`-m test` runs the plumbing offline with a stand-in model (its scenarios fail, as they should).
`python -m phonefinder.regression list` shows the scenarios; `--only a,b` picks some; `-s file.yaml` uses your own.

## Frontend structure

- `design/`: the design system's sources, copied from the artifact: `tokens.json`, `bundle.css`,
  `index.d.ts`, `bundle.reference.js` (the React reference), `BRAND.md`. `npm run tokens` (run by `dev`, `build` and `test`) generates `app/styles/tokens.css` (light on `:root`, dark on `[data-theme="dark"]`) and copies
  `bundle.css` to `app/styles/components.css` minus its first line, the Google Fonts `@import` (Instrument Sans is
  self-hosted by `next/font`). No Tailwind; `app/styles/app.css` holds page layout and uses
  tokens only.
- `components/pf/`: the design system's 31 components ported to typed React (plus `Plate`, the picture or brand plate they share), same markup, classes and focus rules.
- `components/app/`: the surfaces: `Catalogue`, `Filters`, `DatasheetView`, `ChatProvider` (one
  conversation across pages, kept in sessionStorage), `ChatDock`, `AppShell` (`.pf-with-chat`).
- `lib/filters.ts`: catalogue state in the URL, section summaries, active-filter tags, slider settings
  (scales from `src/shared/scales.json`, copied to `lib/scales.json` by `npm run tokens`).
- The catalogue's first page is rendered on the server; later changes are fetched in the browser. The
  filter rail applies changes once a control rests (250 ms), so dragging a slider sends one request.
- Theme follows `prefers-color-scheme` (`data-theme` on `<html>`).

### The design system's version

The source is the artifact <https://claude.ai/artifact/WRBigGmSmwSwf82aQiMaRA> (a Design System, "Phone Finder"). `design/`
was copied from it on 2026-11-15 (commit `49f0fae`) and last updated from it on 2026-11-24 (version `1795552604-6474`): `tokens.json`,
`bundle.css`, `index.d.ts` and `bundle.reference.js` (the artifact's `components/bundle.js`) are byte for byte the
artifact's, and `BRAND.md` is its `README.md`. That update took over what had been this app's last departure:
`Datasheet` takes `versions` (the memory configurations, priced on idealo.it) and lists them under the price note
with `PriceVersions`, and `VersionsCard` shows the same list on a card in the chat, for the assistant's `show_versions`.
Both have their guidelines and a preview in the design system, and their styles come from its `bundle.css`. An earlier
update (2026-11-23, version `1795466625-fc37`) took `new` on `Phone` and `priceHref` on `Datasheet`. The datasheet has no
"Price" row of its own (Misc): GSMArena's list price (`misc.price`) is not shown.

**Two departures.** The font: `components.css` has no `@import` of Google Fonts, `next/font` serves it (BRAND.md, React 18 and
`window.PhoneFinder` describe the artifact, not this app). And Amazon: `PriceVersions` (and so `VersionsCard`, which wraps it) shows Amazon.it listings beside idealo's: a
`PhoneVersion` may have `amazon` (`AmazonVersion`, `AmazonListing`, in `components/pf/types.ts`), and the heading names both
shops when one does. A version without it is the design system's, to the DOM. Its few styles are at the end of
`app/styles/app.css` (`.pf-version-amazon`, `.pf-version-amazon-price`, `.pf-listing-source`, `.pf-listing-list-amazon`),
made of the design system's tokens; `design/` itself is still byte for byte the artifact's. The design system does not have it
yet: when it takes it in, `types.ts` and those styles go.

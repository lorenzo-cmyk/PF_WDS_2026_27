# Phone Finder

Part of the `gsmarena-datasheets` repository, next to `Datasheets/` (the scraper and parser whose
output it reads). A web app for choosing a phone from our own catalogue: the 2,149 phones announced 2023–2026 in the
scraped GSMArena dataset. Three surfaces: the **catalogue**, the **datasheet** (`/phone/<slug>`) and
the **chat**. The UI implements the Phone Finder design system
(https://claude.ai/artifact/WRBigGmSmwSwf82aQiMaRA); only the dataset's values are shown, and a
missing value reads "Not listed".

```
src/backend    FastAPI: reads the parsed JSONL at startup, serves search, datasheets, pictures, chat stream
src/frontend   Next.js (App Router, TypeScript): the three surfaces, built from the design system
src/shared     scales.json: slider stops, steps and "at least" thresholds, read by both
```

## Run it

Backend (Python 3.12+, port 8077):

```bash
cd src/backend && python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
```

```bash
cd src/backend && .venv/bin/uvicorn app.main:app --port 8077 --reload
```

Frontend (Node 20+, port 3077):

```bash
cd src/frontend && npm install && npm run dev
```

Then open http://localhost:3077.

### Settings

| Where | Variable | Default |
| --- | --- | --- |
| backend | `PHONE_FINDER_DATA_DIR`: the scraper's `data/` folder (`parsed/datasheets.jsonl`, `parsed/combos.jsonl`, `images/`) | `../Datasheets/data` in this repository |
| backend | `PHONE_FINDER_CORS_ORIGINS`: origins allowed to call the API directly (the chat) | `http://localhost:3077,http://127.0.0.1:3077,http://localhost:3000` |
| frontend | `BACKEND_URL`: the backend for the Next.js rewrites and server-side fetches | `http://localhost:8077` |
| frontend | `NEXT_PUBLIC_CHAT_URL`: the backend the browser streams the chat from | `http://localhost:8077` |
| frontend | `NEXT_PUBLIC_CHAT_TRANSPORT`: `sse` (HTTP streaming) or `ws` (WebSocket) | `sse` |

The dataset is read where it is; nothing is copied or modified.

## Backend API

| Endpoint | What |
| --- | --- |
| `GET /api/phones` | Catalogue search. Filters `q`, `price=lo-hi`, `brand=a,b`, `year`, `screen`, `weight` (at most), `battery`, `refresh`/`ram`/`storage` (at least), `f=5g,nfc,esim,wireless,jack,card,ip68`; `sort` (`released`, `price`, `battery`, `screen`, `weight`, `ram`, `storage`, `charging`, `refresh`) and `dir`; `page` (24 per page); `items=0` for counts only. Returns card props and table cells, plus facets computed on the filtered set (each control's counts and histogram apply every *other* filter), `relax` (phones each filter would bring back if removed, for the empty state), `facets.missing` (phones a filter leaves out because they lack that value; the panel says so), `hiddenBySort` and `didYouMean`. |
| `GET /api/phones/{slug}` | The datasheet: header fields, At a glance (four SpecMeters), every group with the design system's row labels, and "Network combos" from the `capabilities` block of `combos.jsonl` only. 404 when the slug isn't in the catalogue. |
| `GET /api/cards?slugs=a,b` | Card props for the chat's picks. |
| `GET /api/chat/info` | `{"mode": "stub"}` while the scripted demo answers; the chat's welcome says it's a demo. |
| `POST /api/chat` | The chat turn as Server-Sent Events. |
| `WS /api/chat/ws` | The same events over a WebSocket. |
| `GET /images/{file}` | The dataset's pictures. |

Data quirks that come from the parser (trailing commas, one malformed dimensions entry, three phones
with two combos rows) are listed in `../Datasheets/TODO.md`.

Search matches brand and model name, spaces and punctuation aside ("iphone17", "galaxy-s25"). When a
search finds nothing, `didYouMean` offers the closest spelling from the catalogue's names, with its real
count. The backend refuses to start, with a plain message, when the dataset isn't in the data folder.
Pictures are cached for a day (`Cache-Control`), revalidated by ETag after that.

Rules from the design system that live in the backend: EUR prices only, rounded (`€279`); "Released" from
`launch.status.released`, else "Announced"; Qualcomm part numbers dropped on cards; wired charging first,
else wireless; highest refresh rate; slider stops and 32-bin histograms on the non-linear scales; IP68 or
better = dust 6 and water 8 or 9; a price filter or price sort leaves phones without a € price out and
says how many.

## The chat (stub)

The chatbot isn't chosen yet. `src/backend/app/chat.py` is a **scripted stub** that speaks the final
protocol, so the UI is complete and testable. Each event is one thing the UI renders:

```
{"type": "typing"}
{"type": "text", "delta": "..."}                                   streamed into the assistant's message
{"type": "picks", "items": [{"slug", "note"}], "more": {"count", "href"}}
{"type": "question", "id", "kind": "range"|"choice", "question", "range": {"field", "value"}, "options", "multiple", "context"}
{"type": "compare", "phones": [...], "rows": [{"label", "values", "raw", "better"}], "note"}
{"type": "error", "message"}
{"type": "done", "suggestions": [...]}
```

A turn sends `{"text"}` or `{"answer": {"questionId", "value", "context"}}`, plus `context` (`slug` of
the datasheet open, `lastPicks`). The stub's replies are scripted, but every phone and number in them
comes from the catalogue. It handles: "Help me choose" (budget slider, then priorities, then three
picks), "Best battery for my budget", "Compare …" (names in the message, or the last picks),
"Tell me about the …", and simple requests ("under €300", "small", "light", "battery", "5G",
"cheaper"). The message `/error` returns the error event, to test that state.

To plug in the real chatbot, replace `Script` in `chat.py` with a generator that yields the same events,
and set `MODE` to something other than `"stub"`; nothing in the frontend changes. The client side is `src/frontend/lib/chat.ts` (`ChatTransport`, with
`sseTransport` and `wsTransport`).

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

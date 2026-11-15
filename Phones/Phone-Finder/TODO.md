# Phone Finder TODO

State on 2026-11-15: catalogue, datasheet and chat UI work end to end on the real dataset, on phones
and laptops, light and dark. The chat answers with a scripted stub. Work is on the `phone-finder`
branch, not merged yet.

## Decisions to take (design system)

- [ ] **Price sort.** The brand book says a price sort leaves out phones without a € price; the
  Select and PhoneTable READMEs say phones without the value go last. The app leaves them out and says
  how many. Pick one rule and fix the design system to match.
- [ ] **Other currencies on the datasheet.** The brand book says "never another currency"; the
  Datasheet README says Misc → Price lists every amount the dataset holds ($, £, €). The app shows
  them all. Pick one.
- [ ] **"New" badge.** Badge defines a `new` tone (released in the last three months); the reference
  PhoneCard never shows it. Decide whether cards show it.

## The real chatbot

- [ ] Choose the model and the transport (SSE works through the Next.js proxy; WebSocket doesn't go
  through the rewrites, so it needs a direct connection or a proxy set up for it).
- [ ] Replace `Script` in `src/backend/app/chat.py` with the real assistant, yielding the same events
  (`text`, `picks`, `question`, `compare`, `error`, `done`); set `MODE` to something other than
  `"stub"` so the welcome stops saying "demo". The frontend needs no change.
- [ ] Give it the catalogue as tools (`catalogue.search`, `compare_event`, the datasheet) instead of
  letting it write values: numbers, counts and "Show all N" links stay exact.
- [ ] Check its output on the server before it reaches the UI: slugs exist in the catalogue, events
  match the protocol. "Only our data" is enforced in code, not left to the prompt.
- [ ] Brand-book rules: one question at a time, at most three before suggesting phones, each pick
  with a one-line reason from the data, "that isn't in our data" for anything else, no emoji.
- [ ] Before it's public: rate limits, a maximum request size, possibly sign-in; decide what is
  logged and for how long.
- [ ] Remove the `/error` test command, or keep it out of production.

## Prices

- [ ] When real prices arrive: drop "prices are approximate" from the count line and "Approximate"
  under the datasheet price (`priceNote`), as the brand book says.

## Quality

- [ ] Try Firefox and Safari on iPhone: only Chrome was checked. The sliders rely on per-browser CSS.
- [ ] Make the API contract explicit: Pydantic response models in FastAPI, and TypeScript types
  generated from the OpenAPI schema instead of the hand-written `src/frontend/lib/api.ts`.
- [ ] Set up a linter for each side (ESLint for the frontend, ruff for the backend).
- [ ] `src/backend/app/format.py` rebuilds datasheet text from structured fields with many special
  cases. After each new parse, render every datasheet and look for odd strings (empty brackets,
  trailing commas). All 2,149 rendered cleanly on 2026-11-15 except the parser issues below.
- [ ] Record which version of the design system artifact `src/frontend/design/` was copied from
  (https://claude.ai/artifact/WRBigGmSmwSwf82aQiMaRA), and how to bring a newer version in: copy the
  files, then port component changes into `components/pf/`.

## Deploy

- [ ] Choose hosting for the backend and the frontend.
- [ ] Production settings: `BACKEND_URL`; `NEXT_PUBLIC_*` are fixed at build time; build with
  `NEXT_PUBLIC_CHAT_URL=""` so the chat goes through the same origin (as the 2026-11-15 tunnel build
  did); `PHONE_FINDER_CORS_ORIGINS`.
- [ ] Run as services (Dockerfile or process manager), with restarts and logs.
- [ ] Serve pictures directly or from a CDN rather than through the Next.js proxy.
- [ ] A new parse needs a backend restart: add a reload, or plan restarts with data updates.
- [ ] When a database replaces the JSON Lines files: move the in-memory facet counts and histograms
  (`catalogue.search`) to aggregate queries.

## Elsewhere

- [ ] Parser issues found while building the app: `../Datasheets/TODO.md` (three phones with two
  combos rows, trailing commas in list items, one malformed dimensions entry).
- [ ] Open the pull request `phone-finder` → `main` and merge it.

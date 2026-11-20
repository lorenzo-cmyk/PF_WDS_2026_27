# Phone Finder TODO

State on 2026-11-17: catalogue, datasheet and chat UI work end to end on the real dataset (2,295
phones), on phones and laptops, light and dark. The chat answers with a scripted stub. The work is on
`main`.

## Decisions to take (design system)

- [ ] **Price sort.** The brand book says a price sort leaves out phones without a € price; the
      Select and PhoneTable READMEs say phones without the value go last. The app leaves them out and says
      how many. Pick one rule and fix the design system to match.
- [ ] **Other currencies on the datasheet.** The brand book says "never another currency"; the
      Datasheet README says Misc → Price lists every amount the dataset holds ($, £, €). The app shows
      them all, including ₹ and CAD (CAD has no symbol in `format.CURRENCY`, so it reads `12 CAD`; 8
      phones). Pick one.
- [ ] **"New" badge.** Badge defines a `new` tone (released in the last three months); the reference
      PhoneCard never shows it. Decide whether cards show it.

## The assistant

Built on branch `phone-finder-llm` (see README, "The assistant"). Never run against the real
OpenRouter yet: no key was available, everything was tested with scripted models.

- [ ] First live run: set `OPENROUTER_API_KEY`, try the chat by hand, then
      `python -m phonefinder.bench run -m <models> -n 3`; read the traces, fix the prompt and the checks.
- [ ] Choose the model(s): compare on the benchmark (pass rate, time, tokens). Check that the model id
      default in `config.py` exists on OpenRouter.
- [ ] Cost: `openrouter_usage` is requested but only tokens are reported; add cost per run to the
      benchmark summary once the real response shape is seen.
- [ ] More scenarios from real use; an LLM-judged rubric for tone and the one-line notes if the
      programmatic checks are not enough.
- [ ] `numbers_grounded` is a string match on numbers the assistant read; derived figures (a difference,
      a rounded value) count as ungrounded. Decide whether to loosen it or require components for numbers.
- [ ] The system prompt says "at most three questions before phones"; it is checked in the benchmark,
      not enforced in code.
- [ ] Spend cap: set a daily limit on the key in OpenRouter. The app limits a turn (10 requests, 120k
      tokens) but not a day. No rate limit per client: few users expected; add one before it is public.
- [ ] What is logged and for how long (errors only now). OpenRouter is asked not to keep prompts
      (`data_collection: deny`); check that this still limits the providers you want.
- [ ] A chart component for arbitrary query results would have to be added to the design system first.
- [ ] Sessions live in memory (2 h): a backend restart ends every conversation, while the chat in the browser still
      shows it (sessionStorage).
- [ ] Remove the `/error` test command, or keep it out of production (stub mode only).
- [ ] WebSocket has no Origin check (no auth to protect yet).

## Prices

- [ ] 496 of the 2,295 phones have no € price (343 have no price at all); the brand book says every
      phone is due to get one. Until then a price filter or sort leaves them out and says how many.
- [ ] When real prices arrive: drop "prices are approximate" from the count line and "Approximate"
      under the datasheet price (`priceNote`), as the brand book says.

## Quality

- [ ] Try Firefox and Safari on iPhone: only Chrome was checked. The sliders rely on per-browser CSS.
- [ ] The schema made `launch.status.state`, `display.type.technology`, `network.technologies` and
      `sound.loudspeaker.present` optional (and added `loudspeaker.unspecified`). `format.py` and `datasheet.py` handle
      their absence, but no current record lacks them, so check again after a new parse.
- [ ] Make the API contract explicit: the chat request is a Pydantic model (`phonefinder/turn.py`); the responses
      are not yet. Add response models in FastAPI, and generate TypeScript types from the OpenAPI schema instead of
      the hand-written `src/frontend/lib/api.ts`.
- [ ] No frontend tests yet (the backend has 90): a runner for `lib/filters.ts` and the chat transports would be
      the start.
- [ ] CI: nothing runs the backend tests, black and pylint, and the frontend's `npm run check` on a push.
- [ ] `src/backend/phonefinder/datasheet.py` (with `format.py`) rebuilds datasheet text from structured fields with many special
      cases. `tests/test_catalogue.py` renders every datasheet and looks for odd strings (empty brackets, trailing
      commas, stray spaces): run it after each new parse. It found three (a CPU with only a scope, a chipset with only
      its process, a dimensions record with only a note), now fixed.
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

- [x] Parser issues found while building the app (combos rows matching the same phone, trailing
      commas in list items, one malformed dimensions entry): fixed in the parsers.

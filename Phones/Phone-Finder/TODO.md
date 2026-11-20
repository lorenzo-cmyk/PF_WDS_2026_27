# Phone Finder TODO

State on 2026-11-20: catalogue, datasheet and chat work end to end on the real dataset (2,295
phones), on phones and laptops, light and dark. The chat answers with the LLM assistant (OpenRouter) when
`OPENROUTER_API_KEY` is set, else with a scripted demo.

For internal use, by decision: no spend cap or per-client rate limit beyond the per-turn limits, no frontend tests, no CI.

Prices are euros only, and they are MSRP: the list prices of the datasheets, which can differ from store prices
(discounts, promotions). The app calls them MSRP, never "approximate"; a phone without a € price simply has none
listed. Other currencies are never shown, on cards, datasheets or in the assistant's answers. The design
system's brand book still says "approximate" and "every phone is due to get a price": to correct there.
A price filter or sort leaves out phones without a € price and says how many (the design system's READMEs
that say such phones "go last" are the ones to correct).

Cards and datasheets show a "New" badge for phones released in the last three months (`catalogue.NEW_DAYS`).

Deployment is a demo of a few hours, started by hand (README, "Run it"): one `.env`, the backend on `uv run`, the
frontend on `npm start`, everything through the Next.js proxy (the only public address). The dataset is read once at
start; a new parse means restarting. No Docker, no process manager, no CDN, no logs beyond the console.

The assistant is left as free as possible: its limits are the per-turn ones (requests, tokens, time) and the
read-only store; the system prompt guides how many questions it asks, nothing enforces it in code.

## The assistant

The assistant has been tried against OpenRouter by hand (see README, "The assistant").

- [ ] Choose the model(s): compare on the benchmark (pass rate, time, tokens). Check that the model id
      default in `config.py` exists on OpenRouter.
- [ ] Cost: `openrouter_usage` is requested but only tokens are reported; add cost per run to the
      benchmark summary (read the real response shape from a trace).
- [ ] More scenarios from real use; an LLM-judged rubric for tone and the one-line notes if the
      programmatic checks are not enough.
- [ ] `numbers_grounded` is a string match on numbers the assistant read; derived figures (a difference,
      a rounded value) count as ungrounded. Decide whether to loosen it or require components for numbers.
- [ ] What is logged and for how long (errors only now). OpenRouter is asked not to keep prompts
      (`data_collection: deny`); check that this still limits the providers you want.
- [ ] A chart component for arbitrary query results would have to be added to the design system first.
- [ ] Sessions live in memory (2 h): a backend restart ends every conversation, while the chat in the browser still
      shows it (sessionStorage).

## Quality

- [ ] Try Firefox and Safari on iPhone: only Chrome was checked. The sliders rely on per-browser CSS.
- [ ] The schema made `launch.status.state`, `display.type.technology`, `network.technologies` and
      `sound.loudspeaker.present` optional (and added `loudspeaker.unspecified`). `format.py` and `datasheet.py` handle
      their absence, but no current record lacks them, so check again after a new parse.
- [ ] The chat's events are not in the API contract (`lib/chat.ts` is hand-written): Pydantic models for them
      would let the OpenAPI schema and the generated types cover them too.
- [ ] `src/backend/phonefinder/datasheet.py` (with `format.py`) rebuilds datasheet text from structured fields with many special
      cases. `tests/test_catalogue.py` renders every datasheet and looks for odd strings (empty brackets, trailing
      commas, stray spaces): run it after each new parse. It found three (a CPU with only a scope, a chipset with only
      its process, a dimensions record with only a note), now fixed.
- [ ] Record which version of the design system artifact `src/frontend/design/` was copied from
      (https://claude.ai/artifact/WRBigGmSmwSwf82aQiMaRA), and how to bring a newer version in: copy the
      files, then port component changes into `components/pf/`.

## Elsewhere

- [x] Parser issues found while building the app (combos rows matching the same phone, trailing
      commas in list items, one malformed dimensions entry): fixed in the parsers.

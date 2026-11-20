# Phone Finder TODO

State on 2026-11-20: catalogue, datasheet and chat work end to end on the real dataset (2,295
phones), on phones and laptops, light and dark. The chat answers with the LLM assistant (OpenRouter) when
`OPENROUTER_API_KEY` is set, else with a scripted demo.

Chrome only: no other browser is supported or tried.

For internal use, by decision: no spend cap or per-client rate limit beyond the per-turn limits, no CI, and the chat's streamed events stay
described by hand in `lib/chat.ts` (the HTTP responses have generated types, the events do not).

Prices are euros only, and they are MSRP: the list prices of the datasheets, which can differ from store prices
(discounts, promotions). The app calls them MSRP, never "approximate"; a phone without a € price simply has none
listed. Other currencies are never shown, on cards, datasheets or in the assistant's answers. The design
system's brand book still says "approximate" and "every phone is due to get a price": to correct there.
A price filter or sort leaves out phones without a € price and says how many (the design system's READMEs
that say such phones "go last" are the ones to correct).

Cards and datasheets show a "New" badge for phones released in the last 90 days (`catalogue.NEW_DAYS`).

Deployment is a demo of a few hours, started by hand (README, "Run it"): one `.env`, the backend on `uv run`, the
frontend on `npm start`, everything through the Next.js proxy (the only public address). The dataset is read once at
start; a new parse means restarting. No Docker, no process manager, no CDN, no logs beyond the console.

The assistant is left as free as possible: its limits are the per-turn ones (requests, tokens, time) and the
read-only store; nothing limits how many questions it asks, in the prompt or in the code.

## The assistant

The assistant has been tried against OpenRouter by hand (see README, "The assistant"), last on 2026-11-20 with the
free `nvidia/nemotron-3.5-super-vl:free` (the model in the dev `.env`): picks, a numeric answer and a follow-up work.
The per-turn limit of 10 requests was too tight for it (a camera question used all of them and ended in the error), so
it is 25 now. Seen and left as they are, because they are the model's choices, not the code's: after `show_picks`
it sometimes repeats its sentence, and "compare the top two" got a question instead of a comparison.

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

## Elsewhere

- [x] Parser issues found while building the app (combos rows matching the same phone, trailing
      commas in list items, one malformed dimensions entry): fixed in the parsers.

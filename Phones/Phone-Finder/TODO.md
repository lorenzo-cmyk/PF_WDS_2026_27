# Phone Finder TODO

State on 2026-11-23: catalogue, datasheet and chat work end to end on the real dataset (655
phones: those with an idealo price, of the 2,300 datasheets; the final Datasheets and Prices snapshots of 2026-11-23), on phones and laptops, light and dark. The chat answers with the LLM assistant (OpenRouter) when
`OPENROUTER_API_KEY` is set, else with a scripted demo.

Chrome only: no other browser is supported or tried.

For internal use, by decision: no spend cap or per-client rate limit beyond the per-turn limits, no CI, and the chat's streamed events stay
described by hand in `lib/chat.ts` (the HTTP responses have generated types, the events do not).

Prices are euros only, and each is the lowest price on idealo.it for the phone (Prices' matches, newest snapshot; see
README): the app says "lowest price on idealo.it", never "approximate" or MSRP. **A phone with no valid idealo offer is
not in the catalogue** (1,645 of 2,300 on the 2026-11-23 snapshot), so every phone has a price. Because of that the
price filter's and sort's "N hidden, no price" handling never fires; it is kept in case a phone without a price is ever
let in. Prices are those of the snapshot's day: a new Prices snapshot, like a new parse, needs a backend restart.
Prices' matching decides what is in the catalogue: a phone idealo sells under another name, or one the matching did not
place, silently drops out. After each snapshot, work through its `review.tsv` (ambiguous and unmatched products; see
`Prices/README.md`) before restarting the backend.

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

Waiting for a decision on how to evaluate the models:

- [ ] Choose the model(s): compare on the benchmark (pass rate, time, tokens, cost). Check that the model id
      default in `config.py` exists on OpenRouter.
- [ ] More scenarios from real use; an LLM-judged rubric for tone and the one-line notes if the
      programmatic checks are not enough. None uses `show_chart` yet.

Done on 2026-11-23, not yet tried against a real model:

- [x] Cost: the benchmark summary has the cost per run and per model, from OpenRouter's `usage.cost`, which Pydantic
      AI puts in each response's `provider_details` (read from its source, not from a real trace: check the first
      paid run shows a number, not "-").
- [x] `numbers_grounded` accepts derived figures: a rounding within 2% of a number read, or a difference, sum, ratio or
      percentage of two numbers read that the same answer states.
- [x] Logging: one content-free line per turn on the console (README, "Logs and privacy"); nothing on disk.
      `PHONE_FINDER_ZDR=true` restricts OpenRouter to zero-data-retention endpoints.
- [x] `BarChart` in the design system (version `1795431581-d744`) and the `show_chart` tool: the assistant gives a
      SELECT, the bars come from its rows.
- [x] A conversation the server lost (restart, 2 h idle) while the browser still shows it: a notice says so.
- [x] Prompt caching on (tools, system prompt, conversation), with the cache's share of input tokens in the log and the
      benchmark. Checked offline that the marks reach a Claude request; check on the first paid run that the "cached"
      column is not 0%.
- [x] A turn whose model took over 30 s to start was cut off by Next.js's proxy (seen with
      `google/gemini-4-hydrogen`): the chat stream now sends a keep-alive every 10 s, the proxy allows 120 s, and a turn
      cut off by the client is logged as `ClientGone`.

## Elsewhere

- [x] Parser issues found while building the app (combos rows matching the same phone, trailing
      commas in list items, one malformed dimensions entry): fixed in the parsers.

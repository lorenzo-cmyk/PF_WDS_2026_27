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

The assistant has been tried against OpenRouter by hand (see README, "The assistant"). On 2026-11-20 with the free
`nvidia/nemotron-3.5-super-vl:free` (the model in the dev `.env`): picks, a numeric answer and a follow-up work. The
per-turn limit of 10 requests was too tight for it (a camera question used all of them and ended in the error), so it
is 25 now. Seen and left as they are, because they are the model's choices, not the code's: after `show_picks` it
sometimes repeats its sentence, and "compare the top two" got a question instead of a comparison. On 2026-11-23 with
`google/gemini-4-hydrogen` (Italian, a budget then a choice question): the question turn took 4 requests, 13 s and
$0.029, a third of its input read from Gemini's own cache; the next turn took over 30 s to start and was cut off by
the Next.js proxy (fixed: keep-alive, below), and after the fix it answered with picks.

How the models are evaluated is decided (2026-11-23): in `../Evaluation/`, on the quality of the phone a user ends
with, against an exact oracle, with LLM-simulated users; five interfaces compared (the catalogue's filters, this
assistant, the assistant unable to ask, an LLM with the catalogue in its prompt, an LLM with no data). See its README,
`PLAN.md` (the remaining runs, within $5) and the proposal in `paper/`. Pilot on 24 profiles: with DeepSeek V4.1 Flash
the assistant finds the best phone for 75% of the profiles, the same model with no data for 12%. The benchmark here
(`phonefinder/bench/`) stays as the check of the assistant's behaviour (grounded numbers, refusals, components).

- [ ] Choose the model(s): from the Evaluation's main study (`PLAN.md`, phase 1: DeepSeek V4.1 Flash and GPT-6 Luna
      in this harness), with this benchmark as the regression check. Waiting on the OpenRouter key's limit.
- [x] The model id default in `config.py` (`anthropic/claude-sonnet-4.5`) exists on OpenRouter (checked 2026-11-23).
- [ ] More scenarios from real use; an LLM-judged rubric for tone and the one-line notes if the
      programmatic checks are not enough. None uses `show_chart` yet.

To check on the first paid benchmark run, with a Claude model among the ones compared:

- [ ] The `$/run` column shows a number, not "-" (the cost is read where Pydantic AI's source puts it, not yet seen in
      a real trace).
- [ ] The `cached` column is not 0% (the cache marks reach a Claude request: checked offline only).
- [ ] `show_chart` draws a chart the answer agrees with (never tried with a real model).

Done on 2026-11-23:

- [x] Cost per run and per model in the benchmark summary, from OpenRouter's `usage.cost`.
- [x] `numbers_grounded` accepts derived figures: a rounding within 2% of a number read, or a difference, sum, ratio or
      percentage of two numbers read that the same answer states.
- [x] Logging: one content-free line per turn on the console (README, "Logs and privacy"); nothing on disk.
      `PHONE_FINDER_ZDR=true` restricts OpenRouter to zero-data-retention endpoints.
- [x] `BarChart` in the design system (version `1795431581-d744`) and the `show_chart` tool: the assistant gives a
      SELECT, the bars come from its rows.
- [x] A conversation the server lost (restart, 2 h idle) while the browser still shows it: a notice says so.
- [x] Prompt caching on (tools, system prompt, conversation), with the cache's share of input tokens in the log and the
      benchmark.
- [x] The chat stream sends a keep-alive every 10 s while the model is silent and the proxy allows 120 s, so a slow
      first token no longer cuts the turn off; a turn the client closed is logged as `ClientGone`.
- [x] The datasheet's price note links to the product's page on idealo.it, when idealo has one.

## Elsewhere

- [ ] Design system: the component previews (`SpecMeter`, `CompareTable`, the catalogue screens) still show the
      2026-11-15 dataset (2,149 phones, GSMArena's approximate prices), while its brand book says examples use real
      records. Refresh them from the current catalogue.
- [ ] Design system: carry over this app's departures, so they stop being departures: `priceHref` on `Datasheet` (the
      price note as a link to idealo.it) and the "New" badge's 90 days (its types say three months).
- [ ] pylint's one warning, `tests/test_catalogue.py`: `copy` imported twice.
- [x] Parser issues found while building the app (combos rows matching the same phone, trailing
      commas in list items, one malformed dimensions entry): fixed in the parsers.

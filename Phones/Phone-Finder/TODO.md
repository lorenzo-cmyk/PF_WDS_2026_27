# Phone Finder TODO

State on 2026-11-23: catalogue, datasheet and chat work end to end on the real dataset (655 phones: those with an
idealo price, of the 2,300 datasheets; the Datasheets and Prices snapshots of 2026-11-23), on phones and laptops, light
and dark. The chat answers with the LLM assistant (OpenRouter) when `OPENROUTER_API_KEY` is set, else with a scripted
demo. What is done is described in the README; this file keeps the decisions and what is left.

## Decisions

- Chrome only: no other browser is supported or tried.
- For internal use: no spend cap or per-client rate limit beyond the per-turn limits, no CI. The chat's streamed events
  stay described by hand in `lib/chat.ts` (the HTTP responses have generated types, the events do not).
- Deployment is a demo of a few hours, started by hand (README, "Run it"): one `.env`, the backend on `uv run`, the
  frontend on `npm start`, everything through the Next.js proxy. No Docker, process manager, CDN or logs beyond the
  console.
- Prices are euros, the lowest on idealo.it (Prices' newest snapshot): the app says "lowest price on idealo.it", never
  "approximate" or MSRP. **A phone with no valid idealo offer is not in the catalogue**, so the "N hidden, no price"
  handling never fires; it is kept in case such a phone is ever let in.
- The dataset and prices are read once at start. After a new parse or Prices snapshot: work through the snapshot's
  `review.tsv` (`Prices/README.md`; a phone the matching misses silently drops out), then restart the backend.
- The assistant is left as free as possible: its only limits are the per-turn ones (25 requests, tokens, time) and the
  read-only store; nothing limits how many questions it asks. Its quirks (repeating a sentence after `show_picks`,
  answering "compare the top two" with a question) are the model's choices and are left alone.

## The assistant

How the models are evaluated is decided: in `../Evaluation/`, on the phone a simulated user ends with, against an exact
oracle (README, `PLAN.md`, `paper/`). Pilot on 24 profiles: with DeepSeek V4.1 Flash this assistant finds the best
phone for 75% of them, the same model with no data for 12%. The benchmark here (`phonefinder/bench/`) stays the check of
behaviour (grounded numbers, refusals, components); whether the user ends with a good phone is the Evaluation's job.

- [ ] Choose the model: from the Evaluation's main study (`PLAN.md`, phase 1: DeepSeek V4.1 Flash and GPT-6 Luna in
      this harness), with the benchmark as the regression check. Waiting on the OpenRouter key's limit.
- [ ] `show_chart` with a real model: never called in the Evaluation's 48 paid assistant dialogues, nor in the
      benchmark's scenarios. Add a scenario that asks for a chart and check the answer agrees with the bars.
- [ ] An LLM-judged rubric for tone and the one-line notes, only if the programmatic checks turn out not to be enough.

Verified by the Evaluation's pilot (24 dialogues with `anthropic/claude-haiku-5.5` through this assistant, the same
`turn_cost` and cache marks the benchmark reads): the cost is read on every turn, and 90% of the input came from the
cache. The benchmark's `$/run` and `cached` columns use those figures, so they need no separate check.

Fixed on 2026-11-23 after a review: the 90 s turn limit now holds after the first words (the API runs a turn in one
task); "Show all N" links keep every filter; each response is capped at 16k output tokens, so a key with little credit
still works; the chat keeps a cut-off reply's words and retries a failed turn as a whole.

## Elsewhere

- [ ] Design system: the component previews (`SpecMeter`, `CompareTable`, the catalogue screens) still show the
      2026-11-15 dataset (2,149 phones, GSMArena's approximate prices), while its brand book says examples use real
      records. Refresh them from the current catalogue.
- [ ] Design system: carry over this app's departures, `priceHref` on `Datasheet` (the price note as a link to
      idealo.it) and the "New" badge's 90 days (its types say three months).

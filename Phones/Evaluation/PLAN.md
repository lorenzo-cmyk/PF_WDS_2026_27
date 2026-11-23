# Plan to finish the evaluation within $5

## Status on 2026-11-23

| step                                   | state                                                                   |
| -------------------------------------- | ----------------------------------------------------------------------- |
| design, code, tests (89, 99% coverage) | done; reviewed (`REVIEW.md`), every finding fixed                       |
| profiles                               | frozen: `profiles/v1.jsonl` (300, seed 1)                               |
| pilots (paid, $3.52 recorded)          | done: `results/2026-11-23-pilots/` (re-judged after the review)         |
| free fidelity probe                    | done: `results/2026-11-23-free-probe/`; Nemotron 3 Ultra faithful 12/12 |
| phase 0, calibration                   | not run: waiting on the OpenRouter key's limit (+$5)                    |
| phase 1, main study                    | not run                                                                 |
| phase 2, second simulator              | not run (simulator validated by the free probe)                         |
| analysis, paper                        | the proposal is written (`paper/main.pdf`); results to fill in          |
| data on S3                             | `scaleway:gsmarena-dump/gsmarena-datasheets/Evaluation/` (see README)   |

Written 2026-11-23, after the pilots used up the first $5. The models were chosen from OpenRouter's API (prices,
cache prices, the Artificial Analysis indices it returns) and the runs sized from the token usage measured in the
pilots (`runs/*-pilot.jsonl`).

## What the pilots cost, and why

Measured per dialogue with DeepSeek V4.1 Flash:

| per dialogue                          | assistant | noq (est.) | bare    | context |
| ------------------------------------- | --------- | ---------- | ------- | ------- |
| the system tested                     | $0.0076   | ~$0.005    | $0.0066 | $0.011  |
| Claude Opus 5.5 as the simulated user | $0.035    |            | $0.037  | $0.04   |

Recorded spend across the pilots: $3.52, of which $2.84 (81%) was the simulated user, $0.28 the assistant arms,
$0.22 the extractors, $0.17 the bare LLM and $0.02 the context LLM. The simulated user costs 5x the system it tests:
the plan starts from it.

## The simulated user

- **Primary: `anthropic/claude-haiku-5.5`.** Intelligence 36.5, decision index 76.5 (the highest decision score
  listed), about $0.001 per dialogue (35x less than Opus). No assistant tested is from Anthropic: no family bias.
- **Second, for robustness: `nvidia/nemotron-3-ultra-550b-a55b:free`** (another family, $0). Free probe on the first
  12 profiles (`results/2026-11-23-free-probe/`): right budget, must-haves and top priority in 12 of 12, priority
  recall 0.91 at high vagueness and 1.00 at low, one borderline invented wish (the camera "decent enough"). Gemma 4
  31B, the other free candidate, was blocked by its provider's rate limit and is dropped. The free extractor
  (Nemotron 3.5 Super) misread some openings, so the extractors stay paid models: Sonnet 5.5 for the probe (as in the
  Opus probe, so the two compare) and Haiku 5.5 for the phones a reply names in `converse`.
- **Calibration against Opus**: the 24 pilot profiles already have dialogues with Opus as the user (harness and bare,
  DeepSeek). Replaying them with Haiku shows whether the cheaper simulator changes the results. **A caveat to decide
  on**: the Opus dialogues ran before the review's fixes (the persona, how replies are rendered, DONE, `lastPicks`,
  and phones the assistant named only in its text, which were not read then and are now). A gap between Haiku and
  Opus would mix the simulator with those changes, and the harness's top-1 may come out higher now for that reason
  alone. Either replay 6 of the pilot profiles (one per family x vagueness cell) with Opus on the current code, harness
  and bare, 12 dialogues, about $0.45, and calibrate on those; or calibrate against the old dialogues and say so in
  the paper. The first is cleaner but takes a tenth of the budget.

## The models tested

| model                               | family   | intelligence (AA)    | $/dialogue, harness | why                                |
| ----------------------------------- | -------- | -------------------- | ------------------- | ---------------------------------- |
| `deepseek/deepseek-v4.1-flash`      | DeepSeek | 32.6                 | $0.0076 (measured)  | piloted already, good and cheap    |
| `openai/gpt-6-luna`                 | OpenAI   | 27.9 (decision 75.7) | ~$0.005-0.008       | newest cheap model, another family |
| `nvidia/nemotron-3.5-super-vl:free` | NVIDIA   | -                    | $0                  | optional, within the free quota    |

Strong models do not fit: GPT-6.1 Terra, Gemini 4 Hydrogen and Qwen4 Max cost $0.04-0.06 per harness dialogue and
$0.08-0.12 with the catalogue in the prompt, $0.20+ per profile for the four arms. The paper covers small models and
says so.

## Phases

| phase                  | what                                                                                                             | dialogues | estimate     |
| ---------------------- | ---------------------------------------------------------------------------------------------------------------- | --------- | ------------ |
| **0. Calibration**     | probe Haiku 5.5 as the user (24 interviews); replay DeepSeek harness and bare on the 24 Opus profiles with Haiku | 48 + 24   | $0.45        |
| checkpoint             | `agree`: adopt Haiku if top-1 per arm stays within 10 points of Opus and the chosen phone matches for 70%+       |           |              |
| **1. Main study**      | 48 profiles (16 per family) x 4 arms (assistant, noq, bare, context) x DeepSeek, then GPT-6 Luna                 | 384       | $3.3-4.0     |
| checkpoint             | after DeepSeek, read the real spend on the key and resize Luna's run if needed                                   |           |              |
| **2. Simulator check** | 18 profiles (3 per cell), DeepSeek harness and bare, with Nemotron 3 Ultra (free) as the user                    | 36        | $0.25        |
| filters, random        | the same 48 profiles                                                                                             | -         | $0           |
| **Total**              |                                                                                                                  |           | **$4.0-4.7** |

Phase 1's estimate includes the extractor reading the assistant's text (about $0.0015 per assistant or noq dialogue,
$0.3 in all), which the pilot's $0.0076 per assistant dialogue left out. Margin $0.3-1.0 against the $5, mostly for
reasoning tokens; with the replay of the caveat above it is thinner still, and Luna's run is the one to shrink. Hard stop: the key is read after every phase and the runs stop at
$4.50 spent. Time: about 2-3 hours for phases 0-1 at 4 dialogues at a time; phase 2 is slower (free model, about 20
requests a minute and 1,000 a day across free models).

## What it gives the paper

- Every arm on the same 48 profiles: paired comparisons (McNemar for top-1, Wilcoxon for regret).
- Harness against bare (75% against 12% in the pilot) is clear-cut at 48 profiles.
- The ablation (assistant against noq) is the weak spot: at 48 profiles a difference under about 20 points is not
  significant. Money left at the end goes to more profiles on those two arms with DeepSeek (about $0.015 per
  profile).
- Two simulators from different families answer the question of how much the simulated user's model matters.

## What is kept

Every record carries each model's whole exchange, thinking included when the provider returns it (`messages`), and
every run is copied to `results/` when it ends. The pilots' raw output is in `results/2026-11-23-pilots/`; their
thinking was not recorded and is lost.

## Commands

The profiles are `profiles/v1.jsonl` (the default); `--stratified 48` gives 8 per family x vagueness cell.

```bash
# phase 0
uv run python -m src.decision probe --first 24 -m anthropic/claude-haiku-5.5 -o runs/p0-probe.jsonl
uv run python -m src.decision converse --first 24 -m anthropic/claude-haiku-5.5 \
  -a deepseek/deepseek-v4.1-flash,bare:deepseek/deepseek-v4.1-flash -o runs/p0-replay.jsonl
uv run python -m src.decision agree results/2026-11-23-pilots/rejudged/converse-pilot.jsonl \
  results/2026-11-23-pilots/rejudged/bare-pilot.jsonl runs/p0-replay.jsonl     # the checkpoint
# phase 1 (one model at a time, the key read in between)
uv run python -m src.decision converse --stratified 48 -m anthropic/claude-haiku-5.5 -j 4 \
  -a deepseek/deepseek-v4.1-flash,noq:deepseek/deepseek-v4.1-flash,bare:deepseek/deepseek-v4.1-flash,context:deepseek/deepseek-v4.1-flash \
  -o runs/p1-deepseek.jsonl
# phase 2
uv run python -m src.decision converse --stratified 18 -m nvidia/nemotron-3-ultra-550b-a55b:free -j 2 \
  -a deepseek/deepseek-v4.1-flash,bare:deepseek/deepseek-v4.1-flash -o runs/p2-nemotron.jsonl
uv run python -m src.decision agree runs/p1-deepseek.jsonl runs/p2-nemotron.jsonl
# then
uv run python -m src.decision run --stratified 48 -o runs/p1-no-llm.jsonl
uv run python -m src.decision compare runs/p1-*.jsonl --common --baseline assistant:deepseek/deepseek-v4.1-flash --by vagueness,family
```

Phase 0's probe and replay use `--first 24`, the pilot's profiles, so they compare with Opus profile by profile. A
run cut short (the key's limit, a stop at $4.50) goes on with the same command plus `--resume`: what is done is kept,
what failed runs again. `compare` leaves out dialogues that ended in an error and keeps simulators apart.

## The evaluation as a whole

What the project's evaluation will have shown when this plan is done, and what comes after it:

1. **Done**: the protocol (hidden numeric profiles, exact oracle, simulated users at controlled vagueness, one rule
   for what counts as recommended), the deterministic baselines on 300 profiles, two simulator probes, the pilots.
2. **This plan**: phase 0 (Haiku 5.5 as the user, calibrated against Opus), phase 1 (48 stratified profiles, four LLM
   arms, DeepSeek V4.1 Flash and GPT-6 Luna), phase 2 (Nemotron 3 Ultra as a second user). Every run copied to
   `results/<date>-<name>/` and to S3.
3. **Analysis**: `compare --common --baseline assistant:<model> --by vagueness,family` for the tables and paired
   tests of the six hypotheses in `paper/main.tex`; brand shares and the plain LLM's price errors (by hand from the records for now: no command computes them); the size of the
   shown set beside every result.
4. **After**: the plain LLM's spec errors (battery, weight, screen against the datasheet); robustness of the oracle
   (normalisation, band width, epsilon); a top-k variant of the choice; a small human check that the persona texts
   carry the preferences the oracle assumes; then the paper's results section, replacing the pilot tables.
5. **Choosing Phone Finder's model** (`Phone-Finder/README.md`, Decisions): from phase 1's assistant arms, with Phone Finder's own
   benchmark as the regression check.

## Before starting

The second review's findings are fixed (`REVIEW.md`); one decision is left: phase 0's baseline (the caveat under
"Calibration against Opus").

The OpenRouter key's limit has to go up by $5 (it had $0.23 left). Then phase 0.

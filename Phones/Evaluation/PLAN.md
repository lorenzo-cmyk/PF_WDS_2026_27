# Plan to finish the evaluation within $5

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
- **Second, for robustness: `nvidia/nemotron-3-ultra-550b-a55b:free`** (another family, $0). In the free probe it was
  faithful in every interview it finished (the failures came from the free extractor, since fixed).
- **Calibration against Opus**: the 24 pilot profiles already have dialogues with Opus as the user (harness and bare,
  DeepSeek). Replaying them with Haiku shows whether the cheaper simulator changes the results.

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
| checkpoint             | adopt Haiku if top-1 per arm stays within 10 points of Opus and the chosen phone matches for 70%+ of profiles    |           |              |
| **1. Main study**      | 48 profiles (16 per family) x 4 arms (assistant, noq, bare, context) x DeepSeek, then GPT-6 Luna                 | 384       | $3.0-3.7     |
| checkpoint             | after DeepSeek, read the real spend on the key and resize Luna's run if needed                                   |           |              |
| **2. Simulator check** | 16 profiles, DeepSeek harness and bare, with Nemotron 3 Ultra (free) as the user                                 | 32        | $0.25        |
| filters, random        | the same 48 profiles                                                                                             | -         | $0           |
| **Total**              |                                                                                                                  |           | **$3.7-4.4** |

Margin $0.6-1.3, mostly for reasoning tokens. Hard stop: the key is read after every phase and the runs stop at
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
uv run python -m src.decision probe --stratified 24 -m anthropic/claude-haiku-5.5 -o runs/p0-probe.jsonl
uv run python -m src.decision converse --first 24 -m anthropic/claude-haiku-5.5 \
  -a deepseek/deepseek-v4.1-flash,bare:deepseek/deepseek-v4.1-flash -o runs/p0-replay.jsonl
# phase 1 (one model at a time, the key read in between)
uv run python -m src.decision converse --stratified 48 -m anthropic/claude-haiku-5.5 -j 4 \
  -a deepseek/deepseek-v4.1-flash,noq:deepseek/deepseek-v4.1-flash,bare:deepseek/deepseek-v4.1-flash,context:deepseek/deepseek-v4.1-flash \
  -o runs/p1-deepseek.jsonl
# phase 2
uv run python -m src.decision converse --stratified 16 -m nvidia/nemotron-3-ultra-550b-a55b:free -j 2 \
  -a deepseek/deepseek-v4.1-flash,bare:deepseek/deepseek-v4.1-flash -o runs/p2-nemotron.jsonl
# then
uv run python -m src.decision run --stratified 48 -o runs/p1-no-llm.jsonl
uv run python -m src.decision compare runs/p1-*.jsonl --common --baseline assistant:deepseek/deepseek-v4.1-flash --by vagueness,family
```

Phase 0's replay uses `--first 24`, the pilot's profiles, so it compares with the Opus dialogues profile by profile.

## Before starting

The OpenRouter key's limit has to go up by $5 (it had $0.23 left). Then phase 0.

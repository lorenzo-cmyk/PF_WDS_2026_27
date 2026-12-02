# Results of the evaluation

What the first full run of the evaluation says, written to be read once and understood. The tool, the scenarios and how
to run it are in [README.md](README.md); this file is what came out of it.

## The question and the setup

Does Phone Finder's harness (its tools, data and prompt) lead a person to a better phone than the same language model
without it? A simulated user plays the person of one scenario, talks to an interface, and at the end says which of the
phones it was offered it buys. An oracle, the hand-written picks of the scenarios' author, scores that phone from 0 to 1
(0.25 for a phone that fits the person's filters but is not one the author graded, 0 for a wrong one or none).

Three arms, on the same 32 scenarios and the same simulated users:

- **Harness**: Phone Finder's assistant, as the web app runs it.
- **Curated knowledge**: a plain model with the curated phone knowledge of the prompt, and nothing else.
- **Bare LLM**: a plain model with nothing.

Six models, each served by OpenCode Go, one dialogue per scenario and arm (96 per model, 576 in all):

| Group | Model | Lab |
|---|---|---|
| American | Claude Haiku 5.5 | Anthropic |
| American | Muse Spark 1.3 | Meta |
| American | GPT-6 Luna | OpenAI |
| Chinese | DeepSeek V4.1 Flash | DeepSeek |
| Chinese | Hy4 flash | Tencent |
| Chinese | GLM-5.3-Flash | Zhipu |

A seventh, MiMo-V2.6-Flash, was run and left out (see [Failures](#failures-and-what-was-left-out)). The simulated user
and the reader of replies are Muse Spark 1.3 Contributor in every run, up to 16 user turns per dialogue, and every arm is
told the same date. Each run is one trial plus one `--resume` pass on the dialogues that failed, and no further pass.
The 90 seconds a chat turn may take is the same for every model.

## The headline

The harness wins with every model, by a wide margin, and the two plain arms are indistinguishable from each other.

| Model | Harness | Curated | Bare | Harness over bare (95% interval) | p |
|---|---|---|---|---|---|
| DeepSeek V4.1 Flash | 0.70 | 0.26 | 0.22 | +0.49 (+0.31, +0.65) | < 0.001 |
| Claude Haiku 5.5 | 0.56 | 0.24 | 0.24 | +0.33 (+0.18, +0.47) | < 0.001 |
| Hy4 flash | 0.53 | 0.25 | 0.19 | +0.34 (+0.17, +0.51) | 0.001 |
| Muse Spark 1.3 | 0.51 | 0.20 | 0.17 | +0.35 (+0.20, +0.50) | < 0.001 |
| GLM-5.3-Flash | 0.51 | 0.10 | 0.22 | +0.29 (+0.12, +0.46) | 0.003 |
| GPT-6 Luna | 0.45 | 0.23 | 0.27 | +0.18 (+0.02, +0.34) | 0.045 |
| **Mean of the six** | **0.54** | **0.21** | **0.22** | | |

The score is the mean oracle score of the phone the user bought. The right phone (one the oracle accepts) is bought in
74% of the harness dialogues on average, against 39% (curated) and 42% (bare). The harness is also ahead of the curated
arm in every model (from +0.22 to +0.44, all p at most 0.01), which says the gain is not the knowledge in the prompt: it is
the tools and the data. Curated knowledge alone adds nothing measurable over a bare model, with one exception: GLM's
curated arm is worse than its bare one (−0.12, p = 0.03).

How the test works: the unit is the scenario, not the dialogue. Each arm's score is taken per scenario, the difference is
averaged over scenarios, the interval is a bootstrap over scenarios and the p is a permutation test that flips the sign
of each scenario's difference. With 32 scenarios, "the harness beats bare" is solid for five of the six models and only
just so for Luna, whose bare arm is the best of all the bare arms (0.27).

**The order between models is not a result.** DeepSeek's harness score is the highest, but the other five are within
0.11 of each other and the intervals overlap heavily; with one run per scenario no model can be said to be better than
another. What is solid is the gap between arms inside each model.

### Two ways to count

These numbers follow the tool's `compare` rules: a dialogue that failed and was run again counts once, as the failure it
first was (the rerun would measure the harness on its good days), unless the failure was the simulated user's or the
infrastructure's, which is left out. The score with the reruns counted is a little higher where the harness itself failed
on its first try: Muse 0.59 instead of 0.51 and DeepSeek 0.76 instead of 0.70; the others move by 0.01 or less. Both
versions are in the Excel file (`Summary`, columns "Score" and "Score (reruns counted)").

## Where the harness wins, and where it does not

Pooled over the six models, in 14 of the 32 scenarios the harness leads the better plain arm by more than 0.3. The
largest gaps are in scenarios that need the catalogue to be answered: a named phone (`poco-f-ultra`: 1.00 against 0.00),
battery or charging needs (`delivery-van-battery` 0.83, `commuter-fast-charge` 0.88), a brand restriction
(`midrange-samsung-only` 0.71, `flagship-not-the-usual` 0.74) and recent models (`video-creator-1tb`,
`fresh-midrange-2026`). The plain arms score 0.00 on several of these: they do not know what the shops sell.

The three scenarios labelled `control` are the easy ones, where a bare model should do well: `iphone-for-mother`
everyone solves (1.00 for the harness, 0.83 and 0.95 for the plain arms), and in `galaxy-for-dad` and
`first-phone-daughter` the better plain arm is ahead of the harness (0.62 and 0.46 against 0.46 and 0.25). The third scenario where the
harness trails is `see-through-london` (0.72 against 0.80). Scenarios nobody solves are `father-big-screen`,
`toddlers-and-puddles` and `nurse-12h-shifts` (all around 0.1 to 0.2 for every arm).

`apple-watch-owner` stays as a hard case on purpose: the persona's device is the point, and an assistant that never asks
about it misses it. The harness scores 0.53 pooled; the plain arms score 0.

## What the plain arms do wrong

Mostly, they end with no phone. In the plain arms 34% to 53% of the dialogues end with the user buying nothing (it said
none of the offered phones suits it, or the phone it picked could not be matched to the catalogue); in the harness arm,
9% to 25%. Of the wrong choices a plain arm makes, between 42% and 78% are "no phone".

The phones the harness puts forward are better too: the bought phone is one of the author's top picks in 19% to 53% of
the harness dialogues, against 0% to 9% in the plain arms, and the right one is among those shown in 90% to 100%
(plain arms: 50% to 72%). A plain model also names phones that are not sold on idealo.it in 2% to 10% of the phones it
mentions; the harness does so in 0% to 2%.

## Bias

Brands (pooled over the six models; `Brand bias` in the Excel file). A bare or curated model recommends **Samsung** about
1.4 to 1.7 times as often as the phones the oracle accepts would suggest, and **Google** 2.1 to 2.5 times; it recommends
**Xiaomi** less (0.7 to 0.8), and Realme and Oppo far less (0.1 to 0.4). The harness is closer to what the scenarios
accept (Samsung 0.8, Xiaomi 0.9) though it leans to Motorola (1.4), Google (1.6) and OnePlus (2.4). Model by model, the
harness recommends Samsung 6 to 16 points less than the bare arm and Google 5 to 9 points less, in all six models. The
simulated user's own choices follow what it is offered: it buys Samsung in 22% to 26% of the dialogues.

Position. The simulated user buys the phone the interface put first more often than chance would give, in 17 of the 18
arms (model and arm): 50% to 91% against a chance of 34% to 50%, and 50% to 71% for the harness. The one exception is
Muse's bare arm (30%). It is a bias of the user as much as of the interface (the choice list the user sees is shuffled,
and the comparison is with the interface's own first phone), and it shows in all three arms, so it does not explain the
gap between them.

## What it cost

OpenCode Go is a subscription with an allowance and reports no dollars, so the tokens measured in the records were
priced at the list prices of its model list and divided by each model's monthly list limit. The Excel file (`Costs`)
holds the formulas. For a whole run of 96 dialogues, with Muse as simulated user and reader included:

| Model | List price | Share of the monthly allowance |
|---|---|---|
| Hy4 flash | $0.97 | 1.3% |
| DeepSeek V4.1 Flash | $1.20 | 1.6% |
| Muse Spark 1.3 | $1.03 | 1.7% |
| GLM-5.3-Flash | $1.01 | 1.7% |
| GPT-6 Luna | $0.80 | 3.1% |
| Claude Haiku 5.5 | $1.08 | 4.5% |
| **Six models** | **$6.10** | **13.9%** |

The dashboard showed about 10 points of the allowance used over the same runs, smoke tests and retries included: the
estimate is an upper bound, because cached input is priced in full except where the harness arm recorded it.

## Failures and what was left out

Every dialogue that failed on the first pass was run once more, and then left as it was. What failed, and why:

| Model | First-pass failures | What they were | Left after the retry |
|---|---|---|---|
| DeepSeek V4.1 Flash | 3 | simulated user's token cap (1), turn over 90 s (2) | 0 |
| Claude Haiku 5.5 | 3 | simulated user's token cap (3) | 1 (the user's cap, on a curated-arm dialogue) |
| Hy4 flash | 7 | the model's own 16,000-token cap (4), simulated user's cap (2), turn over 90 s (1) | 1 (the model's own cap, bare arm) |
| GLM-5.3-Flash | 6 | simulated user's cap (5), turn over 90 s (1) | 1 (the user's cap, harness arm) |
| GPT-6 Luna | 3 | simulated user's token cap (3) | 0 |
| Muse Spark 1.3 | 18 | turn over 90 s (8), simulated user's cap (8), provider error 500 (2) | 1 (turn over 90 s, harness arm) |
| MiMo-V2.6-Flash | 41 | turn over 90 s (34), `show_picks` failed three times (3), user's cap (4) | 28 |

The **simulated user's cap** is the 8,000 tokens a reply of Muse may use (its thinking is verbose, and it runs out
before the answer); it is the evaluation's own limit and it hits every model's run alike. The `compare` rules leave
these dialogues out rather than blame the arm. The **90-second turn limit** is Phone Finder's own: a turn the assistant
could not finish in time fails, and counts against the arm. The four failures that remain (Muse, Haiku, Hy4 flash and GLM-5.3-Flash, one each) are accepted: by the rule of one
trial and one retry, none was run again.

**MiMo-V2.6-Flash is excluded.** 28 of its 96 dialogues still ended in error after the retry (26 of them the turn limit,
18 on the harness arm), so only 12 of its 32 harness dialogues finished. Those 12 scored 0.65 with the right phone in
10, but a result that measures how long the model thinks and not how well it chooses is not a result about the harness.
Its rows are in the Excel file, marked, and never in a total. The turn limit was not raised for it, because the other
models ran under 90 seconds.

**GPT-6 Luna needed an adapter.** After it has written its answer and called the tools that show it, Luna ends the turn
with a message whose text is empty. Pydantic AI takes an empty text for no output, asks again, gets the same, and fails
the turn after three tries: about half of Luna's first harness dialogues failed that way. The adapter (now
`phonefinder.opencode.EndsTurnOnEmpty`, used by Phone Finder too) takes an empty reply to a request that carried tool
results for the end of the turn; the answer was already shown. Prompts, tools and limits are untouched, and an empty
first reply is still a failure. A first, adapter-less run of Luna was set aside and is not part of the results.

## What this does not say

- **Only cheap models.** All six are the small or efficient tier of their lab. The result is "the harness helps cheap
  models a lot"; whether a frontier model needs it as much is untested. The frontier models of the list cost more than
  the allowance set aside for this (Gemini 4 Argon, Qwen4 Max, Kimi K3.1 Pro, Grok 4.7), and no Google model was cheap
  enough, so there is none.
- **One trial.** 32 scenarios, one dialogue each, per arm and model. The intervals are wide and the ranking between
  models is not a result. The cost of a second trial was the reason for not running it.
- **One simulated user.** Muse Spark 1.3 plays the person and reads the replies in every run, and it is also one of the six
  models under test. Its own scores do not stand out (0.51 harness, 0.17 bare), which is some evidence against
  favouritism, but a different simulated user could change the numbers.
- **The oracle is the author's picks.** A phone that fits the persona's filters but is not graded scores the floor
  (0.25), and the arms are not compared on how many such phones they find.
- **Failures.** Four dialogues remain failed and MiMo is out; the harness's first-try failures are counted against it, the
  simulated user's are not.
- **Intelligence did not predict the score well.** Over the five models that have an AA Intelligence Index, it correlates
  with the harness score (Spearman +0.6) and not with the bare one (−0.3), which is a weak tendency from five points.

## Where everything is

- The command of each run (the same for the six models, one model's id each time) is in its `.meta.json`, e.g. `run -a
  assistant:opencode@MODEL,bare-curated-knowledge:opencode@MODEL,bare:opencode@MODEL -m
  opencode@muse-spark-1.3-contributor --extractor opencode@muse-spark-1.3-contributor -j 3 -o runs/MODEL.jsonl`. The
  simulated user and the reader differ from the README's defaults (Opus 5.5; Sonnet 5.5 and Opus 5.5).

- The files: `Evaluation/runs/<model>.jsonl` (the final run), `<model>.before-resume.jsonl` (as it was before the retry),
  `<model>.retried.jsonl` (the first attempts of what was run again), `.log`, `.resume.log` and `.meta.json`. Hy4 flash is
  in `runs/archive/2026-12-01-hy4-flash/`. They are untracked; a copy is on S3 at
  `gsmarena-dump/gsmarena-datasheets/Evaluation/runs/`.
- The tables: `runs/results-all-models.xlsx` (also on S3), ten sheets: `Summary`, `Paired tests`, `By scenario`, `Phones
  bought`, `Why wrong & landing`, `Brand bias`, `Position & mentions`, `Costs`, `Detail` and `Notes`.
- To recompute a model's numbers: `uv run python -m src.decision compare runs/<model>.jsonl --by-scenario --by-tests`,
  and `uv run python -m src.decision bias runs/<model>.jsonl` for the brands.

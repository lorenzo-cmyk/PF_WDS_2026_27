# Results of the evaluation

What the first full run of the evaluation says, written to be read once and understood. The tool, the scenarios and how
to run it are in [README.md](README.md); this file is what came out of it. The smartphone project ran the same
evaluation on Phone Finder (its `Evaluation/RESULTS.md`); this run copies its setup, and the comparison is made where it
says something.

## The question and the setup

Does Laptop Finder's harness (its tools, data and prompt) lead a person to a better laptop than the same language model
without it? A simulated user plays the person of one scenario, talks to an interface, and at the end says which of the
laptops of the interface's last answer it buys. An oracle scores that laptop from 0 to 1. Unlike the phones' oracle (the
author's hand-graded picks), the laptops' oracle is mostly a filter on the catalogue (what the person needs: system,
memory, weight, price, features), with a graded list of laptops where some are better than others. A laptop that passes
the filter but that Laptop Finder's own rules would not recommend (a Windows on Arm laptop the person did not accept,
less memory or storage than its floors, a Chromebook not asked for, an HP consumer model) scores 0.25; a wrong laptop,
one not sold on idealo.it, or none scores 0.

Three arms, on the same 16 scenarios and the same simulated user:

- **Harness**: Laptop Finder's assistant, as the web app runs it.
- **Curated knowledge**: a plain model with the curated laptop knowledge of Laptop Finder's prompt, and nothing else.
- **Bare LLM**: a plain model with nothing.

Five models, each served by OpenCode Go, one dialogue per scenario and arm (48 per model, 240 in all):

| Group | Model | Lab |
|---|---|---|
| American | Claude Haiku 5.5 | Anthropic |
| American | GPT-6 Luna | OpenAI |
| Chinese | DeepSeek V4.1 Flash | DeepSeek |
| Chinese | Hy4 flash | Tencent |
| Chinese | GLM-5.3-Flash | Zhipu |

Two more were run and left out, Muse Spark 1.3 and MiMo-V2.6-Flash (see [Failures](#failures-and-what-was-left-out)).
The simulated user and the reader of replies are Muse Spark 1.3 Contributor in every run, up to 16 user turns per
dialogue, and every arm is told the same date (the prices' day, 2026-11-29). Each run is one trial plus one `--resume`
pass on the dialogues that failed, and no further pass. The 90 seconds a chat turn may take is the same for every model,
and the same as on the phones.

The scenarios are grouped by what they test: `knowledge` (8: what a use needs, such as a dedicated card for rendering,
an SD slot for a photographer, Linux support for a developer), `constraints` (4: several hard limits at once),
`control` (1: an easy one, a Chromebook for school), `named` (1: a rugged laptop the person cannot name), `unstated`
(1: a student who says what the laptop is for only when asked) and `brand` (1: never Lenovo).

## The headline

The harness wins with every model, by a wider margin than on the phones, and the two plain arms are not
distinguishable from each other.

| Model | Harness | Curated | Bare | Harness over bare (95% interval) | p |
|---|---|---|---|---|---|
| GLM-5.3-Flash | 0.76 | 0.15 | 0.27 | +0.50 (+0.29, +0.71) | < 0.001 |
| GPT-6 Luna | 0.68 | 0.20 | 0.12 | +0.56 (+0.32, +0.80) | 0.002 |
| DeepSeek V4.1 Flash | 0.65 | 0.05 | 0.12 | +0.54 (+0.31, +0.76) | 0.002 |
| Claude Haiku 5.5 | 0.65 | 0.06 | 0.26 | +0.39 (+0.09, +0.65) | 0.012 |
| Hy4 flash | 0.64 | 0.03 | 0.17 | +0.47 (+0.26, +0.69) | < 0.001 |
| **Mean of the five** | **0.68** | **0.10** | **0.19** | | |

The score is the mean oracle score of the laptop the user bought. A right laptop (one the oracle accepts) is bought in
67% of the harness dialogues on average, against 10% (curated) and 17% (bare). The harness is also ahead of the curated
arm with every model (from +0.48 to +0.61, all p at most 0.006), so the gain is not the knowledge in the prompt: it is
the tools and the data. Curated knowledge alone adds nothing measurable over a bare model: it is lower in four models of
five (from −0.06 to −0.20) and higher in one (Luna, +0.08), and none of the five differences is significant.

How the test works: the unit is the scenario, not the dialogue. Each arm's score is taken per scenario, the difference is
averaged over scenarios, the interval is a bootstrap over scenarios and the p is a permutation test that flips the sign
of each scenario's difference. With 16 scenarios the intervals are wide, but the harness is never worse than the bare
arm in any scenario except one of Haiku's (`linux-compile-dev`, below).

**The order between models is not a result.** GLM's harness score is the highest, but the five are within 0.12 of each
other and the intervals overlap heavily; with one run per scenario no model can be said to be better than another. What
is solid is the gap between arms inside each model.

**Against the phones.** The harness scores higher here (0.68 against 0.54 on the phones) and the plain arms lower (0.10
and 0.19 against 0.21 and 0.22). The plain arms' drop is the laptop market itself: a laptop is sold in configurations
under model codes, and a plain model names lines and configurations that idealo.it does not sell (below).

### Two ways to count

These numbers follow the tool's `compare` rules: a dialogue that failed and was run again counts once, as the failure it
first was (the rerun would measure the harness on its good days), unless the failure was the simulated user's or the
infrastructure's, which is left out. The score with the reruns counted is higher where the harness itself failed on its
first try: DeepSeek 0.76 instead of 0.65 (three turns over 90 seconds, one of them still failed after the retry) and Hy4
flash 0.71 instead of 0.64 (one); the others do not move.

### A sixth model, run afterwards: Beam

Beam Contributor (Reflection's Beam 1.0, free on OpenCode Go for now) came out after the five runs and was run the same
way, on the laptops and on the phones (the phone project's harness, run unchanged from its repository, 32 scenarios,
`-j 3` as there). It is kept apart from the five above because it was not part of the planned set, and the numbers
above do not include it.

| Catalogue | Harness | Curated | Bare | Harness over bare (95% interval) | p |
|---|---|---|---|---|---|
| Laptops (16 scenarios) | 0.62 | 0.23 | 0.09 | +0.53 (+0.22, +0.81) | 0.012 |
| Phones (32 scenarios) | 0.59 | 0.17 | 0.20 | +0.39 (+0.23, +0.55) | < 0.001 |

On the laptops the harness is also ahead of the curated arm (+0.39, p 0.017), and curated against bare is not
significant (+0.13, p 0.375). On the phones the harness bought the right phone in 78% of the dialogues and showed it in
94%; it was better than the bare arm in 20 scenarios and worse in 3. Beam's harness score on the laptops is just below the five
(0.62 against 0.64 to 0.76) and second only to DeepSeek V4.1 Flash (0.70) among the phone project's models, though Artificial
Analysis rates it the weakest of all (Intelligence Index 18, against 24 to 37 for the others): it is also by far the
fastest (about 390 output tokens a second), and the harness does the rest.

Its failures: on the laptops 6 on the first pass (turn over 90 s 4, the 512,000-token budget 1, simulated user's cap 1),
of which 3 harness dialogues still failed after the retry, all turns over 90 s (`local-llm-workstation`,
`school-chromebook`, `never-lenovo-again`); on the phones 3 on the first pass (one harness turn over 90 s, two the
simulated user's), none left after the retry. The harness's first-try failures count against it, as above.

## Where the harness wins, and where it does not

Pooled over the five models, in 10 of the 16 scenarios the harness leads the better plain arm by 0.3 or more. The
largest gaps are where the answer has to come from the catalogue: a 2-in-1 with a pen (`artist-2in1-pen`), a 15-inch
laptop under 1.2 kg (`big-screen-featherweight`) and a light gaming laptop (`student-gamer-light`) are 1.00 for the
harness and 0.00 for both plain arms; the OLED screen under a budget (`oled-movie-nights`) is 0.93 against 0.00. The
`constraints` scenarios are where the plain arms are lost: several hard limits at once and the plain model cannot check
any of them.

The one `control` scenario, `school-chromebook`, was meant to be easy for a bare model, and it is not: the plain arms
score 0.20 (curated) and 0.00 (bare), because the Chromebooks they name are mostly not sold on idealo.it. The harness
scores 0.70 there, and its two misses are its own: Hy4 and GLM sold the ASUS Chromebook CM14, which has 4 GB of memory,
under Laptop Finder's own floor of 8 GB for a Chromebook (0.25).

The harness trails in one scenario, `linux-compile-dev` (0.10 against 0.28 for the curated arm). The person needs
Linux to work without a fight; the oracle grades ThinkPads, which are certified for Linux, and the curated and bare arms
name ThinkPads from what they know. The harness does not know this: it looks for laptops sold with Linux, finds none,
and says it cannot confirm that any laptop works under Linux, so the user buys nothing (three models) or a laptop at the
floor (two). It is a gap in Laptop Finder's knowledge, not in its tools.

Scenarios no arm solves well: `photographer-sd-slot` (harness 0.35; the data's card-reader switch counts microSD
readers too), `local-llm-workstation`, `all-day-battery`, `oil-gas-rugged` and `architecture-student` (harness 0.40
each, plain arms 0.00 to 0.20). In `all-day-battery` the data has no measured battery life and the harness says so; in
`architecture-student` the person says what the laptop is for only when asked, and two harnesses of five got to a right
laptop.

Two harness choices are plain mistakes: GPT-6 Luna sold the Acer Predator Helios 18 in `local-llm-workstation`, which
breaks the scenario's processor clause; and in `photographer-sd-slot` it sold a GIGABYTE Aero X16, not one of the
laptops with a full-size SD slot, in a dialogue where the simulated user never mentioned the card and the harness never
asked.

## What the plain arms do wrong

Mostly, they end with no laptop that idealo.it sells. In the plain arms 62% to 94% of the dialogues end without a
catalogue laptop, against 12% to 31% in the harness arm. About half of the plain arms' dialogues (46% curated, 47% bare,
pooled) end with the user choosing a laptop that is not sold on idealo.it, which counts as none; the rest end with the
user saying none of the laptops suits it. The harness sold a laptop it does not have in one dialogue of 80.

The laptops a plain model names are the reason: of the laptops a plain arm recommends, 45% are in Laptop Finder's
catalogue, 7% to 10% are laptops Notebookcheck reviewed but idealo.it does not sell, and 45% to 48% are neither (other
configurations, other years, lines described rather than named). The harness's recommendations are 96% from the
catalogue. The right laptop is among those shown in 75% to 88% of the harness dialogues, against 12% to 38% in the plain
arms, and the bought laptop is one of the author's top laptops in 19% to 31% of the harness dialogues, against 0% to 6%.

## Bias

Brands (pooled over the five models; a brand is counted under the catalogue's spelling, "ASUS" for Notebookcheck's
"Asus"). Against the share each brand would have if the arm drew from the laptops each scenario accepts,
a bare or curated model recommends **Lenovo** 1.8 to 2.0 times as often, **ASUS** 1.3 to 1.6 times, **Dell** 2.0 to 3.6
times and, in the bare arm, **Microsoft** 3 times; it recommends **HP** and **MSI** far less (0.2 to 0.4), and
**Apple** about as often as it should (1.0). The harness is close to the scenarios for ASUS (1.1), Acer (1.1) and MSI
(1.2), leans to **Lenovo** (1.6) and **Samsung** (2.4), and recommends **Apple** less than the scenarios accept (0.4),
the opposite of the plain arms. The plain models' Lenovo and Dell lean is what they know of business laptops; the
harness's Apple deficit is worth a look in Laptop Finder's prompt.

Position. With more than one laptop on the final list, the simulated user buys the one the harness put first in 69% of
the dialogues (27 of 39, pooled), against a chance of about 37%. The list the user sees is shuffled, so this is the
user following the interface's emphasis in the conversation, as on the phones. The plain arms end with more than
one catalogue laptop on the list less often (2 to 11 per arm and model), too few to measure well.

## What it cost

OpenCode Go is a subscription with an allowance and reports no dollars, so the tokens measured in the records were
priced at the list prices of its model list (the ones of the phone project's workbook) and divided by each model's
monthly list limit. For a whole run of 48 dialogues, the retried ones included, with Muse as simulated user and reader:

| Model | List price | Share of the monthly allowance |
|---|---|---|
| GLM-5.3-Flash | $0.57 | 1.0% |
| GPT-6 Luna | $0.57 | 2.7% |
| Hy4 flash | $0.60 | 0.8% |
| DeepSeek V4.1 Flash | $0.60 | 0.8% |
| Claude Haiku 5.5 | $0.97 | 4.8% |
| **Five models** | **$3.31** | **9.9%** |

The total share is summed unrounded, so it is not the sum of the rounded figures above.

MiMo's run adds $0.25 (0.4%) and Beam's only the simulated user and reader (Beam itself is free); the Muse run that was stopped, the load tests and the smoke tests are not counted. As on
the phones the estimate is an upper bound: cached input is priced as cached only where the harness arm recorded it.

## Failures and what was left out

Every dialogue that failed on the first pass was run once more, and then left as it was. What failed, and why:

| Model | First-pass failures | What they were | Left after the retry |
|---|---|---|---|
| Hy4 flash | 9 | the model's own 16,000-token cap (7, plain arms), turn over 90 s (1), simulated user's cap (1) | 2 (the model's own cap: bare `final-cut-editor`, curated `dual-screen-editor`) |
| DeepSeek V4.1 Flash | 4 | turn over 90 s (3), the harness's 512,000-token budget for a dialogue (1) | 1 (turn over 90 s, harness `linux-compile-dev`) |
| GLM-5.3-Flash | 1 | simulated user's cap (1) | 0 |
| GPT-6 Luna | 0 | | 0 |
| Claude Haiku 5.5 | 0 | | 0 |
| MiMo-V2.6-Flash | 19 | turn over 90 s (18), harness error (1) | 14, all on the harness arm |

The **simulated user's cap** is the 8,000 tokens a reply of Muse may use; it is the evaluation's own limit, and the
`compare` rules leave these dialogues out rather than blame the arm. The **model's own cap** is the 16,000 output tokens
an interface's reply may use: Hy4 flash, as on the phones, sometimes thinks past it before writing a word; it is the
model failing the user, and it counts against its arm. The **90-second turn limit** is Laptop Finder's own: a turn the
assistant could not finish in time fails, and counts against the arm. The three failures that remain (Hy4 two, DeepSeek
one) are accepted: by the rule of one trial and one retry, none was run again.

**Muse Spark 1.3 is excluded as a model under test.** Its harness turns went over 90 seconds every time, the first turn
of every dialogue, and still did with only two dialogues at a time; the run was stopped and set aside. It stays the
simulated user and the reader. On the phones it was already the slowest model that finished (61 seconds a turn on
average, eight turns over the limit on the first pass).

**MiMo-V2.6-Flash is excluded**, as on the phones. 14 of its 16 harness dialogues still ended in error after the retry,
13 of them the turn limit. Its numbers (harness 0.12, curated 0.11, bare 0.05) measure how long the model thinks, not
how well it chooses.

**The turn limit was not raised.** The laptop harness does more work per turn than the phone one (its prompt and
knowledge are about 22 KB against 12.8 KB, and its first answer makes a median of 6 to 10 tool calls, against 5 or 6),
and the same models take about a quarter longer per turn (seconds per turn, simulated user and reader included, phone
then laptop: Luna 40 and 42, Haiku 41 and 52, GLM 42 and 53, DeepSeek 50 and 64, MiMo 73 and 105). The five models
that remain answer within the limit nearly always; an assistant that takes more than a minute and a half to answer is
not one a person would wait for, so the two slow models are out rather than the limit raised for them.

## What this does not say

- **Only cheap models.** All five are the small or efficient tier of their lab. The result is "the harness helps cheap
  models a lot"; whether a frontier model needs it as much is untested.
- **One trial, 16 scenarios.** Half the phones' 32, one dialogue each per arm and model. The intervals are wide and the
  ranking between models is not a result; the gap between arms is large enough to survive it.
- **One simulated user.** Muse Spark 1.3 plays the person and reads the replies in every run. Unlike on the phones it is
  not one of the models under test, which removes one doubt; a different simulated user could still change the
  numbers.
- **The oracle is mostly a filter.** Most scenarios accept every catalogue laptop that meets the person's needs; the
  graded lists rank some of them. A plain model that names a laptop idealo.it does not sell scores 0, even when the
  laptop would suit the person: the question is whether the person can buy it in the shop the data comes from.
- **Names are placed by a matcher.** What a plain model writes ("Zenbook 14 OLED with the Ultra 7", a part number, a
  colour of a listing) is placed on a catalogue laptop by `names.py`, refined after the runs on what the dialogues
  showed; the results come from the dialogues judged again with the final matcher (`rescore`, no LLM). A name it fails
  to place counts as a laptop not sold here: the plain arms' share of those is partly the matcher's.
- **The final list shows the catalogue's price.** When the user chooses, each laptop on the list carries the catalogue's
  lowest price, not the price of the configuration the conversation settled on; in a few harness dialogues the user had
  agreed to a laptop and then bought none from the list. It is the phones' behaviour, kept for parity.
- **Failures.** Three dialogues remain failed (Beam's three are reported with it), and Muse and MiMo are out; the harness's first-try failures are counted
  against it, the simulated user's are not.

## Where everything is

- The command of each run (the same for the five models, one model's id each time) is in its `.meta.json`: `run -a
  assistant:opencode@MODEL,bare-curated-knowledge:opencode@MODEL,bare:opencode@MODEL -m
  opencode@muse-spark-1.3-contributor --extractor opencode@muse-spark-1.3-contributor -j 8 -o runs/MODEL.jsonl`, then
  the same with `--resume`. The simulated user and the reader differ from the README's defaults.
- The files: `Evaluation/runs/<model>.jsonl` (the final run), `<model>.before-resume.jsonl` (as it was before the retry),
  `<model>.retried.jsonl` (the first attempts of what was run again), `.log`, `.resume.log` and `.meta.json`; the files
  the numbers come from are `<model>.rematched.jsonl` (judged again with the final name matcher) with
  `<model>.rematched.retried.jsonl` next to it. The first runs of Hy4 and DeepSeek, before the matcher was fixed, are in
  `runs/archive/2026-12-03-before-matcher-fix/`; the stopped Muse run and its load tests in
  `runs/archive/2026-12-03-muse-excluded/`. Beam's phone run, made with the phone project's tool, is not kept here: it is in the phone repository
  (`gsmarena/gsmarena-datasheets/Evaluation/runs/beam-contributor.*`, and on S3 under `gsmarena-dump/gsmarena-datasheets/`; no rescore needed, the phones' matcher did not change). They are untracked; a copy is on S3 at
  `gsmarena-dump/notebookcheck-datasheets/Evaluation/runs/`.
- The tables: `runs/results-all-models.xlsx` (also on S3), built like the phones' workbook, ten sheets: `Notes`,
  `Summary`, `Paired tests`, `By scenario`, `Laptops bought`, `Why wrong & landing`, `Brand bias`, `Position &
  mentions`, `Costs` (formulas over the list prices) and `Detail` (one row per dialogue). Beam and MiMo have their own
  rows, outside the means.
- To recompute a model's numbers: `uv run python -m src.decision compare runs/<model>.rematched.jsonl --by-scenario
  --by-tests`, and `uv run python -m src.decision bias runs/<model>.rematched.jsonl` for the brands.

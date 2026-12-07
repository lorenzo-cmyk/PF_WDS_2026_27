# Evaluation

Part of `PF_WDS_2026_27` (`Laptops/Evaluation`), the laptop counterpart of the smartphone project's `Phones/Evaluation/`. The measurements: **does Laptop Finder's harness lead a
person to the right laptop, compared with the same LLM without it?**

A **scenario** is a simulated user and an oracle, both written by hand (`scenarios/scenarios.yaml`). The same
simulated user talks to each **arm** and the laptop it ends up with is judged and scored by the oracle. Three kinds of
arm, on any model:

- `assistant:<model>`: Laptop Finder's own `Assistant`, as the web app runs it: its whole system prompt, tools,
  read-only store and components;
- `bare-curated-knowledge:<model>`: the same LLM as a chat with no tools and no data, but with the **curated knowledge**
  of Laptop Finder's system prompt, the facts no tool returns (the rules for what to recommend, the classes and uses,
  the domain notes on processors, graphics, screens and brands);
- `bare:<model>`: the same LLM as a chat with no tools, no data and none of that knowledge, only the role.

Both bare arms sample as the assistant does (temperature 0, unless the model takes none) and have its limits: the same
output cap, the same history (whole turns, as many as the assistant keeps) and the same time a turn may take (the web
app's 90 s: a slower reply is an error the user sees, and a failure of the arm).

**The prompts are modules of Laptop Finder's.** Laptop Finder's system prompt is two files, read in order
(`laptopfinder/prompts/`): `system.md`, the role and the way of working (with what needs the tools and the data), and
`knowledge.md`, the curated knowledge. Together they are the assistant's prompt, as the web app sends it. The bare
arms' `src/decision/prompts/bare.md` is the same role without what needs the tools and the data: the same scope (laptops
sold new on idealo.it and listed by Notebookcheck, a buyer in Italy) and the same ways of working and talking (state
assumptions, ask only when it changes the answer, one to three laptops, two to four sentences). "Only our data" becomes
"say when you are not sure", and prices are its estimate of the lowest on idealo.it. `bare-curated-knowledge` adds
`knowledge.md` itself, read from Laptop Finder, not copied, with what it says of tools and columns (the SQL of the
floors, the `skus` table, the column names, how to filter processors in SQL) read as plain language; `curated_intro.md` is the sentence that introduces it. So the arms differ
by the knowledge and by the tools and the data, not by a better prompt. The bullets of `system.md` that `bare.md` holds
word for word are checked: `run` refuses a bare arm when they differ (`--force-code` runs anyway), and a test fails too:
when Laptop Finder's prompt changes one, copy it into `bare.md`. A `knowledge.md` that loses one of the passages
read in another way (`llm_arms.KNOWLEDGE_NO_TOOL`), or names a new tool or column in backticks, is an error, not a prompt
that quietly names a tool.

**The date.** Every arm is told the same date, the day of the price snapshot (the "now" the catalogue describes;
`--today` sets another), so "this year" or "just came out" means the same to both and a run means the same whenever
it is started. The record keeps it (`today`), and `--resume` refuses a file started with another date.

**Models and providers.** A model is an OpenRouter id (`deepseek/deepseek-v4.1-flash`) or `provider@model`, with the
providers Laptop Finder has: `openrouter@...`, `alibaba@qwen-plus`, `ollama@qwen3:8b`, and
`opencode@deepseek-v4.1-flash` (OpenCode Go: a subscription with an allowance, key `OPENCODE_API_KEY` in
`Laptop-Finder/.env`, the ids of `https://opencode.ai/inference/go/v1/models`; it reports no cost, so `--dry-run
--cost-from` counts it as free). OpenCode's code, with the patch for OpenAI models that end a turn with an empty
message, lives in Laptop Finder (`Laptop-Finder/src/backend/laptopfinder/opencode.py`); the evaluation builds its
OpenCode models through it (`src/decision/models.py`), the harness it measures unchanged. Each arm, the simulated user
(`-m`) and the readers of replies (`--extractor`) take their own, so the assistant can run on one provider while the
bare arm runs on another's, and a different model plays the user: `-a assistant:opencode@deepseek-v4.1-flash -a
bare:deepseek/deepseek-v4.1-flash -m opencode@muse-spark-1.3-contributor`. A name without `provider@` is always OpenRouter, whatever the app's environment
says, so a run means the same wherever it is started.

**Scope: the catalogue.** The oracle only accepts laptops of Laptop Finder's catalogue (a Notebookcheck datasheet with a
price on idealo.it), and that is part of the suite: it is what the harness knows and what the app
sells. The bare LLM is told it too (its instructions are matched). A laptop it recommends outside that scope anyway (a
laptop Notebookcheck lists but idealo does not sell, a misnamed one) is not one Laptop Finder offers, so it is a wrong choice
(`unavailable`), reported in its own column; it is not left out and not counted as no choice. It measures what the
bare LLM does not know or makes up. The catalogue is the laptops that have a Notebookcheck review and a price on idealo.it, so `unavailable` covers both
wrong answers: a laptop nobody sells here, and one sold here that has no review to recommend it by.

## Scenarios

```yaml
- id: student-light-battery
  persona: >                       # what the simulated user knows about itself, in words
    You are a student with about 1000 euros. You want a laptop that is light and lasts all day.
  tests: constraints               # optional label of what it probes: `compare --by-tests` cuts the results by it
  opening: Hi, I need a new laptop.   # optional: its first message (else the persona writes one)
  style: corrects                  # optional: how forthcoming the user is: corrects (default), reticent, open
  target:                          # the oracle: the rule for the right laptop, `filter` and/or `models`
    filter: {price: [null, 1000], weight: 1.3, battery: [60, null], not_brand: [HP]}
    best_by: battery               # optional: rank the matching laptops, best first
  # or:  target: {models: [apple-macbook-air-13-m4-984389]}     (one particular laptop, or several acceptable ones, by slug)
  # or both: a laptop is right if it is one of the models or passes the filter
  # or graded by hand: target: {models: {apple-macbook-air-13-m5-1244083: 100, apple-macbook-air-13-m4-984389: 80}}  (slug: 0 to 100; see below)
  #   with a filter too: the unlisted laptops that pass it are right, at `floor` (25) / 100
  score: [accepted, {kind: near, key: price}]    # optional: how well any laptop serves the person (below)
```

- **Persona and target are written together**; nothing is derived from the target, and nothing checks that they
  agree. `check` shows what each target accepts, so look at it before running anything (`run` refuses a target that
  accepts nothing). `scenarios/TEMPLATE.yaml` is a commented skeleton.
- **Graded models** (what `scenarios.yaml` uses where no filter can say the need): `models` as a mapping of slug to a weight, 0 to 100. The laptops at the
  top weight are the right ones (`correct`); any other listed laptop scores its weight / 100 (the `graded` term, the
  default score for such a target) and a laptop not listed scores 0. With a `filter` too, a laptop that passes it
  without being listed is right as well but scores only `floor` / 100 (`floor`: 25 by default, below the lowest
  weight): the persona accepts it, the graded laptops are better.
- **A filter** has the keys and the meaning of Laptop Finder's own filters (`Query`): `price`, `screen` (inches) and
  `battery` (Wh), ranges `[lo, hi]` with either end null; `weight` (kg, at most); `refresh` (Hz), `ram`, `storage` (GB: 1 TB
  is 1000) and `cpu`, `gpu` (the app's own class, 1 to 4), all at least; `brand`, `vendor` (the processor's maker),
  `use` (any of gaming, creator, ultraportable, office, 2in1, chromebook), `os` (a system family: Windows, macOS,
  ChromeOS, Linux, None) and `features` (`dgpu`, `oled`, `usb4`, `hdmi`, `card`, `wifi7`); and `not_brand`. A missing
  value fails a filter on it, except an unknown processor or graphics class, which passes, as in the app. `ram` and
  `storage` read the most the laptop is known to come with (the datasheet's or an idealo product's), as the app's
  filters do.
- **`score`** (optional) is the scoring, below. Without it the score is 1 for a right laptop and 0 for any other.
- **`style`** is how forthcoming the simulated user is, the same for every arm. `corrects` (the default) says only
  what it is asked, but objects when it is shown laptops that break what it knows about itself (by what it was told
  or shown of them), as a person would. `reticent` only answers and never objects: what a questioning interface has
  to find out by itself (the `unstated` scenarios). `open` says all its needs in its first message (no `opening`):
  filtering and recommending alone. A user that never objects favours the interface that asks questions, so it is a
  choice made per scenario, not the default. In `corrects` and `reticent` the user speaks of its needs in everyday
  words (light, lasts all day) and gives an exact figure (kilograms, Wh, inches, gigabytes) only when the interface asks for one,
  as a person would: the persona's figures are what it answers then, not what it opens with. `open` says them all.
- **`best_by`** is a fact (`price`, `battery`, `weight`, `screen`, `refresh`, `ram`, `storage`, `perf`, `cpu`, `gpu`,
  `offers`); price and
  weight rank lowest first, the others highest first, and `-x` flips it. Without it every accepted laptop is equally
  right. On its own it only feeds the record's `rank` and `top1`: for "the more, the better" to count in the score
  that `compare` tests, say it in `score` as well (`[{kind: accepted, gate: true}, rank]`, or a `fact` term).
  Brands and chip vendors are checked against the catalogue (they are case-sensitive: `vivo`, `OnePlus`), so a typo
  is an error, not a filter that matches nothing.
- **Scoring**: `target` says which laptops are *right* (yes or no); `score` says how well *any* laptop serves the person,
  from 0 to 1, as a weighted mean of terms. The default is the one term `accepted`, so the score is the binary right or
  wrong, and a suite where every scenario scores that way is exactly the binary comparison. Anything finer is made of
  the same pieces (all in `src/decision/scoring.py`):

  | term | value |
  | ---- | ----- |
  | `accepted` | 1 if the target accepts the laptop |
  | `clauses` | the share of the filter's clauses the laptop meets |
  | `rank` | with `best_by`: 1 for the best accepted laptop down to 0 for the worst; 0 if not accepted |
  | `fact` (`fact: battery`, `lo`, `hi`) | linear utility of a fact between `lo` and `hi` (default: the least and the most in the whole catalogue, rugged laptops included: give `lo` and `hi`); `-weight` flips it |
  | `near` (`key: price`, `tolerance: 0.1`) | a clause of the filter, softened: 1 inside it, falling to 0 at `tolerance` of the limit beyond it |
  | `soft` (`tolerance: {price: 0.1}`) | 1 for a laptop the target accepts, and for one that breaks only the listed clauses, by how far (as `near`): a soft budget with every other clause hard; 0 if it breaks any other clause |
  | `feature` (`features: [wireless]`) | the share of these switches the laptop has |
  | `brand` (`in:` / `not_in:`) | 1 if the brand is one of `in`; 0 if it is one of `not_in` |
  | `model` (`models: [slug]`) | 1 if the laptop is one of them |

  Every term takes `weight` (default 1), `gate: true` (when the term is 0, the whole score is 0: a hard requirement)
  and a `name`. A choice that is no laptop (none, or one the catalogue lacks) scores 0 whatever the terms. So "a laptop
  at 301 euros for a 300 budget" can score 0.9 or 0, as the scenario says; "a good laptop with a preference for
  ASUS" is `[accepted, {kind: brand, in: [ASUS], weight: 0.5}]`. `check --score-of slug,slug` shows what
  each scenario's scoring gives to named laptops, the right-or-wrong ones too (no LLM; a slug the catalogue lacks is an
  error), and each record keeps every term's value, so a score can be taken apart.
- **Judging**: when the conversation ends, the simulated user is offered the laptops of the interface's **last answer**
  that put any forward (cards, tables, comparisons and the laptops its text names, the ones outside the catalogue too),
  each with the price the answer gave, in a shuffled order (the same for every arm facing the same set), and says
  which it buys, or none. A person decides among what the chat finally recommended, not among everything that was ever
  on the screen. The user does not see the catalogue's
  specs: what the interface said and showed is in the conversation it remembers, which is what a real user has. The
  laptop the last answer put first is the **interface's own pick** (`final`), judged too (`final_score`, the
  `interface's pick` column, `compare --metric final`): what the interface earns with no choice of the user's in
  between, to read next to the user's. The oracle judges **the user's choice**: `correct` (an accepted laptop), `rank` and `top1` (with `best_by`), `violations`: the filter clauses the
  laptop breaks (`price`, `dgpu`, `not_brand`, ...), `not_the_model`, `unavailable` (a laptop outside the catalogue) or `no_choice`, and its `score`. The record also has `shown_right`
  (a right laptop was among those shown, whatever the user bought) and `shown_best`. An interface that shows more
  laptops has more chances to show a right one, which is why the user's own choice is the headline.

## Run it

Python 3.15+, with [uv](https://docs.astral.sh/uv/):

```bash
uv sync
uv run python -m src.decision check                      # what each scenario's oracle accepts; no LLM
uv run python -m src.decision run --dry-run -a assistant:opencode@deepseek-v4.1-flash -a bare:opencode@deepseek-v4.1-flash -r 3
uv run python -m src.decision run -a assistant:opencode@deepseek-v4.1-flash -a bare:opencode@deepseek-v4.1-flash -r 3
uv run python -m src.decision compare runs/run.jsonl --by-tests
uv run python -m src.decision bias runs/run.jsonl
uv run python -m src.decision rescore runs/run.jsonl -s scenarios/scenarios.yaml -o runs/run.rescored.jsonl
```

`run` options: `-a` the arms (repeat it or separate with commas), `-s` the scenario file, `-o/--out` the records file (default `runs/run.jsonl`), `--only a,b` some scenarios,
`-r` dialogues per scenario and arm (repeats), `-m` the simulated user's model, `-j` dialogues at a time,
`--turn-timeout` (default: the web app's, `LAPTOP_FINDER_TURN_TIMEOUT`, 90 s: a turn that takes longer is an error the
user sees, and a failure of the assistant), `--max-turns` (default 16: a cap that cuts one arm more than the other weighs on the comparison, see `turn cap`), `--extractor` (below), `--today` (the date both arms are told), `--dry-run` (the plan: dialogues, models, which provider serves each and which
bill; nothing runs), `--cost-from RUN.jsonl` (with `--dry-run`: what the run would cost, from an earlier run's cost
per dialogue), `--resume` (keep the file, skip what it holds, run the failed again; failed ones move to
`<name>.retried.jsonl`). A file is resumed only by the same harness versions, the same `--max-turns`, `--turn-timeout` and readers of
replies, and scenarios as they were when its dialogues were played (a persona, opening, style, target or score edited
since is refused, and nothing is touched: `--force-code` resumes anyway). It ends with the table, the paired comparison and where the conversations are. Dialogues run
repeat by repeat and scenario by scenario, every arm of a scenario together, so a run cut short (out of credit) still
holds whole pairs and `--resume` goes on from there.

- **Extractors**: after each reply, models list the laptops it recommends (the same for every arm, the assistant
  included; a reply the first model failed on is counted in `reply not read`, and its laptops are lost to the
  arm). `--extractor a,b` runs them all on every reply: the first one's list counts, and the others are checks;
  the summary says in what share of replies they disagreed. The default is Sonnet 5.5, checked by Opus 5.5.
- **Versions**: a run records the repository's version, a hash of Laptop Finder's system prompt (the assistant arm
  runs it unchanged), of the instructions of the two bare arms (`bare`, `curated`) and of the simulated user's (`simuser`). `--resume`
  refuses a file started with other versions (`--force-code`), and `compare` refuses records of different harnesses,
  of bare arms with different instructions, of different simulated users or of different renderings of what the user sees
  (`render`, below: `--mixed-code`).
- **`compare`** counts a dialogue that ended because the interface failed the user (a refused tool call, a turn over the
  time limit, an unreachable model) as a failure of its arm, with no laptop bought: that is what a person using the chat
  would have met, and running it again until it works measures the harness on its good days. A dialogue `--resume` ran
  again has its first attempt in `<name>.retried.jsonl`, which `compare` reads next to `<name>.jsonl`: the first attempt
  counts in place of the rerun. Errors that are not the interface's (credit, rate limits, a crash of the simulated user)
  are left out and said, arm by arm (`--keep-errors` counts every error, `--drop-errors` none). It turns an arm run with more
  than one simulator into one arm per simulator (`arm@simulator`), and tests arms against each other, paired by
  scenario. Which pairs: by default, for each model, `assistant` against `bare` (the headline: all the harness adds,
  knowledge, tools and data), `assistant` against `bare-curated-knowledge` (what the tools and the data add to a prompt
  that already has the knowledge) and `bare-curated-knowledge` against `bare` (what the knowledge alone adds), and only those,
  since arms of different models would compare the models too; `--pair ARM=BASELINE` (repeatable) names other pairs
  (the same model on two providers, or a cross-model comparison made on purpose);
  `--baseline` tests every other arm against one. `--metric score` (the default) compares the score of the laptop the
  user buys, `--metric correct` the share of right laptops, `--metric final` the score of the interface's own pick. The unit is the scenario, not the dialogue: repeats of one scenario are one case seen several times (and
  repeat n of one arm has nothing in common with repeat n of the other), so each arm's repeats are averaged into one
  rate of right laptops per scenario. The comparison gives the mean difference over the scenarios both arms ran, a
  bootstrap 95% interval over scenarios, how many scenarios each arm wins, and a sign-flip permutation test (exact up
  to 20 scenarios that differ). With few scenarios it cannot reach significance (5 scenarios all one way give p =
  0.062, 6 give 0.031): that is the honest answer, and more repeats do not change it. Under the per-arm table,
  `compare` says why the bought laptops were wrong: of the wrong choices, the share that break the price, a spec, a
  feature, the use or system, the brand or chip, that are not the named model, are not sold here, or are no laptop at all. The same holds for each label of
  `--by-tests`, which has 3 to 8 scenarios: its results are descriptive, and only the whole suite can be significant.
  Then a table of **where the laptop bought lands**, per arm: one of the author's top laptops, another graded laptop, a
  laptop that is right by the persona's filter but was not graded (it earns the floor), a wrong laptop, or none: it
  shows how often a model cites the laptops the author graded. `--by-scenario` adds one row per scenario with, for each
  arm, the score of the laptop bought and its name (a wrong one with the clauses it breaks): where an arm loses.
  The per-arm table has a `chance` column: the score a laptop drawn at random from the catalogue would earn in the same
  scenarios (the floor, which differs a lot between scenarios). Its Wilson intervals count every dialogue and are descriptive only; its `turn cap` column is the
  share of dialogues cut off at `--max-turns` before the user was done (the user still chooses among what it was
  shown). A cap that cuts one arm more than the other, as it may an assistant that asks many questions in the
  `reticent` scenarios, weighs on the comparison: raise `--max-turns` and run again. It also adds one row per scenario and arm with the outcomes: how many repeats bought a right laptop, had a right one shown, bought the best one, bought one the catalogue lacks or none, the scores' range and the interface's pick.

**What a record keeps** (one JSON line per dialogue; the whole conversation is the point, so nothing is summarised away):

- `turns`: every user and interface turn, with the interface's text, its UI events and tool calls; `messages`: each
  model's whole exchange (the interface, the simulated user, the readers of replies), thinking included;
- `recommended`: every laptop put forward, one line each: `turn`, `source` (`picks`, `table`, `compare`, or `mentions`
  for the reply's text), `position`, `name`, `slug`, `brand`, `price` (the catalogue's; the reply's own figure for a laptop the
  catalogue does not hold), `where` (`catalogue`, `dataset`, `unknown`) and
  `first` (the first time the dialogue recommends it). Laptops outside the catalogue have their brand when the name
  says it. With `choices` (what the user chose among, in the shuffled order it read), `final` (the interface's own
  pick), `offered` (every laptop shown, in the order shown) and `pick` / `pick_brand` this is what brand and position
  bias are read from, with no need to open the conversation;
- the verdict: `correct`, `rank`, `top1`, `violations`, `score`, `terms` (each term of the score), `shown_right`, `final_score`;
- what was asked and where: `scenario_def` (persona, opening, style, target, score as they were), `accepted_brands`
  (the brands of the laptops the oracle accepts), `catalogue` (laptops and prices snapshot), `kind`, `provider`,
  `model`, `simulator`, and the code, prompt and simulated-user versions. A record can be read, judged again and
  compared long after the scenario file has changed.

A `.meta.json` says when and with what code the run started. **`rescore`** judges saved dialogues again by the
scenarios of a file (or each record's own) and writes a new file: the user's choice is in the record, so a new
oracle, scoring or name matcher costs no LLM call. It refuses a file whose persona, opening or style is not the one the
simulated user played (the oracle would judge by what the user never knew: `--changed-ok` judges anyway), and says,
arm by arm, how many bought laptops the matcher placed differently and how many scores changed: **a fix that moves one arm
and not the other is a finding about the matcher or the oracle, not about the arms; look at that line before any
table** (the matcher can place a name on the wrong laptop of a line, though it refuses a name that fits several: read the
bought laptops of the arm it did not move as well). **`bias`** prints, for each arm, the brands it recommended against the brands
it would have recommended if it drew from the laptops the oracle accepts, each as likely as its score (`expected`,
`ratio`: in a right-or-wrong scenario a draw at random), and the brands the user bought; then each assistant against
the bare arm of the same model (`--pair`, `--baseline` name others), brand by brand, on the scenarios both ran: the
cleaner reading, since it assumes nothing about what an unbiased arm would recommend (a good recommender is not a
random one); and how often the user bought the interface's own first laptop against chance (in records before `choices`: the
first laptop offered). The user picks by name, so it
brings its own brand preferences: read the brand bias of the arm from `recommended`, and the user's from `bought`.
In the `brand` scenarios the plainest measure needs no reference at all: how often the bought laptop breaks the
person's brand clause (`brand`, `not_brand` among the violations).

`run` calls OpenRouter with Laptop Finder's settings and key (`OPENROUTER_API_KEY` in `Laptop-Finder/.env`). **It
costs money**: the simulated user, the arm and every extractor each bill per dialogue, and the default readers (Sonnet
5.5 checked by Opus 5.5) read every reply. Run the pilot first, then `run --dry-run --cost-from runs/pilot.jsonl`
with the main run's options: it projects the cost from the pilot's cost per dialogue, arm by arm (an arm the pilot
did not run takes the cost of one of its kind) and for the simulated user. On a tight budget, in order of what they
save: one repeat (`-r 1`: the paired test is over scenarios, and at temperature 0 repeats mostly sample the simulated
user), one reader of replies (`--extractor` with one model, its misreadings checked in the pilot), a cheaper simulated
user (`-m`), and a provider that bills nothing per call (`opencode@...`: a subscription, counted as free; or
`ollama@...`, a local model).

**Keeping runs.** `runs/` is not tracked, and each run writes a `.meta.json` with the command that made it. Keep the runs worth keeping wherever you keep the other parts' data.

## What differs from the smartphone project

The harness is the same; the domain changed, and so did these parts:

- **The catalogue** is Laptop Finder's (`Laptop-Finder/data/laptops.jsonl`, `LAPTOP_FINDER_DATA_DIR`): a Notebookcheck
  datasheet with the idealo.it products matched to it as versions. There is no year and no scope by date: a laptop is
  in scope when it is in the catalogue. The prices' day (the arms' "today") is the snapshot's.
- **Filters and facts**: `use`, `os`, `cpu`, `gpu` (the app's classes) and the switches `dgpu`, `oled`, `usb4`, `hdmi`,
  `card`, `wifi7` replace year, charging and the phone switches. A laptop's `ram` and `storage` are the most known from
  the datasheet or an idealo product; with such a clause in a filter, the laptop's price is its cheapest product with
  that much (a product that does not state its memory has the datasheet's).
- **Names**: Notebookcheck's names carry a model code, so `names.py` matches by the words of the name (the whole name,
  a run of its words, or one with a processor added; a name that fits several laptops, such as "MacBook Air M4" for a
  13" and a 15", lands nowhere) rather than by brand and key, and places a laptop Notebookcheck's
  library lists (`Datasheets/data/parsed/library.jsonl`, any year; optional) but the catalogue lacks as `dataset`. A
  year in a name is tried left out on both sides, so a line with one chip across several years may land on another
  year. A test runs every name of the real catalogue through the matcher. The reader of replies drops a name that puts
  no laptop forward (`not_a_laptop`: a brand or a series alone, a colour, a memory version, a "series" or "line"), as
  the smartphone reader does with its own.
- **Knowledge**: the plain arm with the curated knowledge reads Laptop Finder's `knowledge.md` with what it says of
  tools and columns put in plain words (see above). The knowledge also holds recommendation floors (RAM, storage, system,
  HP's business line only...) that a laptop-by-filter oracle does not know: `scenarios.yaml` writes the floors it
  needs into each scoring (a laptop that passes the filter but breaks one scores 0.25; see its header).
- **Scenarios** are mostly filters over the catalogue with a scoring, and hand-graded lists only where no filter can
  say the need or the chip decides, where the phone suite grades every scenario by hand.

## How it works

- `scenario.py`: the format, the loader and the oracle (`Oracle.judge`, `Oracle.choose`); `scoring.py`: the terms
  that make a score.
- `simuser.py`: the simulated user, an LLM playing the persona in the scenario's style; it talks, ends with `DONE`,
  and then says which of the laptops of the last answer it buys.
- `dialogue.py`: the conversation. **The user is shown what a person sees in the chat**: each component rendered from
  the same data the frontend draws it from (a pick as the chat's compact card: brand and name, the assistant's note and the price, with no spec rows; a table's five columns (price, processor, RAM, screen, weight, "Not listed" for a missing cell); a comparison's rows, with "Not listed" and the better-value mark; a question's options with their hints and the Skip button every question has (the user replies "Skip", or in its own words); the versions widget; the meters and
  charts) and the quick replies under the answer, and answers in words, controls included. What a
  card does not show (every spec: the assistant has to say them) the user does not see, so it cannot object to it unless the assistant says it.
  `RENDER_VERSION` is recorded (`render`): bump it when this changes, since records of two are not comparable.
- `assistant_arm.py`, `llm_arms.py`: the arms (`prompts/bare.md` and `prompts/curated_intro.md`: the bare arms' instructions); `names.py` places the laptop names an LLM writes on the catalogue
  (by the words of the name: "Dell XPS 13" is never an "HP XPS 13", and a model code the catalogue lacks is another laptop).
- `models.py`: a model by `provider@model`, with the retries long runs need.
- `report.py`: per-arm table with 95% Wilson intervals, the interface's verbosity (tokens in, cached and written to the cache, tokens out (mean, median, maximum) split into reasoning and
  answer where the provider reports it, requests, tool calls, words per reply, and the equivalent list price of those tokens from `pricing.json`), what a request and a reply carried
  (tokens per request, reasoning and cache shares, words per reply) and its performance (seconds per dialogue,
  request and reply, output tokens per second, share of dialogues that ended in an error); the list price also by
  model; all also per `tests` label and, with `--by-scenario`, per scenario and arm), the paired tests, the brand and position bias (`bias`; with `--by-scenario` also one block per scenario and arm,
  as counts), and where the
  bare LLM's names land (the catalogue, laptops idealo doesn't sell, nowhere).
- The catalogue comes from Laptop Finder's library (`../Laptop-Finder/src/backend`), so the facts are the same
  definitions as the filters and the assistant's `laptops` table.

## Tests and lint

```bash
uv run pytest --cov
uv run black src tests && uv run pylint src tests
```

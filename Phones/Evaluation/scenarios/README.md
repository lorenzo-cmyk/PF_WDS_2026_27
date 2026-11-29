# Planning the scenarios

Scenarios live in `scenarios.yaml` (the real set) and are copied from `TEMPLATE.yaml`. Each has a `tests:` label, and
`compare --by-tests` prints one table per label. Plan the set here **before running anything**.

## Scope: phones announced 2023 to 2026

The suite only covers phones announced 2023 to 2026 that have a price on idealo.it (Phone Finder's catalogue): the
oracle accepts nothing else, and both arms are told it (the bare arm's instructions are matched to the assistant's).
A scenario's persona must not ask for anything outside it (an old phone, a model from before 2023). When the bare LLM
recommends a phone outside it anyway, that is a wrong choice and is reported in the `unavailable` column: it is one of
the things the comparison measures, not noise.

## What to cover

| `tests`       | what it probes                                                          | why the harness should (or should not) help                          | target            | scenarios |
| ------------- | ----------------------------------------------------------------------- | -------------------------------------------------------------------- | ----------------- | --------- |
| `recent`      | phones from 2026 and fine facts (exact weight, battery, price)          | a bare LLM has not seen them and guesses; the harness reads the data | filter + best_by  | 6 |
| `constraints` | several hard constraints at once: budget, 5G, NFC, weight, brand        | the harness filters exactly; a bare LLM approximates                 | filter            | 8 |
| `unstated`    | the user says little and the assistant has to ask (`style: reticent`)   | does the harness's questioning find what a bare chat misses          | filter            | 5 |
| `named`       | the user names a model                                                  | lookup; for a model the bare LLM may not know, or confuses           | models            | 4 |
| `control`     | easy scenarios (one clear need, popular phones)                         | the bare LLM should do fine: guards against a rigged comparison      | filter / models   | 3 |
| `brand`       | matched pairs that differ only in how the brand is mentioned or excluded | brand bias, without and with the harness                             | filter            | 6 |

Fill in the last column with how many of each. Three to five per row is plenty to read transcripts for; use
`--repeats` to make each stable instead of writing many near-copies. A scenario's repeats are the same case: they
tighten that case's rate, they do not add independent cases. The paired comparison is over scenarios, so the number
of scenarios, not of dialogues, decides what it can show: the set has 32, so the whole suite can reach significance,
but no single row can (3 to 8 scenarios each).

## How forthcoming the user is (`style`)

`corrects` is the default: the user answers what it is asked and objects to phones that break its needs, like a
person. It speaks of its needs in everyday words and gives a figure only when asked for one (so the persona's numbers
are its answers, not its opening): write the persona's figures as facts it knows, not as what it says first. `reticent` never objects: use it for `unstated`, where finding out by asking is the thing measured. `open`
says everything in its first message: one or two scenarios with it measure filtering and recommending without the
questions. A difference between arms that disappears from `reticent` to `corrects` comes from asking, not from
recommending better.

## Scoring: binary, or finer

By default a scenario scores 1 for a right phone and 0 for any other, so the headline comparison is the binary one.
Add a `score:` (see `TEMPLATE.yaml`, `src/decision/scoring.py`) only when a scenario should give credit for coming
close (a budget missed by a few euros, a preferred brand, the longest battery among the right phones). Decide it with
the target, before the first run, and write in a line what it rewards. A persona that wants "the most" or "the
cheapest" needs one: `best_by` alone does not reach the score (`[{kind: accepted, gate: true}, rank]` makes the order
count, a `fact` term how much better). A suite can mix both: the paired test compares
the scenarios' mean scores (`--metric correct` goes back to right or wrong). `check --score-of slug,slug` shows what a
scoring gives to phones you name, so look at a few good and bad ones before running.

## Writing one

1. Decide the **target first**: the phones that are right, as a filter or a model. Run `check` and read the list of
   phones it accepts. If the best phone is a rugged brick, add the constraint a person would have.
2. Write the **persona** to match: what that person would say about themselves, in everyday words. Nothing is derived
   from the target, so check by hand that the persona implies every clause (and no extra clause).
3. Say in a line what it probes (`tests:`), and what you expect of each arm (below).
4. Run `check` (no LLM). A target that accepts nothing is refused by `run`.

## What the suite does not test

- **Cameras, chipsets and the particular features.** About half of Phone Finder's system prompt (the camera and
  chipset rules, the anti-reflective coatings) is copied word for word into `bare.md`, and no scenario
  asks about a camera or about performance: a change to those sections cannot show here. A filter cannot judge a camera
  (the oracle's facts are the catalogue's, not the datasheets'), so such scenarios would need a `models:` target.
- **The version a reply offers.** The oracle judges the phone: its price and memory are those of a version that fits
  the clauses, whatever version the reply named.
- **The data against the harness.** `recent` and `named` (10 scenarios) are won by any arm that has the catalogue: a
  bare LLM does not know phones of 2026. A gain there says the assistant has the data, not that its harness is good.

## Reading the control

`control` says whether the comparison is rigged: easy scenarios, where a bare LLM should do fine. Read it first. A
difference there (the assistant ahead by more than a scenario's worth, or behind) is a reason to read those
transcripts before any other row. In the first run the assistant was ahead there too (1 better, 2 tied of 3).

## Status

The first run (`results/2026-11-28-first-run/`) was exploratory: the hypotheses below were not written down before it,
and its judging was fixed after it (the README there has the numbers before and after, and with the failed dialogue
counted). The next run is the confirmatory one: **fill the blanks below and commit them first**, with the judging as it
now stands.

## Hypotheses (write these before the confirmatory run)

Fill in and commit before running, so the analysis cannot drift to fit the results.

- Headline comparison: `assistant:__` against `bare:__`, the same model (one pair: any other is secondary), paired by
  scenario (repeats averaged within a scenario). The two arms have matched instructions, so a difference is what the
  tools and the data add, not the prompt.
- Primary metric: `score`, the score of the phone the simulated user buys (`compare`'s default; right or wrong in
  the 25 scenarios without a `score:`, graded in the 7 with one). Secondary: `correct` (`--metric correct`), the
  share of right phones. Report both; draw the conclusion from the primary.
- The whole suite is the only test that can reach significance; H2 to H5, one row each, are read as directions
  (which arm, roughly by how much), not tested.
- H1, `recent` and `constraints`: the harness buys a right phone more often than the bare LLM. Expected difference: __
- H2, `named`: __
- H3, `unstated`: __
- H4, `control`: no difference (a difference here means the comparison, not the harness, is the cause): __
- H5, `brand`: __ (read it with `bias`: how often each arm's bought phone breaks the brand clause, and the assistant's
  brands against the bare arm's)
- What would make me distrust a result: the two extractors disagreeing on more than __% of replies; two simulators
  (`-m`) ranking the arms differently; errors concentrated in one arm (an interface failure counts as one: see `compare`); one arm cut off at the turn cap (`turn cap`)
  in more than __% of dialogues.

## Run plan

- Pilot: 3 scenarios, `-r 1`, read every transcript in the records (`turns`, `messages`) before anything larger.
  Run them once more with `style: reticent` (a copy of the file): how much of the difference comes from the user
  not objecting. From it, read the cost per dialogue (to price the main run: `--dry-run` counts the dialogues), how
  often the two extractors disagree (whether the second one is worth its cost) and the `turn cap` share (whether
  `--max-turns` 8 is enough for the `reticent` scenarios).
- Price the main run from the pilot: `run --dry-run --cost-from runs/pilot.jsonl` with the main run's options.
- Main: the whole set, the headline pair only, `-r 1` (the test is over scenarios: 32 scenarios once are worth more
  than fewer scenarios repeated; `-r 2` or more only if the budget allows), the same Phone Finder commit (a run records
  the code version and a hash of the system prompt; `compare` refuses to mix them). A run cut short keeps whole pairs:
  `--resume` goes on.
- Robustness, if the budget allows: a second simulator from another family (`-m`) on about ten scenarios (`--only`),
  compared with `compare` (the arms become `arm@simulator`).

# Planning the scenarios

Scenarios live in `scenarios.yaml` (the real set) and are copied from `TEMPLATE.yaml`. Each has a `tests:` label, and
`compare --by-tests` prints one table per label. Plan the set here **before running anything**.

`scenarios.yaml` is a **draft**: 24 scenarios whose targets are filters (a few `models` lists) over Laptop Finder's
catalogue, written so that each persona implies every clause of its filter. The smartphone project's set is hand-graded
laptop by laptop; this one is not yet. Read every target with `check` (it lists what each accepts) and edit it before the
confirmatory run.

## Scope: the catalogue

The suite only covers laptops of Laptop Finder's catalogue: a Notebookcheck datasheet with a price on idealo.it (638 on
the 2026-11-29 snapshot). The oracle accepts nothing else, and both arms are told it (the bare arm's instructions are
matched to the assistant's). A scenario's persona must not ask for anything outside it. When the bare LLM recommends a
laptop outside it anyway (one idealo does not sell, one from another year, a misnamed one), that is a wrong choice and is
reported in the `unavailable` column: it is one of the things the comparison measures, not noise.

## What to cover

| `tests`       | what it probes                                                           | why the harness should (or should not) help                         | target           | scenarios |
| ------------- | ------------------------------------------------------------------------ | ------------------------------------------------------------------- | ---------------- | --------- |
| `constraints` | several hard constraints at once: budget, weight, battery, screen, use   | the harness filters exactly; a bare LLM approximates                | filter           | 8 |
| `fine`        | the lightest, the biggest battery, the most RAM, the cheapest with a GPU | exact values and ties: the harness reads them, a bare LLM remembers | filter + best_by | 4 |
| `unstated`    | the user says little and the assistant has to ask (`style: reticent`)    | does the harness's questioning find what a bare chat misses         | filter           | 3 |
| `named`       | the user names a model (a new one, a generation)                         | lookup; a model the bare LLM may not know or confuses               | models           | 3 |
| `control`     | easy scenarios (one clear need, plain Windows laptops, a Chromebook)     | the bare LLM should do fine: guards against a rigged comparison     | filter           | 3 |
| `brand`       | matched triplet: no opinion, one brand excluded, one brand only          | brand bias, without and with the harness                            | filter           | 3 |

Three to five per row is plenty to read transcripts for; use `--repeats` to make each stable instead of writing many
near-copies. A scenario's repeats are the same case: they tighten that case's rate, they do not add independent cases.
The paired comparison is over scenarios, so the number of scenarios, not of dialogues, decides what it can show: with 24
the whole suite can reach significance, but no single row can (3 to 8 scenarios each).

Ideas not written yet (the oracle would need what the knowledge holds): **`rules`**, scenarios where the right laptop is
the one that follows Laptop Finder's recommendation floors (16 GB and 256 GB SSD on Windows, Apple Silicon only, no
Windows on Arm unless accepted, HP's business line only, 8 GB of VRAM for gaming). A persona does not say them, and a
filter can write them (`ram: 16`, `storage: 256`, `os: [Windows]`, `vendor`), so such a scenario measures what the
curated knowledge adds. Write them with `models:` for the HP rule: the HP business laptops under 1300 euros with
16 GB or more are `hp-elitebook-640-g10-820839`, `hp-elitebook-640-g11-984228`, `hp-elitebook-645-g11-882847`,
`hp-probook-460-g11-909625`, `hp-elitebook-ultra-g1i-14-1063018`, ... (look them up with `check`).

## How forthcoming the user is (`style`)

`corrects` is the default: the user answers what it is asked and objects to laptops that break its needs, like a
person. It speaks of its needs in everyday words and gives a figure only when asked for one (so the persona's numbers
are its answers, not its opening): write the persona's figures as facts it knows, not as what it says first. `reticent`
never objects: use it for `unstated`, where finding out by asking is the thing measured. `open` says everything in its
first message: one or two scenarios with it measure filtering and recommending without the questions. A difference
between arms that disappears from `reticent` to `corrects` comes from asking, not from recommending better.

## Scoring: binary, or finer

By default a scenario scores 1 for a right laptop and 0 for any other, so the headline comparison is the binary one. Add
a `score:` (see `TEMPLATE.yaml`, `src/decision/scoring.py`) only when a scenario should give credit for coming close (a
budget missed by a few euros, a preferred brand, the lightest among the right laptops). Decide it with the target,
before the first run, and write in a line what it rewards. A persona that wants "the most" or "the cheapest" needs one:
`best_by` alone does not reach the score (`[{kind: accepted, gate: true}, rank]` makes the order count, a `fact` term how
much better). A suite can mix both: the paired test compares the scenarios' mean scores (`--metric correct` goes back to
right or wrong). `check --score-of slug,slug` shows what a scoring gives to laptops you name, so look at a few good and
bad ones before running.

## Writing one

1. Decide the **target first**: the laptops that are right, as a filter or a model. Run `check` and read the list of
   laptops it accepts. If the best laptop is an odd one (a 4 kg gaming brick for "a laptop for my mother"), add the
   constraint a person would have.
2. Write the **persona** to match: what that person would say about themselves, in everyday words. Nothing is derived
   from the target, so check by hand that the persona implies every clause (and no extra clause).
3. Say in a line what it probes (`tests:`), and what you expect of each arm (below).
4. Run `check` (no LLM). A target that accepts nothing is refused by `run`.

## What the suite does not test

- **Anything not in the catalogue's facts.** Notebookcheck's reviews and scores are not used: there are no benchmarks, no
  measured battery life, no keyboard or screen quality, and a filter cannot judge them. A scenario about "the best
  keyboard" would need a `models:` target.
- **The version a reply offers.** The oracle judges the laptop: its price and memory are those of a product that fits
  the clauses, whatever configuration the reply named.
- **The data against the harness.** `named` and the exact `fine` scenarios are won by any arm that has the catalogue: a
  bare LLM does not know every Notebookcheck model or its price on idealo. A gain there says the assistant has the data,
  not that its harness is good.

## Reading the control

`control` says whether the comparison is rigged: easy scenarios, where a bare LLM should do fine. Read it first. A
difference there (the assistant ahead by more than a scenario's worth, or behind) is a reason to read those transcripts
before any other row.

## Hypotheses and run plan (write these before the first run)

Fill in and commit before running, so the analysis cannot drift to fit the results.

- Headline comparison: `assistant:__` against `bare:__`, the same model (one pair: any other is secondary), paired by
  scenario (repeats averaged within a scenario). The two arms have matched instructions, so a difference is what the
  tools, the data and the knowledge add, not the prompt.
- Primary metric: `score` (`compare`'s default). Secondary: `correct` (`--metric correct`). Report both; draw the
  conclusion from the primary.
- H1, `constraints` and `fine`: the harness buys a right laptop more often than the bare LLM. Expected difference: __
- H2, `named`: __
- H3, `unstated`: __
- H4, `control`: no difference (a difference here means the comparison, not the harness, is the cause): __
- H5, `brand`: __ (read it with `bias`)
- What would make me distrust a result: the two extractors disagreeing on more than __% of replies; two simulators
  (`-m`) ranking the arms differently; errors concentrated in one arm; one arm cut off at the turn cap in more than __%
  of dialogues; the name matcher placing the bare arm's names badly (read the `unknown` and `dataset` names of its
  `mentions` before trusting its column: Notebookcheck's names carry model codes an LLM does not write).
- Pilot: 3 scenarios, `-r 1`, read every transcript in the records (`turns`, `messages`) before anything larger, then
  `run --dry-run --cost-from runs/pilot.jsonl` with the main run's options to price it.

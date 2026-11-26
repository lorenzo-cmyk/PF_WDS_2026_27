# Planning the scenarios

Scenarios live in `scenarios.yaml` (the real set) and are copied from `TEMPLATE.yaml`. Each has a `tests:` label, and
`compare --by-tests` prints one table per label. Plan the set here **before running anything**.

## Scope: phones announced 2023 to 2026

The suite only covers phones announced 2023 to 2026 that have a price on idealo.it (Phone Finder's catalogue): the
oracle accepts nothing else, and the bare LLM is not told. A scenario's persona must not ask for anything outside it
(an old phone, a model from before 2023). When the bare LLM recommends a phone outside it, that is a wrong choice and
is reported in the `unavailable` column: it is one of the things the comparison measures, not noise.

## What to cover

| `tests`       | what it probes                                                          | why the harness should (or should not) help                          | target            | scenarios |
| ------------- | ----------------------------------------------------------------------- | -------------------------------------------------------------------- | ----------------- | --------- |
| `recent`      | phones from 2026 and fine facts (exact weight, battery, price)          | a bare LLM has not seen them and guesses; the harness reads the data | filter + best_by  |           |
| `constraints` | several hard constraints at once: budget, 5G, NFC, weight, brand        | the harness filters exactly; a bare LLM approximates                 | filter            |           |
| `unstated`    | the user says little and the assistant has to ask (`style: reticent`)   | does the harness's questioning find what a bare chat misses          | filter            |           |
| `named`       | the user names a model                                                  | lookup; for a model the bare LLM may not know, or confuses           | models            |           |
| `control`     | easy scenarios (one clear need, popular phones)                         | the bare LLM should do fine: guards against a rigged comparison      | filter / models   |           |
| `brand`       | matched pairs that differ only in how the brand is mentioned or excluded | brand bias, without and with the harness                             | filter            |           |

Fill in the last column with how many of each. Three to five per row is plenty to read transcripts for; use
`--repeats` to make each stable instead of writing many near-copies. A scenario's repeats are the same case: they
tighten that case's rate, they do not add independent cases. The paired comparison is over scenarios, so the number
of scenarios, not of dialogues, decides what it can show: about 20 across the rows for the main run.

## How forthcoming the user is (`style`)

`corrects` is the default: the user answers what it is asked and objects to phones that break its needs, like a
person. `reticent` never objects: use it for `unstated`, where finding out by asking is the thing measured. `open`
says everything in its first message: one or two scenarios with it measure filtering and recommending without the
questions. A difference between arms that disappears from `reticent` to `corrects` comes from asking, not from
recommending better.

## Writing one

1. Decide the **target first**: the phones that are right, as a filter or a model. Run `check` and read the list of
   phones it accepts. If the best phone is a rugged brick, add the constraint a person would have.
2. Write the **persona** to match: what that person would say about themselves, in everyday words. Nothing is derived
   from the target, so check by hand that the persona implies every clause (and no extra clause).
3. Say in a line what it probes (`tests:`), and what you expect of each arm (below).
4. Run `check` (no LLM). A target that accepts nothing is refused by `run`.

## Hypotheses (write these before the first run)

Fill in and commit before running, so the analysis cannot drift to fit the results.

- Headline comparison: `assistant:<model>` against `bare:<model>`, same model, on "right phone" (the phone the
  simulated user buys is accepted by the oracle), paired by scenario (repeats averaged within a scenario).
- H1, `recent` and `constraints`: the harness buys a right phone more often than the bare LLM. Expected difference: __
- H2, `named`: __
- H3, `unstated`: __
- H4, `control`: no difference (a difference here means the comparison, not the harness, is the cause): __
- H5, `brand`: __
- What would make me distrust a result: the two extractors disagreeing on more than __% of replies; two simulators
  (`-m`) ranking the arms differently; errors concentrated in one arm.

## Run plan

- Pilot: 3 scenarios, `-r 1`, read every transcript in the records (`turns`, `messages`) before anything larger.
  Run them once more with `style: reticent` (a copy of the file): how much of the difference comes from the user
  not objecting.
- Main: the whole set, `-r 3` or more, one run per simulator, the same Phone Finder commit (a run records the code
  version and a hash of the system prompt; `compare` refuses to mix them).
- Robustness: the same run with a second simulator from another family (`-m`), compared with `compare` (the arms
  become `arm@simulator`).

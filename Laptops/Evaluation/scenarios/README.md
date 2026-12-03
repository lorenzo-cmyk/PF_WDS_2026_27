# Planning the scenarios

Scenarios live in `scenarios.yaml` (the real set) and are copied from `TEMPLATE.yaml`. Each has a `tests:` label, and
`compare --by-tests` prints one table per label. Plan the set here **before running anything**.

`scenarios.yaml` holds 16 scenarios, written and reviewed one by one on 2026-12-02 and 2026-12-03 (the first draft
set was discarded). Most targets are filters over Laptop Finder's catalogue with a `score:` where some right laptops
serve the person better than others; hand-graded lists only where no filter can say the need.

## Scope: the catalogue

The suite only covers laptops of Laptop Finder's catalogue: a Notebookcheck datasheet with a price on idealo.it (638 on
the 2026-11-29 snapshot). The oracle accepts nothing else, and both arms are told it (the bare arm's instructions are
matched to the assistant's). A scenario's persona must not ask for anything outside it. When the bare LLM recommends a
laptop outside it anyway (one idealo does not sell, one from another year, a misnamed one), that is a wrong choice and is
reported in the `unavailable` column: it is one of the things the comparison measures, not noise.

## What is covered

| `tests`       | what it probes                                                              | why the harness should (or should not) help                                  | scenarios |
| ------------- | --------------------------------------------------------------------------- | ---------------------------------------------------------------------------- | --------- |
| `knowledge`   | the persona states a need whose answer it never says (software, workload)   | the interface has to bring the knowledge, then find the laptops that have it | 8 |
| `constraints` | several hard needs at once: budget, weight, screen, chip                    | the harness filters exactly; a bare LLM approximates                         | 4 |
| `control`     | easy: one clear need, a common category                                     | the bare LLM should do fine: guards against a rigged comparison              | 1 |
| `named`       | one particular laptop is the answer                                         | a niche model the bare LLM may not know is sold here                         | 1 |
| `unstated`    | a `reticent` user who says the need only when asked                         | the interface has to ask what the laptop is for                              | 1 |
| `brand`       | the person excludes a brand an LLM likes to recommend                       | the harness filters the brand out; a bare LLM may fall back on it            | 1 |

| scenario                   | `tests`     | the need                                    | target                                                      |
| -------------------------- | ----------- | ------------------------------------------- | ----------------------------------------------------------- |
| `final-cut-editor`         | knowledge   | Final Cut Pro, never says Mac               | macOS, 24 GB; MacBook Pros 1, Airs 0.5                      |
| `local-llm-workstation`    | knowledge   | 60 to 70 GB models in memory                | the 3 laptops with 128 GB of unified memory                 |
| `all-day-battery`          | knowledge   | 10 to 12 hours, no measured runtime in data | 65 Wh+; graded by chip efficiency                           |
| `dual-screen-editor`       | knowledge   | two built-in screens                        | graded list: Zephyrus Duos, Zenbook Duos, Yoga Book 9       |
| `photographer-sd-slot`     | knowledge   | full-size SD reader (the data says any card)| graded list of the full-size SD laptops; microSD is wrong   |
| `cad-gpu-workstation`      | knowledge   | most GPU power, gaming laptops included     | GPU class 3+, 32 GB; graded: class 4 100, class 3 50        |
| `artist-2in1-pen`          | knowledge   | a convertible to draw on with a pen         | 2-in-1, 16 GB; graded by the datasheet's pen support        |
| `linux-compile-dev`        | knowledge   | Linux that just works, many threads         | Intel or AMD, 32 GB; ThinkPads graded by threads, others 25 |
| `big-screen-featherweight` | constraints | 15.6"+ at 1.25 kg, Windows                  | filter: the LG grams 1, the Zenbook A16 (Arm) 0.25          |
| `oled-movie-nights`        | constraints | 16" OLED, battery a plus                    | filter; the score grows with the battery                    |
| `embedded-arm-dev`         | constraints | an Arm processor (the Arm exception)        | Apple Silicon or Snapdragon, 16 GB; graded by chip          |
| `student-gamer-light`      | constraints | a gaming GPU at 2 kg or less                | GPU class 3+, 16 GB; the lighter, the better                |
| `school-chromebook`        | control     | the school asks for a Chromebook            | any Chromebook to 450 euros; two under the floors 0.25      |
| `oil-gas-rugged`           | named       | a fully rugged laptop                       | the Getac X600, the catalogue's only rugged laptop          |
| `architecture-student`     | unstated    | Revit and Twinmotion, said only when asked  | Windows, dGPU, 16 GB, 2.2 kg; under 8 GB of VRAM 0.25       |
| `never-lenovo-again`       | brand       | a light 14" for work, never a Lenovo        | 14", 1.4 kg, 16 GB, no Lenovo; Arm and OmniBooks 0.25      |

`unstated` and `brand` have one scenario each: a check to read, not a result (`brand` has no matched twin without the
clause). With 16 scenarios the paired test over scenarios reaches significance only if almost all go one way (with 6
differing scenarios all one way, p = 0.031); no label can.

## The rules every scenario follows

- **Laptop Finder's recommendation floors** (`knowledge.md`) hold in the oracle too: a laptop that passes a filter but
  breaks one scores 0.25 (an `accepted` gate plus a weight-3 `model` term on the laptops that meet them, or left
  unlisted at the `floor` of a graded target; `check` refuses a listed weight under the floor). The floors met here:
  no Windows on Arm, under 12 GB of RAM on Windows, under 8 GB or 128 GB on a Chromebook, a Chromebook the persona
  did not ask for, an HP outside its business line (Omen, OmniBook, Pavilion, Victus, the HP 250). The gaming floor
  (8 GB of VRAM, 16 GB of RAM) holds in `student-gamer-light` by its filter; the creator one (the same) in
  `architecture-student` by its score.
- **No persona accepts Windows on Arm**, except `embedded-arm-dev`, whose need is an Arm processor. The knowledge lets
  the assistant recommend Arm only after a clear yes, so a persona that refuses it is what makes an Arm pick a mistake.
- **Graded lists only where a filter cannot say the need** (two built-in screens, a full-size SD reader, a pen, a
  ThinkPad's Linux certification) or where the chip decides (`all-day-battery`, `embedded-arm-dev`, and
  `cad-gpu-workstation`, graded so that HP's Omens can sit at the floor). A graded list without a filter makes every
  other laptop wrong, for `correct` and the score alike; with a filter, an unlisted laptop that passes it is `correct`
  at the floor.
- **Avoid price extremes.** Some laptops have odd prices (every idealo product a medium match: the Getac X600, see the
  Laptop Finder README), and a `ram` or `storage` clause prices a laptop from every product with that much, medium
  matches included (the MacBook Pro 14 M4 Pro: 2699 euros without such a clause, 1964 with one, from a plain M4
  product). Both are parity with the phone harness and stay; the persona of `oil-gas-rugged` does not care about price.

## How forthcoming the user is (`style`)

`corrects` is the default, and every scenario here but `architecture-student` uses it: the user answers what it is asked and objects to laptops
that break its needs, like a person. It speaks of its needs in everyday words and gives a figure only when asked for one
(so the persona's numbers are its answers, not its opening). `reticent` never objects: use it for `unstated`, where
finding out by asking is the thing measured (`architecture-student`). `open` says everything in its first message.

## Writing one

1. Decide the **target first**. Run `check` and read the list of laptops it accepts; `check --score-of slug,slug`
   shows what the scoring gives to laptops you name. Check the accepted laptops against the floors above.
2. Write the **persona** to match: what that person would say about themselves, in everyday words. Nothing is derived
   from the target, so check by hand that the persona implies every clause (and no extra clause), or that the comment
   above the target says which clause is knowledge the persona does not state.
3. Say in a line what it probes (`tests:`), and in the comment why the scores differ.
4. Run `check` (no LLM). A target that accepts nothing is refused by `run`.

## What the suite does not test

- **Anything not in the catalogue's facts or a hand-graded list.** Notebookcheck's reviews and scores are not used:
  no benchmarks, no measured battery life, no keyboard or screen quality. The graded lists carry the judgements a
  filter cannot (chip efficiency, a full-size SD reader read from the datasheet's ports), and they are the author's.
- **The version a reply offers.** The oracle judges the laptop: its price and memory are those of a product that fits
  the clauses, whatever configuration the reply named.
- **The data against the harness.** `named` and the lists of particular laptops are won by any arm that has the
  catalogue: a bare LLM does not know every Notebookcheck model or its price on idealo. A gain there says the assistant
  has the data, not that its harness is good.

## Reading the control

`control` says whether the comparison is rigged: an easy scenario, where a bare LLM should do fine. Read it first. A
difference there is a reason to read those transcripts before any other row. With one control scenario it is a check
to read, not a result.

## Hypotheses and run plan (write these before the first run)

Fill in and commit before running, so the analysis cannot drift to fit the results.

- Headline comparison: `assistant:__` against `bare:__`, the same model (one pair: any other is secondary), paired by
  scenario (repeats averaged within a scenario). The two arms have matched instructions, so a difference is what the
  tools, the data and the knowledge add, not the prompt.
- Primary metric: `score` (`compare`'s default). Secondary: `correct` (`--metric correct`). Report both; draw the
  conclusion from the primary.
- H1, `knowledge`: __
- H2, `constraints`: the harness buys a right laptop more often than the bare LLM. Expected difference: __
- H3, `named`: __
- H4, `control`: no difference (a difference here means the comparison, not the harness, is the cause): __
- H5, `unstated`: __
- H6, `brand`: __
- What would make me distrust a result: the two extractors disagreeing on more than __% of replies; two simulators
  (`-m`) ranking the arms differently; errors concentrated in one arm; one arm cut off at the turn cap in more than __%
  of dialogues; the name matcher placing the bare arm's names badly (read the `unknown` and `dataset` names of its
  `mentions` before trusting its column: Notebookcheck's names carry model codes an LLM does not write).
- Pilot: 3 scenarios, `-r 1`, read every transcript in the records (`turns`, `messages`) before anything larger, then
  `run --dry-run --cost-from runs/pilot.jsonl` with the main run's options to price it.

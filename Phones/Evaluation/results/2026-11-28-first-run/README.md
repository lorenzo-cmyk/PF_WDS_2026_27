# First run, 2026-11-28 (budget €1): exploratory

Phone Finder's assistant against the same LLM without the harness, on the 32 scenarios of
`scenarios/scenarios.yaml` as of commit `d83090e` (the records carry each scenario as it was: `scenario_def`).

| | |
| --- | --- |
| arms | `assistant:meta/muse-ember` and `bare:meta/muse-ember` (OpenRouter); that `bare` arm had Phone Finder's curated knowledge in its prompt, so it is today's `bare-curated-knowledge` (the prompts are the same up to spacing) |
| simulated user | `deepseek/deepseek-v4.1-flash-1017` |
| reader of replies | `openai/gpt-6-luna` (one, no check) |
| run | `-r 1 --max-turns 6`, both arms told the date 2026-11-23 (the price snapshot) |
| cost | $0.53 recorded by OpenRouter, about €0.48 |

Run as a pilot (`nurse-12h-shifts`, `iphone-to-android-2026`, `apple-watch-owner`), then the other 29 scenarios
in three batches into the same file with `--resume`. One assistant dialogue (`midrange-no-xiaomi`) ended in an
error (`show_picks` refused its filter link four times) and was run again; the failed one is in
`main.retried.jsonl.gz`.

## Files

- `main.jsonl.gz`: the 64 dialogues as the run judged them (one JSON line each, whole conversations).
- `main.rescored.jsonl.gz`: the same dialogues judged again with the fixes of commit `248dfcf` (below), without
  `apple-watch-owner`: the results to read.
- `main.retried.jsonl.gz`: the dialogue that failed and was run again.
- `main.meta.json`: when and with what code each part of the run started.
- `pilot.log`, `batch1.log` to `batch3.log`: what `run` printed.

The commands read plain JSONL: `gunzip -k main.rescored.jsonl.gz`, then for example
`uv run python -m src.decision compare results/2026-11-28-first-run/main.rescored.jsonl --by-tests` or `bias`.

## What this run is

An exploratory run, not a test of hypotheses: the hypotheses of `scenarios/README.md` were not written down before it,
and its judging was fixed after the results were seen (below). Read its numbers as a pilot at scale. One dialogue per
scenario and arm, one reader of replies (no second model to check it), one simulated user, `--max-turns 6` (the default
is 8: the cap cut 13% of the bare arm's dialogues and 3% of the assistant's).

Its `bare` arm had Phone Finder's curated knowledge (the camera and chipset rankings, the particular features) in its
prompt: it is today's `bare-curated-knowledge`, so the comparison is the harness over a prompt that already has the
knowledge, not over nothing; the arm with nothing (`bare`) was not run.

It also differs from the chat a person uses in two ways that the code has since fixed, so a later run is not comparable
with it: the assistant's turns could run for 600 seconds (the web app's limit is 90) and the bare arm's had no limit but the
HTTP timeout, with an 8,000-token output cap against the assistant's 16,000, and the simulated user was shown
each phone with facts a card does not show (weight, 5G, NFC) and without the chipset, memory and cameras it does, and
never saw the quick replies or the versions widget (`render` in `src/decision/dialogue.py`, version `ui-2`; these
records have none).

## Fixes made after the run (judging only, both arms alike)

1. A reply naming the version the user buys ("Samsung Galaxy A27 (6 GB RAM / 128 GB)") was taken for a phone not
   sold here; such names now match their phone, and `rescore` places saved names again. It had failed four of the
   assistant's right choices (the bare arm's names do not carry versions).
2. With a memory clause (`storage`, `ram`), the price is now that of a version with that memory, not the phone's
   cheapest. Under it `apple-watch-owner` (an iPhone with 256 GB for at most €700) accepts no phone, so it is left
   out of the rescored file; its budget is €750 from the next run (the file's persona says 750, the dialogues were
   played with 700, so `rescore` refuses them against the current file: `--only` the other 31).

`rescore` reports what it moved, arm by arm: it placed 6 of the assistant's 31 bought phones differently (5 scores
changed) and none of the bare arm's (2 scores changed, by fix 2, both from right to wrong). A fix that helps one arm
because of how that arm writes is legitimate, but it was found by auditing the assistant's failures: the bare arm's
right answers were not audited with the same care.

## Results, four readings

The same dialogues, four readings of them (paired by scenario on the score, `compare`; sign-flip test):

| reading | `compare` of the unzipped files | scenarios | assistant | bare | difference [95% CI] | better / worse / tied | p |
| --- | --- | --- | --- | --- | --- | --- | --- |
| as judged during the run | `main.jsonl --drop-errors` | 32 | 0.68 | 0.55 | +0.14 [-0.10, +0.38] | 11 / 6 / 15 | 0.33 |
| the same, the failed dialogue counted | `main.jsonl` | 32 | 0.65 | 0.55 | +0.10 [-0.14, +0.36] | 11 / 7 / 14 | 0.48 |
| judged again with both fixes | `main.rescored.jsonl --drop-errors` | 31 | 0.87 | 0.50 | +0.37 [+0.13, +0.59] | 15 / 3 / 13 | 0.008 |
| the same, the failed dialogue counted | `main.rescored.jsonl main.retried.jsonl` | 31 | 0.83 | 0.50 | +0.33 [+0.08, +0.57] | 15 / 4 / 12 | 0.019 |

(`compare` reads `main.retried.jsonl` next to `main.jsonl` by itself; the rescored file has none, so it is named.
`batch3.log` printed +0.14, p = 0.33 too, on 31 scenarios: the assistant's failed dialogue was still in the file and
`run` leaves failed ones out of its test.) The difference rests on the two fixes: without them it is not significant.
The fixes look right in themselves, but a confirmatory run has to find the difference again with the judging fixed
beforehand.

**The failed dialogue.** One assistant dialogue (`midrange-no-xiaomi`) ended in an error (`show_picks` refused its
`more_filters` four times: the model passed a JSON string where an object is expected) and was run again; the rerun
is in `main.jsonl` and the failure in `main.retried.jsonl`. A dialogue that fails is a failure of the harness, and
`compare` counts it as a failure of the assistant and reads its first attempt from `main.retried.jsonl` in place of
the rerun (`--drop-errors` leaves it out): the "failed dialogue counted" rows above.

**Chance.** A phone drawn at random from the catalogue scores 0.03 on average in these scenarios (`chance` column),
so both arms are far above the floor.

## Results (`main.rescored.jsonl`, 31 scenarios)

| | assistant | bare |
| --- | --- | --- |
| bought a right phone | 87% | 52% |
| a right phone was shown | 94% | 77% |
| mean score | 0.87 | 0.50 |

Of bare's wrong choices, 53% broke the budget and 27% the year. By group (too few scenarios each to be significant):
the harness wins `recent` (1.00 against 0.33), `named` (1.00 against 0.38), `constraints` (0.73 against 0.38) and
`brand` (0.83 against 0.50), and loses `unstated` (0.50 against 1.00: 2 of 4 against 4 of 4).

- **`control` is not clean.** The control scenarios are there to catch a rigged comparison, and the assistant is ahead
  there too (1.00 against 0.67, 1 better and 2 tied of 3): three scenarios cannot say, but it is the row to read
  transcripts of first.
- **`recent` and `named` are won by anything that has the data.** A bare LLM does not know phones of 2026, so these
  10 scenarios say the assistant has the catalogue, not that its harness is good.
- **`unstated` goes the other way**, with a `reticent` user and a turn cap of 6: read those transcripts before
  explaining it (whether the questions cost the assistant turns, or its answers to the `reticent` user were wrong).

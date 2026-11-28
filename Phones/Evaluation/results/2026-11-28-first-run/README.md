# First run, 2026-11-28 (budget €1)

Phone Finder's assistant against the same LLM without the harness, on the 32 scenarios of
`scenarios/scenarios.yaml` as of commit `d83090e` (the records carry each scenario as it was: `scenario_def`).

| | |
| --- | --- |
| arms | `assistant:meta/muse-ember` and `bare:meta/muse-ember` (OpenRouter) |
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

## Fixes made after the run (judging only, both arms alike)

1. A reply naming the version the user buys ("Samsung Galaxy A27 (6 GB RAM / 128 GB)") was taken for a phone not
   sold here; such names now match their phone, and `rescore` places saved names again. It had failed four of the
   assistant's right choices.
2. With a memory clause (`storage`, `ram`), the price is now that of a version with that memory, not the phone's
   cheapest. Under it `apple-watch-owner` (an iPhone with 256 GB for at most €700) accepts no phone, so it is left
   out here; its budget is €750 from the next run.

The hypotheses of `scenarios/README.md` were not written down before this run, and the fixes came after it.

## Results (`main.rescored.jsonl`, 31 scenarios)

| | assistant | bare |
| --- | --- | --- |
| bought a right phone | 87% | 52% |
| a right phone was shown | 94% | 77% |
| mean score | 0.87 | 0.50 |

Paired by scenario on the score: +0.37 [+0.13, +0.59], 15 better, 3 worse, 13 tied, p = 0.008. Of bare's wrong
choices, 53% broke the budget and 27% the year. By group (too few scenarios each to be significant): the harness
wins `recent`, `brand`, `constraints`, `named` and `control`, and loses `unstated` (2 of 4 against 4 of 4).

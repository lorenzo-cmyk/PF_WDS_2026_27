# Evaluation

Part of the `gsmarena-datasheets` repository. The measurements: **does Phone Finder's harness lead a
person to the right phone, compared with the same LLM without it?**

A **scenario** is a simulated user and an oracle, both written by hand (`scenarios/scenarios.yaml`). The same
simulated user talks to each **arm** and the phone it ends up with is judged by the oracle. Two kinds of arm, on any
model (OpenRouter ids):

- `assistant:<model>`: Phone Finder's own `Assistant`, as the web app runs it (tools, read-only store, components);
- `bare:<model>`: the same kind of LLM as a plain chat, with no tools and no data (told only the date and that the
  buyer is in Italy), at the same sampling as the assistant (temperature 0, unless the model takes none).

**Scope: phones announced 2023 to 2026.** The oracle only accepts phones of Phone Finder's catalogue (announced 2023
to 2026, with a price on idealo.it), and that is part of the suite: it is what the harness knows and what the app
sells. The bare LLM is not told it. A phone it recommends outside that scope (an older phone, one idealo does not
sell, a misnamed one) is a phone the user could not buy here, so it is a wrong choice (`unavailable`), reported in its
own column; it is not left out and not counted as no choice.

## Scenarios

```yaml
- id: budget-5g-battery
  persona: >                       # what the simulated user knows about itself, in words
    You are a student with about 300 euros. You want a phone that lasts two days, with 5G.
  tests: constraints               # optional label of what it probes: `compare --by-tests` cuts the results by it
  opening: Hi, I need a new phone.   # optional: its first message (else the persona writes one)
  style: corrects                  # optional: how forthcoming the user is: corrects (default), reticent, open
  target:                          # the oracle: the rule for the right phone, `filter` or `models`
    filter: {price: [null, 300], features: [5g], battery: [5000, null], not_brand: [Apple]}
    best_by: battery               # optional: rank the matching phones, best first
  # or:  target: {models: [google-pixel-10]}     (one particular phone, or several acceptable ones, by slug)
```

- **Persona and target are written together**; nothing is derived from the target, and nothing checks that they
  agree. `check` shows what each target accepts, so look at it before running anything (`run` refuses a target that
  accepts nothing). `scenarios/TEMPLATE.yaml` is a commented skeleton, `scenarios/README.md` a planning sheet (what to
  cover, hypotheses to write down before the first run).
- **A filter** has the keys and the meaning of Phone Finder's own filters (`Query`): `price`, `year`, `screen`,
  `battery` (ranges `[lo, hi]`, either end null), `weight` (at most), `refresh`, `charging`, `ram`, `storage` (at
  least), `brand`, `vendor`, `features` (`5g`, `nfc`, `esim`, `wireless`, `jack`, `card`, `ip68`, `oled`) and
  `not_brand`. A missing value fails a filter on it.
- **`style`** is how forthcoming the simulated user is, the same for every arm. `corrects` (the default) says only
  what it is asked, but objects when it is shown phones that break what it knows about itself (by what it was told
  or shown of them), as a person would. `reticent` only answers and never objects: what a questioning interface has
  to find out by itself (the `unstated` scenarios). `open` says all its needs in its first message (no `opening`):
  filtering and recommending alone. A user that never objects favours the interface that asks questions, so it is a
  choice made per scenario, not the default.
- **`best_by`** is a fact (`price`, `battery`, `weight`, `screen`, `charging`, `refresh`, `ram`, `storage`); price and
  weight rank lowest first, the others highest first, and `-x` flips it. Without it every accepted phone is equally
  right.
  Brands and chip vendors are checked against the catalogue (they are case-sensitive: `vivo`, `OnePlus`), so a typo
  is an error, not a filter that matches nothing.
- **Judging**: when the conversation ends, the simulated user is offered the phones the interface recommended (cards,
  tables, comparisons and the phones its text names, the ones outside the catalogue too) by name only, and says which
  it buys, or none. It does not see the catalogue's specs or prices at that point: what the interface said and showed
  is in the conversation it remembers, which is what a real user has. The oracle judges **that choice**: `correct` (an accepted phone), `rank` and `top1` (with `best_by`), and `violations`: the filter clauses the
  phone breaks (`price`, `5g`, `not_brand`, ...), `not_the_model`, `unavailable` (a phone outside the catalogue) or `no_choice`. The record also has `shown_right`
  (a right phone was among those shown, whatever the user bought) and `shown_best`. An interface that shows more
  phones has more chances to show a right one, which is why the user's own choice is the headline.

## Run it

Python 3.12+, with [uv](https://docs.astral.sh/uv/):

```bash
uv sync
uv run python -m src.decision check                      # what each scenario's oracle accepts; no LLM
uv run python -m src.decision run -a assistant:deepseek/deepseek-v4.1-flash,bare:deepseek/deepseek-v4.1-flash -r 3
uv run python -m src.decision compare runs/run.jsonl --baseline bare:deepseek/deepseek-v4.1-flash --by-tests
```

`run` options: `-s` the scenario file, `--only a,b` some scenarios, `-r` dialogues per scenario and arm (repeats),
`-m` the simulated user's model, `-j` dialogues at a time, `--max-turns`, `--extractor` (below), `--resume` (keep the
file, skip what it holds, run the failed again; failed ones move to `<name>.retried.jsonl`).

- **Extractors**: after each reply, models list the phones it recommends (the same for every arm, the assistant
  included). `--extractor a,b` runs them all on every reply: the first one's list counts, and the others are checks;
  the summary says in what share of replies they disagreed. The default is Sonnet 5.5, checked by Opus 5.5.
- **Versions**: a run records the repository's version, a hash of Phone Finder's system prompt (the assistant arm
  runs it unchanged) and a hash of the simulated user's instructions (`simuser`). `--resume` refuses a file started
  with other versions (`--force-code`), and `compare` refuses records of different harnesses or of different
  simulated users (`--mixed-code`).
- **`compare`** leaves out dialogues that ended in an error (`--keep-errors` keeps them), turns an arm run with more
  than one simulator into one arm per simulator (`arm@simulator`), and tests each arm against the baseline, paired by
  scenario. The unit is the scenario, not the dialogue: repeats of one scenario are one case seen several times (and
  repeat n of one arm has nothing in common with repeat n of the other), so each arm's repeats are averaged into one
  rate of right phones per scenario. The comparison gives the mean difference over the scenarios both arms ran, a
  bootstrap 95% interval over scenarios, how many scenarios each arm wins, and a sign-flip permutation test (exact up
  to 20 scenarios that differ). With few scenarios it cannot reach significance (5 scenarios all one way give p =
  0.062, 6 give 0.031): that is the honest answer, and more repeats do not change it. The per-arm table's Wilson
  intervals count every dialogue and are descriptive only.

Every record carries each model's whole exchange (`messages`) and a `.meta.json` says when and with what code the run
started. `runs/` is not tracked; a run worth keeping is copied to `results/<date>-<name>/` with a README saying what
each file is (the folder does not exist yet).

`run` calls OpenRouter with Phone Finder's settings and key (`OPENROUTER_API_KEY` in `Phone-Finder/.env`). **It
costs money**: the simulated user, the arm and every extractor each bill per dialogue.

## How it works

- `scenario.py`: the format, the loader and the oracle (`Oracle.judge`, `Oracle.choose`).
- `simuser.py`: the simulated user, an LLM playing the persona in the scenario's style; it talks, ends with `DONE`,
  and then says which of the phones shown it buys.
- `dialogue.py`: the conversation. The user reads the interface's events rendered as text (each phone with its
  price and key specs, a question's options) and answers in words, controls included.
- `assistant_arm.py`, `llm_arms.py`: the two arms; `names.py` places the phone names an LLM writes on the catalogue
  (the brand is kept: "Xiaomi 15" is never the OnePlus 15).
- `report.py`: per-arm table with 95% Wilson intervals, the paired test, and where the bare LLM's names land
  (the catalogue, phones idealo doesn't sell, nowhere).
- The catalogue comes from Phone Finder's library (`../Phone-Finder/src/backend`), so the facts are the same
  definitions as the filters and the assistant's `phones` table.

## Tests and lint

```bash
uv run pytest --cov
uv run black src tests && uv run pylint src tests
```

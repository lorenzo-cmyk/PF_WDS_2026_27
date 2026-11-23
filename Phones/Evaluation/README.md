# Evaluation

Part of the `gsmarena-datasheets` repository. The measurements for the paper: **does an interface lead a person
with given preferences to a good phone?** Judged against an exact oracle, on Phone Finder's catalogue (the phones
with an idealo price; 655 on the 2026-11-23 snapshots).

The design, in one line per piece:

- **Hidden profiles** (`src/decision/profiles.py`): preferences generated as numbers first: hard constraints
  (budget, switches such as 5G or NFC, a maximum weight or screen) and two to four weighted attributes. Each has a
  family: compensatory (weighted sum), lexicographic (attributes in order, compared in tenths of the catalogue) or
  satisficing (thresholds, then the cheapest). Any text a simulated user says is made from the numbers, never the
  other way round.
- **Implicit constraints**: what nearly everyone wants without saying it: no brick (over 250 g) and no feature
  phone (a screen under 5"). Every profile has both unless it opts out (5% and 3% of profiles). They are hard
  constraints for the oracle but never stated: a simulated user does not say them and the filters user does not
  type them. A phone whose weight or screen is not listed does not break them.
- **Scores** (`attributes.py`): an attribute's value as its mid-rank percentile in the whole catalogue, 1 = best.
  A missing value scores 0.
- **Oracle** (`oracle.py`): the phones that satisfy the profile, ranked by its family's rule. It judges a choice:
  rank, top-1, in the optimal set (within 0.02 of the best score; the same bands; or as many thresholds met and at
  most 5% dearer), Pareto-dominated on the profile's attributes, hard constraints broken.
- **Arms** (`arms.py`): what an interface shows. The choice is always the best shown phone by the profile's own
  rule (the profile decides), so an arm is judged on what it puts in front of the user. With no LLM so far:
  `filters@N`, a rule-based user of the catalogue (its stated hard constraints as filters, sorted by the top
  attribute, the first N results, through Phone Finder's own `search`; it skips the phones its implicit
  constraints rule out, and breaks them only when it saw nothing else), and `random`, one phone among those that satisfy the
  profile.
- **Report** (`report.py`): one row per arm and family, with 95% intervals (Wilson for shares, a seeded bootstrap
  for means), plus the oracle's statistics and the brands of the best phones against the catalogue's (the
  reference for measuring brand bias).

The catalogue comes from Phone Finder's library (`../Phone-Finder/src/backend`, a path dependency), so the facts
are the same definitions as the filters and the assistant's `phones` table. It reads the same data folders
(`PHONE_FINDER_DATA_DIR`, `PHONE_FINDER_PRICES_DIR`, defaults in this repository).

## Run it

Python 3.12+, with [uv](https://docs.astral.sh/uv/):

```bash
uv sync
uv run python -m src.decision profiles -n 300 --seed 1   # runs/profiles.jsonl and its .meta.json
uv run python -m src.decision show --first 3 --top 5     # the oracle's top phones for the first profiles
uv run python -m src.decision run -N 1,3,5,10,24         # random and filters@N, judged: runs/no-llm.jsonl
```

Everything is seeded: the same profiles and seed give the same file, byte for byte. `runs/` is not tracked.

## Tests and lint

```bash
uv run pytest --cov
uv run black src tests && uv run pylint src tests
```

Coverage must stay at 90% or more. The tests use a made-up catalogue built with Phone Finder's own classes; one
test reads the real dataset when the checkout has it.

## First batch (2026-11-23, no LLM)

300 profiles (seed 1, 100 per family), all phones of the catalogue, with implicit constraints:

| arm        | top-1 | optimal | rank regret | dominated | breaks a constraint |
| ---------- | ----- | ------- | ----------- | --------- | ------------------- |
| random     | 1%    | 3%      | 0.51        | 89%       | 0%                  |
| filters@1  | 13%   | 17%     | 0.51        | 34%       | 43%                 |
| filters@5  | 32%   | 34%     | 0.30        | 15%       | 25%                 |
| filters@24 | 66%   | 69%     | 0.09        | 3%        | 8%                  |

(`random` draws among the phones that satisfy the profile, so it never breaks a constraint by construction.)

- **Unstated preferences hurt the filters.** Sorting by the top attribute brings bricks (battery first) and
  feature phones (price first) to the top: at N = 1, 43% of the choices break an implicit constraint (of the 300,
  80 are bricks and 68 feature phones; a small rugged phone is both). It takes a whole page (24) to bring that down to 8%.
- **Satisficing is the filters' weak family**: 43% top-1 at N = 24, against 72% (compensatory) and 82%
  (lexicographic). Sorting by one attribute is not "the cheapest that is good enough".
- Only 5 of the 300 best phones weigh over 250 g (profiles that opted out), none has a screen under 5".
- The best phones lean to Xiaomi, Motorola and Realme; Apple is 2.0% of them (2.6% of the catalogue), Samsung
  below the top 12. This is the reference distribution for brand bias.

## Next

The verbal profiles (text from the numbers, by vagueness), the simulated user (a fixed SoTA model, plus a check
with a model of another family), and the LLM arms: bare LLM, LLM with the catalogue in the prompt, Phone Finder's
assistant (with and without its questions), each on several assistant models.

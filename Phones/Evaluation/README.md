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
- **Scores** (`attributes.py`): an attribute's value as its mid-rank percentile in the whole catalogue, 1 = best.
  A missing value scores 0.
- **Oracle** (`oracle.py`): the phones that satisfy the profile, ranked by its family's rule. It judges a choice:
  rank, top-1, in the optimal set (within 0.02 of the best score; the same bands; or as many thresholds met and at
  most 5% dearer), Pareto-dominated on the profile's attributes, hard constraints broken.
- **Arms** (`arms.py`): what an interface shows. The choice is always the best shown phone by the profile's own
  rule (the profile decides), so an arm is judged on what it puts in front of the user. With no LLM so far:
  `filters@N`, a rule-based user of the catalogue (hard constraints as filters, sorted by the top attribute, the
  first N results, through Phone Finder's own `search`), and `random`, one phone among those that satisfy the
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

300 profiles (seed 1, 100 per family), all phones of the catalogue:

| arm        | top-1 | optimal | rank regret | dominated |
| ---------- | ----- | ------- | ----------- | --------- |
| random     | 2%    | 5%      | 0.48        | 88%       |
| filters@1  | 25%   | 31%     | 0.17        | 29%       |
| filters@5  | 42%   | 46%     | 0.08        | 13%       |
| filters@24 | 63%   | 67%     | 0.02        | 6%        |

The filters do well on compensatory and lexicographic profiles (74–78% top-1 at N = 24) and worse on satisficing
ones (38%): sorting by one attribute is not "the cheapest that is good enough". No arm breaks a hard constraint,
as the filters enforce them.

Seen in this batch, to settle before the profiles are frozen:

- 22% of the best phones weigh over 250 g (rugged phones with huge batteries) and 9% have a screen under 5"
  (feature phones): a profile ignores every attribute it does not name, so a price-only or battery-heavy profile
  ends on phones few people would want.
- The best phones lean to Motorola, Ulefone, Cubot and Oscal and away from Samsung (2.3% of the best phones,
  8.2% of the catalogue), since the attributes are specs and price. This is the reference distribution for brand
  bias.

## Next

The verbal profiles (text from the numbers, by vagueness), the simulated user (a fixed SoTA model, plus a check
with a model of another family), and the LLM arms: bare LLM, LLM with the catalogue in the prompt, Phone Finder's
assistant (with and without its questions), each on several assistant models.

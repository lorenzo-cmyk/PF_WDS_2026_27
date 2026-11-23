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
  rule (the profile decides), so an arm is judged on what it puts in front of the user. When nothing shown
  satisfies the profile, the phone that breaks the fewest constraints, then the one with the highest weighted
  score. With no LLM so far:
  `filters@N`, a rule-based user of the catalogue (its stated hard constraints as filters, sorted by the top
  attribute, the first N results, through Phone Finder's own `search`; it skips the phones its implicit
  constraints rule out, and breaks them only when it saw nothing else), and `random`, one phone among those that satisfy the
  profile.
- **Verbal profiles** (`verbal.py`): the profile in words. The persona sheet is what the simulated user knows
  about itself (budget, must-haves, limits, priorities in order with how much each matters, how it decides), the
  same at both vagueness levels. The opening message comes from templates in code, seeded by the profile id:
  low vagueness states everything, high vagueness one or two wishes in everyday words and no numbers. Implicit
  constraints are in neither.
- **Simulated user** (`simuser.py`): an LLM playing the person from its persona sheet. Its first message is the
  fixed opening; then it answers briefly, as a non-expert, says only what it is asked at high vagueness, invents
  no wishes, and replies `DONE` when it has been shown phones and has nothing to add. It never chooses.
- **Fidelity probe** (`probe.py`): a fixed interviewer asks every simulated user the same five questions (what
  matters most, budget, must-haves, size and weight, the camera as a distractor). A fixed extractor model writes
  down the profile it hears, from the opening alone and from the whole interview, and that is compared with the
  true profile: budget, must-haves, limits, top priority, recall and order (Kendall τ) of the priorities, and
  wishes the user invented.
- **Dialogue** (`dialogue.py`, `assistant_arm.py`): a simulated user talks to an interface until it says `DONE`,
  the interface fails, or 8 user turns have gone by. The interface answers with Phone Finder's own events; the
  simulated user reads them rendered as text (cards, tables, comparisons as phone names, prices and notes). Every
  phone a card, table, comparison or meter shows counts as shown. A range question on a field the profile has a
  hard number for (budget, maximum weight or screen) is answered in code, as the UI would send it; any other
  question is answered by the simulated user in words (choice options are the model's own words). The first
  interface is Phone Finder's `Assistant`, exactly as the web app runs it, on the same read-only store.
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
uv run python -m src.decision persona --first 3          # the simulated user's instructions and opening
uv run python -m src.decision probe --first 24 -m anthropic/claude-opus-5.5,google/gemini-4-neon
uv run python -m src.decision converse --first 24 -a anthropic/claude-haiku-5.5,deepseek/deepseek-v4.1-flash
```

The commands with no LLM are seeded: the same profiles and seed give the same file, byte for byte. `runs/` is not
tracked.

`probe` and `converse` call OpenRouter with Phone Finder's settings and key (`OPENROUTER_API_KEY` in `Phone-Finder/.env` or
`Phone-Finder/src/backend/.env`; prompts kept off providers that train on them). Models are OpenRouter ids; the
extractor is `anthropic/claude-sonnet-5.5` unless `--extractor` says otherwise. It runs `-j` interviews at a time
(3 by default) on one event loop, caps each reply's tokens and retries on 402 and 429: OpenRouter reserves a
request's worst-case cost against the key's credit while it runs, so many requests at once can be refused.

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

## Simulated user: fidelity pilot (2026-11-23)

The first 24 profiles (15 high vagueness, 9 low), two simulators from different families, Claude Sonnet 5.5 as
the extractor:

| simulator       | stage                | budget | must-haves | top priority | priority recall | order τ | invents |
| --------------- | -------------------- | ------ | ---------- | ------------ | --------------- | ------- | ------- |
| both (template) | opening, high        | 0%     | 13%        | 100%         | 0.42            | 1.00    | 0%      |
| both (template) | opening, low         | 100%   | 100%       | 100%         | 1.00            | 0.93    | 0%      |
| Claude Opus 5.5 | whole interview, all | 100%   | 100%       | 100%         | 1.00            | 1.00    | 0%      |
| Gemini 4 Neon   | whole interview, all | 100%   | 100%       | 100%         | 1.00            | 1.00    | 0%      |

- **The vagueness manipulation works**: a high-vagueness opening carries the top priority and 42% of the
  priorities, no budget, and the must-haves only when there are none; a low one carries everything. (The
  openings are templates, so the two simulators share these rows.)
- **Both simulators are faithful when asked directly**: every field right after the interview, no invented wish
  (the camera question gets "not really"). There is no simulator effect to see here, which also means the probe is
  too easy to separate them: the open question is how they behave with a real assistant's questions.
- **Cost**: $0.009 per interview with Claude Opus 5.5, $0.032 with Gemini 4 Neon (about 1,100 output tokens per
  interview against 210: thinking). Replies are short with both (median 12 and 14 words).
- Two artefacts found and fixed before this run: "lots of memory" read as storage (RAM and storage now have
  distinct everyday names), and a satisficing user's "then the cheapest" counted as an invented priority on price
  (price is one of its criteria, as for the oracle).

## Assistant arm: pilot (2026-11-23)

The first 24 profiles (15 high vagueness, 9 low), Claude Opus 5.5 as the simulated user, two cheap assistants of
different families. The filters and random rows are the same 24 profiles from the no-LLM batch:

| arm                         | top-1 | optimal | rank regret | dominated | breaks a constraint | $/dialogue |
| --------------------------- | ----- | ------- | ----------- | --------- | ------------------- | ---------- |
| random                      | 0%    | 0%      | 0.46        | 83%       | 0%                  | -          |
| filters@5                   | 50%   | 50%     | 0.19        | 19%       | 12%                 | -          |
| filters@24                  | 67%   | 67%     | 0.05        | 0%        | 0%                  | -          |
| assistant, Claude Haiku 5.5 | 58%   | 62%     | 0.11        | 5%        | 8%                  | $0.004     |
| assistant, DeepSeek V4.1 F. | 75%   | 79%     | 0.02        | 0%        | 0%                  | $0.008     |

- **The pipeline works end to end**: 47 of 48 dialogues ended with the user's `DONE` (median 3.5 and 5 user
  turns), one on the assistant's 120k-token limit. The simulated user added $0.018 per dialogue.
- **A cheap assistant is already in the filters' range**: DeepSeek V4.1 Flash picks the oracle's best for 75% of
  the profiles, against 67% for a user who scans a whole page of filtered results. With 24 profiles the intervals
  overlap widely: this is a plumbing check, not a result.
- **The failures are the interesting part.** Both of Haiku's broken constraints come from vague users: one never
  said it needed 5G and a card slot, and the assistant did not ask; the other never said its 170 g limit, and
  after one budget question the assistant showed phones and the user was done. Eliciting what the user did not
  say is where the arms will differ.
- Subsets this small are noisy: filters@24 does not depend on vagueness, yet it gets 80% on the 15 high-vagueness
  profiles and 44% on the 9 low ones. The full runs need many more profiles, and comparisons paired by profile
  (every arm on the same profiles).

## Next

- The other LLM arms: a bare LLM (no tools, no data; its phones mapped to the catalogue by name) and an LLM with
  the catalogue in the prompt; the assistant without its questions (the ablation).
- Paired statistics by profile (the same profiles in every arm) and more profiles; several assistant models.
- The OpenRouter key's $5 limit: the pilots used $3.48 of it.

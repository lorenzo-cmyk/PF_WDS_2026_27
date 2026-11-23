# Review of the evaluation, 2026-11-23

**Status: the findings of both reviews are fixed (see "Fixed" and the end of the file). The pilots are kept as a
historical reference only: every run is redone from scratch on the current code.** The pilots were re-judged with the fixes
(`results/2026-11-23-pilots/rejudged/`): their numbers did not move.

A review of `Evaluation/` before the paid runs of `PLAN.md`: what it measures, what is built and run, what is wrong,
and what is left. The code was read by an independent reviewer (a fresh agent given the code, not the conclusions);
every finding below marked confirmed was checked again by running it on the real catalogue or the pilot records.

## What we are measuring

The paper's question: **does an interface lead a person with given needs to the right phone?** On Phone Finder's
catalogue (655 phones with an idealo price), five ways of choosing are compared on the same hidden profiles:

| arm         | what it is                                                                          |
| ----------- | ----------------------------------------------------------------------------------- |
| `filters@N` | a rule-based user of the catalogue's filters, looking at the first N results        |
| `assistant` | Phone Finder's assistant (tools, read-only SQL, components), as the web app runs it |
| `noq`       | the same assistant unable to ask questions (the ablation)                           |
| `context`   | a plain LLM with the whole catalogue in its prompt, no tools                        |
| `bare`      | a plain LLM with no data, answering from memory (what people do with a chatbot)     |

A profile is numbers (budget, must-haves, two to four weighted attributes, a decision rule); an exact oracle ranks
the phones for it; an LLM plays the person (it talks, never chooses); the person's choice is the oracle's best
among the phones the interface showed. Measures: top-1, optimal set, rank regret, Pareto dominance, broken
constraints, cost; for `bare`, phones that do not exist or are not sold, price errors, brand shares.

## What is built and run

| piece                           | state                                                                       |
| ------------------------------- | --------------------------------------------------------------------------- |
| profiles, oracle, filters arm   | built, tested; 300 profiles drawn (seed 1), no-LLM batch run                |
| verbal profiles, simulated user | built, tested; fidelity probe run with Opus 5.5 and Gemini 4 Neon (24 each) |
| assistant arm                   | built, tested; pilot with Haiku 5.5 and DeepSeek V4.1 Flash (24 each)       |
| bare and context arms           | built, tested; bare piloted (24), context only smoke-tested (2)             |
| noq ablation                    | built, tested offline; never run on a real model                            |
| free models, retries            | built, tested; free probe (Nemotron 3 Ultra, Gemma 4 31B) running           |
| full message logs (thinking)    | built, tested; not yet in any real run                                      |
| results kept                    | `results/2026-11-23-pilots/` (paid pilots, without thinking)                |

76 tests, 100% coverage, pylint 10/10. 8 commits on `paper-evaluation`, nothing pushed.

## Findings

Most severe first. "Pilots affected" says whether a number reported in the README is touched.

| #   | finding                                                                                                                                                                                                                                                                                                                                                                | status    | pilots affected                                            |
| --- | ---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | --------- | ---------------------------------------------------------- |
| 1   | **The name matcher ignores the brand.** It strips brand words and joins the rest, so 51 keys hold phones of different brands: "Xiaomi 15" also gives the OnePlus 15, "Realme 14 5G" the Xiaomi 14. Every one counts as shown.                                                                                                                                          | confirmed | bare: extra phones, brand shares                           |
| 2   | **The 4G/5G filter fails when one version has no generation in its name.** GSMArena calls the 5G A17 "Samsung Galaxy A17" and the other "Galaxy A17 4G": "Galaxy A17 5G" matches both. In p0004 the LLM said "A17 5G" and the user was credited with the A17 4G. 18 of 397 pilot names hit several phones.                                                             | confirmed | bare                                                       |
| 3   | **What counts as shown differs by arm.** For bare and context, every catalogue phone named anywhere in the text counts (median 8.5, up to 18 per dialogue); for the assistant only cards, tables, comparisons and meters (median 6, up to 19), never phones it names only in its text. The choice is the best of everything shown in any turn, so breadth is rewarded. | confirmed | all LLM arms                                               |
| 4   | **The simulated user does not know the implicit constraints; the filters user does.** No brick and no feature phone are in no persona, so the simulated user cannot object when shown one (and says DONE), while the filters user skips such phones. The oracle's `choose` knows them for every arm.                                                                   | confirmed | assistant, bare (the two Haiku failures were of this kind) |
| 5   | **A crash loses everything shown and counts as a broken constraint.** An exception rebuilds the record from an empty dialogue (no choice, regret 1), and the report's "breaks a constraint" counts `no_choice` too. The assistant's own failures keep what was shown; the extractor's or simulator's do not, so bare and context carry the extra risk.                 | confirmed | none crashed in the pilots                                 |
| 6   | **The simulated user sees less than a UI user.** Rendering keeps names, prices and notes, and drops table cells, comparison rows, the meter's value and the "Show all N" link. In the bare arm the specs are in the text it reads.                                                                                                                                     | confirmed | assistant (slightly)                                       |
| 7   | **The assistant does not get the page context the app sends.** The frontend sends `lastPicks` every turn; the evaluation sends none, so the README's "exactly as the web app runs it" is not quite true.                                                                                                                                                               | confirmed | assistant (small handicap)                                 |
| 8   | **DONE must be the whole reply.** "Thanks, I'll take X. DONE" keeps the dialogue going, which adds turns and shown phones.                                                                                                                                                                                                                                             | confirmed | unknown                                                    |
| 9   | **The cost column leaves out the extractor** for bare and context.                                                                                                                                                                                                                                                                                                     | confirmed | README costs (small)                                       |
| 10  | Coded slider answers use up one of the 8 user turns (only the assistant asks sliders); the bootstrap's lower percentile is off by one index; dominance and utility regret are computed only on choices that break nothing; the mention price error takes the best of several matched phones.                                                                           | confirmed | negligible                                                 |

Checked and correct: the oracle's scores, ranking and ties, the optimal sets, Pareto dominance, the fallback choice,
`violations`, the Wilson interval and the probe's Kendall τ.

## Design risks (choices, not bugs)

- **The person is a perfect chooser** over everything shown, at any turn. Arms are ranked on the shown set, so the
  size of that set has to be reported next to top-1, or the choice limited to what the interface recommends.
- **Random draws among phones that satisfy the profile**: a floor for regret, not for broken constraints.
- **Vagueness is not balanced by family** in the first 48 profiles (12 high-vagueness lexicographic, 5 satisficing):
  stratify the selection, or analyse by stratum.
- **Satisficing thresholds** become three phrases; on discrete attributes (refresh, storage) some cannot be told in
  words. Every arm has the same handicap, but satisficing scores will look low for it.
- **Paired tests** (McNemar, Wilcoxon by profile) are planned and not implemented; the Wilson intervals assume
  independent rows.
- **The probe's must-have question lists every switch**: its 100% fidelity is an upper bound.
- Profiles with 10 or fewer feasible phones are drawn again: the set leans to lenient profiles.

## What is left, in order

**Before any paid run (fixes, no money):**

1. Name matcher: keep the written brand (a name with a brand matches only that brand's phones; one without, a known
   alias such as iPhone/Galaxy/Pixel/Redmi/Poco, or nothing), and pick the version by the catalogue's 5G fact, not
   by the name's suffix. Re-judge the bare pilot.
2. Shown set: one rule for every arm. Proposal: what the interface _recommends_ (the assistant's picks, table,
   comparison, meter; for text, the phones the extractor lists as recommended, run on the assistant's text too), and
   report the shown-set size beside top-1.
3. Implicit constraints in the persona: "you would never want a heavy rugged phone or a basic feature phone; you
   would not think to say so, but you would turn one down".
4. Crashes: judge on what was shown up to the crash, report crashes apart, keep `no_choice` out of "breaks a
   constraint".
5. Send `lastPicks` like the app; render table cells and comparison rows for the simulated user; accept DONE at the
   end of a reply; add the extractor to the cost; fix the bootstrap index.
6. Paired statistics (McNemar for top-1, Wilcoxon for regret) and a stratified choice of the 48 profiles.
7. Freeze: commit the profile file and the code version the paid runs use.

**Then `PLAN.md`** (once the key's limit is raised): phase 0 (Haiku 5.5 as the user, calibrated against the Opus
pilot), phase 1 (48 profiles, four arms, DeepSeek V4.1 Flash and GPT-6 Luna), phase 2 (the free Nemotron 3 Ultra as a
second user). The pilots' numbers in the README stay as pilots: the main study is run after the fixes.

**After the runs:** the paper's tables and figures from `results/`; spec errors of the bare LLM (as for prices); a
small human check that the persona texts carry the preferences the oracle assumes.

## Fixed

| #   | fix                                                                                                                                                                                                   |
| --- | ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| 1-2 | `names.py`: the written brand decides (known sub-brands for names without one, else only keys one brand owns); 4G/5G by the dataset's 5G fact; one phone per name                                     |
| 3   | one rule for every arm: phones an interface recommends (cards, tables, comparisons, text read by the same `MentionReader`, the assistant's too); meters no longer count; shown-set size in the report |
| 4   | the persona states the implicit constraints as unsaid but turned down when offered                                                                                                                    |
| 5   | a failed turn ends the dialogue and keeps what was shown; "no phone" is its own column, not a broken constraint                                                                                       |
| 6   | rendering shows each phone's price and key specs, the meter's sentence, the "show all" link                                                                                                           |
| 7   | the assistant gets `lastPicks` like the app                                                                                                                                                           |
| 8   | DONE is accepted at the end of a reply                                                                                                                                                                |
| 9   | the cost per dialogue includes the extractor                                                                                                                                                          |
| 10  | coded answers are not user turns; the bootstrap index is right; dominance stays among valid choices, labelled so                                                                                      |
| -   | paired tests (`stats.py`, `compare --baseline`), stratified selection (`--stratified 48`), frozen profiles (`profiles/v1.jsonl`), a `.meta.json` with the code version for every run, `rejudge`       |

## Second review, 2026-11-23 evening

By an independent reviewer, after the day's Phone Finder changes; the first two checked again by hand. The sample of
the first review's fixes still holds. Today's Phone Finder changes do not break anything here: no code compares error
messages, and the models built by `models.make_model` now inherit Phone Finder's 16k output cap, which the assistant
arm lacked in the pilots.

Found (each fixed or decided; see "Fixed after the second review" below):

1. **A run cannot be resumed, and failed dialogues count as results.** `Recorder` (`cli.py:148`) empties the output
   file at start and there is no resume. Phase 1 runs its arms one after another, so a run stopped at the $4.50 limit
   loses the last arm, and running it again with the same `-o` deletes what was paid for. Dialogues that ended in an
   error still carry `top1`, and `compare` keeps them as "no phone". Wanted: `--resume` (skip the (arm, profile)
   pairs already in the file), and `compare` leaving out or reporting errored dialogues.
2. **`compare` merges records that share an arm name.** The arm name does not include the simulator: `summary_rows`
   pools them (the pilot and its re-judged copy gave n=48), `paired_rows` (`stats.py:77`) keeps the last. Phase 0
   (Haiku against the Opus pilot) and phase 2 (Nemotron) reuse the same arm names, so their checkpoints cannot be
   computed. Wanted: the simulator in the key (or `--by simulator`), and the phase 0 checkpoint (top-1 within 10
   points, same chosen phone for 70%+) as a command.
3. **Phase 0 compares Opus and Haiku across code changes.** The pilot dialogues ran before the review's fixes
   (persona, rendering, DONE, `lastPicks`, phones named only in the assistant's text not extracted). A Haiku-vs-Opus
   gap would mix the simulator with the code. Either replay a few pilot profiles with Opus on the current code, or say
   so in the plan and the paper.
4. **The assistant arm does not retry a 402.** Phone Finder turns it into an error event, while the simulator,
   extractor and plain-LLM arms retry it; the README says "retries on 402 and 429" without this exception.
5. **Costs:** a failed assistant turn records no usage (`sink.usage` stays empty), so the dearest turns cost $0 in
   the records; PLAN's $0.0076 per assistant dialogue leaves out the extractor reading its text (about $0.0015 more,
   about $0.3 over phase 1: within the margin, not in the estimate).

Smaller:

6. `stats.wilcoxon` finds ties by exact float equality (regret differences can differ in the last bit: round them);
   it uses the normal approximation even with few non-zero pairs (the ablation: use the exact test there); the
   McNemar docstring mentions an "optimal" variant that does not exist.
7. Docs: README says the extractor is Sonnet 5.5 by default, true only for `probe` (`converse` uses Haiku 5.5);
   PLAN's phase 0 probe uses `--stratified 24` while the Opus probe used `--first 24` (not comparable profile by
   profile) and the default extractor (Sonnet, not the Haiku its prose names); `--stratified 16` (phase 2) gives
   6/6/4 profiles per family; the brand-share analysis has no code (the brand tables were made by hand).
8. Tests missing for: compare with duplicate or errored records, `Recorder` on an existing file, the assistant arm
   when a turn ends in an error event with picks already shown, Wilcoxon with near-ties.

### Fixed after the second review

1. `--resume` on `probe` and `converse` (`Recorder`, `cli.py`): the file is kept, (arm, simulator, profile) already
   done are skipped, failed records move to `<name>.retried.jsonl` and run again; the `.meta.json` lists every start.
   `compare` leaves out dialogues that ended in an error (`--keep-errors` keeps them) and says how many.
2. `compare` splits an arm run with several simulators into `arm@simulator`, refuses the same arm and profile twice,
   and names the arms when `--baseline` matches none. The phase 0 and phase 2 checkpoints are the new `agree` command
   (top-1 per simulator, gap, same phone, McNemar, pass at 10 points and 70%).
3. Decided by the user: the pilots are a historical reference, no result or calibration uses them, and every run is
   redone on the current code; phase 0 runs Opus and Haiku as users of the same arms (PLAN.md, about $1 over $5).
4. The assistant arm runs a turn refused for credit or load again after a wait (`assistant_arm.busy`), restoring the
   question the turn answers; README says so.
5. What a refused or failed assistant turn spent cannot be read back from Phone Finder's assistant: README says the
   key's spend is the total to trust. PLAN's phase 1 estimate now includes the extractor ($3.3-4.0, total $4.0-4.7,
   Luna's run the one to shrink).
6. `wilcoxon` rounds differences before finding ties, and is exact up to 25 non-zero pairs (sign flips over the
   observed mid-ranks); the McNemar docstring no longer mentions an "optimal" variant.
7. README: the extractor per command; PLAN: phase 0's probe on `--first 24` with the probe's default extractor
   (Sonnet, as in the Opus probe), phase 2 on 18 profiles (3 per cell), brand shares marked as done by hand.
8. Tests for all of the above: resume (Recorder, converse, probe), compare with errors, simulators and duplicates,
   `agree`, the assistant's retry and give-up, an interface error after picks, Wilcoxon near-ties and both regimes.

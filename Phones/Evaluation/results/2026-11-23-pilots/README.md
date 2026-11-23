# Pilot runs, 2026-11-23

The raw output of the pilots described in `../../README.md`, kept because they cost money. **A historical reference
only**: they ran before the review's fixes, and no result or calibration of the paper uses them; every run is
redone on the current code. One JSON record per line;
`runs/` (where the commands write) is not tracked, so these are copies.

What they hold: every visible reply, every tool call of Phone Finder's assistant with its arguments (the SQL) and
result, every UI event, the phones shown, the oracle's judgment, and usage and cost per dialogue. What they do not
hold: the models' thinking. These runs predate saving the full message histories, so the reasoning is lost.

| file                   | what                                                                                                  |
| ---------------------- | ----------------------------------------------------------------------------------------------------- |
| `profiles.jsonl`       | the 300 hidden profiles (seed 1), with `.meta.json`: the catalogue they were drawn on                 |
| `no-llm.jsonl`, `.txt` | random and filters@N on the 300 profiles, judged, and the printed summary (reproducible, no LLM)      |
| `probe-smoke.jsonl`    | fidelity probe, 2 profiles, Claude Opus 5.5 as the user                                               |
| `probe-pilot.jsonl`    | fidelity probe, 24 profiles x Claude Opus 5.5 and Gemini 4 Neon, Claude Sonnet 5.5 as extractor       |
| `converse-smoke.jsonl` | Phone Finder's assistant (Claude Haiku 5.5), 2 profiles, Opus as the user                             |
| `converse-pilot.jsonl` | the assistant with Claude Haiku 5.5 and DeepSeek V4.1 Flash, 24 profiles each, Opus as the user       |
| `llm-smoke.jsonl`      | bare and context arms (DeepSeek V4.1 Flash), 2 profiles each; one context dialogue hit the old 4k cap |
| `bare-pilot.jsonl`     | bare DeepSeek V4.1 Flash, 24 profiles, Opus as the user, Claude Haiku 5.5 listing the phones named    |

`converse-pilot.jsonl` was re-judged after the fallback choice changed (fewest broken constraints, then the best
score); its numbers did not change.

`rejudged/` holds `bare-pilot.jsonl` and `converse-pilot.jsonl` judged again after the review (`REVIEW.md`) with
`rejudge`: the corrected name matcher (brand kept, 4G/5G by the 5G fact) and meters no longer counted as shown.
Their top-1, regret and dominance did not change; the bare LLM's named brand shares moved a little (Samsung 28% to
24% of named phones). Phones the assistant recommended only in its text were not extracted in these runs.

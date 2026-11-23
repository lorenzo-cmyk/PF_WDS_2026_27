# Free-model fidelity probe, 2026-11-23

The fidelity probe (`probe`, see `../../README.md`) with free OpenRouter models: the first 12 profiles of
`profiles/v1.jsonl`, Nemotron 3 Ultra and Gemma 4 31B as simulated users, Nemotron 3.5 Super as the extractor.
Cost: $0.

| file                         | what                                                                       |
| ---------------------------- | -------------------------------------------------------------------------- |
| `probe-free.jsonl`           | the 15 interviews that ran: Nemotron 3 Ultra 12 of 12, Gemma 4 31B 3 of 12 |
| `probe-free.log`             | the first run's progress                                                   |
| `probe-free-retry.meta.json` | the rerun of Nemotron's 3 failed interviews (code version, command)        |

The first run started before two fixes: its 3 Nemotron failures were the extractor's malformed output (one output
retry then; three now), so those 3 interviews were run again and replace the failures here. Only the rerun's records
carry the models' whole exchange (`messages`). The run was stopped after Gemma's provider kept answering 429 (rate
limit) through every retry: Gemma has 1 interview done and 2 failed, and is not used further.

Result: **Nemotron 3 Ultra is faithful**. After the interview every one of its 12 interviews has the right budget,
must-haves and top priority; priority recall 0.91 at high vagueness and 1.00 at low; one borderline invented wish
(asked about the camera: "decent enough for everyday photos"). It is usable as the second, free simulated user of
`PLAN.md`'s phase 2.

The free extractor is weaker than Claude Sonnet 5.5 was in the paid probe: on the fixed opening texts it took "nothing
fancy" for a wish and missed that "I don't want a brick in my pocket" is about weight. The main study keeps a paid
extractor (Claude Haiku 5.5).

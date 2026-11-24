# gsmarena-datasheets

The project's monorepo: a phone dataset built from GSMArena and idealo.it, an app for choosing a phone from it, and
the measurements for a paper on how well such an app leads people to a good phone. Each part lives in its own folder,
with its own README (start there), dependencies and tests.

| Folder                           | What                                                                                                                                                                                                                                                                                        |
| -------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| [`Datasheets/`](Datasheets/)     | Snapshot of the GSMArena spec page and picture of every phone announced 2023–2026, parsers to validated JSON Lines, CA / EN-DC combos. Standard library only.                                                                                                                               |
| [`Prices/`](Prices/)             | Raw HTML snapshot of idealo.it's smartphone catalogue (fetched by driving a real Chrome with Playwright), parsers to JSON Lines, and the matching of its products to GSMArena phones and to their memory configurations.                                                                    |
| [`Phone-Finder/`](Phone-Finder/) | The web app: catalogue, datasheet (with the price of each version) and an LLM assistant (OpenRouter, or a local Ollama model) over the phones that have an idealo price. FastAPI backend, Next.js frontend built from the Phone Finder design system, a regression suite for the assistant. |
| [`Evaluation/`](Evaluation/)     | The paper's measurements: simulated users with hidden preferences, an exact oracle, and the interfaces (catalogue filters, the assistant, plain LLMs) judged on the phone they lead to. A LaTeX write-up in `paper/`.                                                                       |

## How the parts fit

```
Datasheets ──(parsed/*.jsonl, images/)──┐
                                        ├──> Phone-Finder ──(phonefinder library)──> Evaluation
Prices ─────(matches.jsonl, products)───┘
   └── reads Datasheets' parsed phones to match idealo products to them
```

The parts meet at files, never at imports, except Evaluation, which depends on Phone-Finder's backend library
(`phonefinder`, a path dependency in `Evaluation/pyproject.toml`). A new Datasheets parse or Prices snapshot reaches
Phone-Finder when its backend restarts.

## Working on it

- Python parts are managed with [uv](https://docs.astral.sh/uv/): `uv sync` in a part's folder (Phone-Finder: in
  `src/backend`) creates its `.venv`, `uv run` uses it. Datasheets and Prices need Python 3.10+, Phone-Finder 3.12+;
  Phone-Finder and Evaluation pin 3.15 in `.python-version`. Phone-Finder's frontend needs Node 20.12+.
- Every part has the same checks: black (line length 100 in Datasheets and Prices, 120 in the others), pylint, and pytest with coverage that fails below 90%
  (`uv run pytest --cov`). Phone-Finder's frontend: `npm run check`. Each README has the exact commands.
- Downloaded and generated data stays out of git and is kept in an S3 bucket with rclone, under
  `gsmarena-datasheets/`, in the same folders as here (`Datasheets/data`, `Prices/data`, `Evaluation/…`): see each
  part's README for its `rclone sync` command.
- One `.gitignore`, at the root, for the whole repository: a section for what every part shares, then one per part.

## Status (2026-11-24)

Datasheets, Prices and Phone-Finder are done. Evaluation has its protocol, code, pilots and write-up; its main runs
wait on the OpenRouter budget (`Evaluation/PLAN.md`), and they also decide which model Phone-Finder's assistant uses.

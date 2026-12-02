# gsmarena-datasheets

The project's monorepo: a phone dataset built from GSMArena and idealo.it, an app for choosing a phone from it, and
the measurements of how well such an app leads people to a good phone. Each part lives in its own folder,
with its own README (start there), dependencies and tests.

| Folder                           | What                                                                                                                                                                                                                                                                                        |
| -------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| [`Datasheets/`](Datasheets/)     | Snapshot of the GSMArena spec page and picture of every phone announced 2023–2026, parsers to validated JSON Lines, CA / EN-DC combos. The scraper uses the standard library only; the parsers use Pydantic.                                                                                                                               |
| [`Prices/`](Prices/)             | Raw HTML snapshot of idealo.it's smartphone catalogue (fetched by driving a real Chrome with Playwright), parsers to JSON Lines, and the matching of its products to GSMArena phones and to their memory configurations (and Amazon.it listings, as an extra).                                                                    |
| [`Phone-Finder/`](Phone-Finder/) | The web app: catalogue, datasheet (with the price of each version) and an LLM assistant (OpenRouter, Alibaba, OpenCode Go or a local Ollama model) over the phones that have an idealo price. FastAPI backend, Next.js frontend built from the Phone Finder design system, a regression suite for the assistant. |
| [`Evaluation/`](Evaluation/)     | The measurements: simulated users with a persona choose a phone with Phone Finder's assistant or with a plain LLM, and a hand-written oracle (a filter or particular models) judges the phone they end up with. |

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
  `gsmarena-datasheets/`, in the same folders as here (`Datasheets/data`, `Prices/data`, `Evaluation/…`): see the
  Datasheets and Prices READMEs for the `rclone sync` command (Evaluation's runs go to the same bucket, see its README).
- One `.gitignore`, at the root, for the whole repository: a section for what every part shares, then one per part.

## Status (2026-12-02)

All four parts are done. Evaluation has its scenarios format, oracle, scoring and runner, three arms (the assistant, a
plain LLM with Phone Finder's curated knowledge, and a plain LLM with nothing), 32 hand-written scenarios
(`Evaluation/scenarios/`) and a first full run on six models: see `Evaluation/RESULTS.md` for what it found.

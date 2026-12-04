# notebookcheck-datasheets

The project's monorepo, the laptop counterpart of `gsmarena-datasheets`: a laptop dataset built from notebookcheck.net
and idealo.it, an app for choosing a laptop from it, and the measurements of how well such an app leads people to a
good laptop. Each part lives in its own folder, with its own README (start there), dependencies and tests.

| Folder                             | What                                                                                                                                                                                                                                                                                                                                           |
| ---------------------------------- | ---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| [`Datasheets/`](Datasheets/)       | notebookcheck.net: raw snapshot of its pages with SOCKS5 proxy support and a Wayback Machine fallback, a proxy checker. The Notebook Library index and each notebook's page (specifications, reviews, scores), parsed into typed JSON Lines, and a command that downloads the pages of the notebooks the matching names.                       |
| [`Prices/`](Prices/)               | Raw HTML snapshot of idealo.it's notebook catalogue (<https://www.idealo.it/cat/3751/notebook.html>), parsers to typed JSON Lines, and the matching of its products to Notebookcheck's library, which says which Notebookcheck pages to download.                                                                                              |
| [`Laptop-Finder/`](Laptop-Finder/) | The web app: catalogue, datasheet (with the idealo products matched to it as its versions) and an LLM assistant (OpenRouter, Alibaba Model Studio, OpenCode Go or a local Ollama model) over the 638 laptops that have a Notebookcheck datasheet and an idealo price. FastAPI backend, Next.js frontend, a regression suite for the assistant. |
| [`Evaluation/`](Evaluation/)       | The measurements: simulated users with a persona choose a laptop with Laptop Finder's assistant or with a plain LLM, and a hand-written oracle (a filter or particular models) judges the laptop they end up with.                                                                                                                             |

## How the parts fit

```
Datasheets ──(parsed/*.jsonl)──┐
                               ├──> Laptop-Finder ──(laptopfinder library)──> Evaluation
Prices ──(matches, products)───┘
   └── reads Datasheets' library to match idealo products to Notebookcheck pages
```

The parts meet at files, never at imports, except Evaluation, which depends on Laptop-Finder's backend library
(`laptopfinder`, a path dependency in `Evaluation/pyproject.toml`). Laptop-Finder builds its dataset offline from
Datasheets and Prices (`uv run python -m laptopfinder.build`); a new build reaches the app when its backend restarts.
`Prices/` reuses the scraper and parsers of the smartphone project's `Prices/` (same site, same page markup); what
differs is the category, the product description (a labelled list of notebook specs) and the sponsored tile some
listings carry.

## Working on it

- Python parts are managed with [uv](https://docs.astral.sh/uv/): `uv sync` in a part's folder (Laptop-Finder: in
  `src/backend`) creates its `.venv`, `uv run` uses it. Datasheets and Prices need Python 3.10+, Laptop-Finder and
  Evaluation 3.12+; both pin 3.15 in `.python-version`. Laptop-Finder's frontend needs Node 20.12+.
- Every part has the same checks: black (line length 100 in Datasheets and Prices, 120 in the others), pylint, and
  pytest with coverage that fails below 90% (`uv run pytest --cov`). Laptop-Finder's frontend: `npm run check`. Each
  README has the exact commands.
- Downloaded and generated data stays out of git and is kept in an S3 bucket with rclone, under
  `notebookcheck-datasheets/`, in the same folders as here (`Datasheets/data`, `Prices/data`, `Laptop-Finder/data`,
  `Evaluation/runs`): see each part's README for its `rclone sync` command.
- One `.gitignore`, at the root, for the whole repository: a section for what every part shares, then one per part.

## Status (2026-12-04)

Datasheets, Prices and Laptop-Finder are done. Evaluation has 16 scenarios (`Evaluation/scenarios/scenarios.yaml`),
graded by filters with a model list where it matters, and three arms (the assistant, a plain LLM with Laptop Finder's
curated knowledge, and a plain LLM with nothing). The first full run is done, on the smartphone project's setup
(OpenCode models, Muse Spark 1.3 Contributor as simulated user and reader, one trial plus one `--resume`): Hy4 flash,
DeepSeek V4.1 Flash, GLM-5.3-Flash, GPT-6 Luna and Haiku 5.5. Muse Spark 1.3 was left out as a model under test (its
first harness turn always exceeded the 90-second limit) and MiMo V2.6 Flash too (14 of 16 harness dialogues failed).
The runs are on S3 (`Evaluation/runs`); the files to analyse are `<model>.rematched.jsonl`, rescored with the final
name matcher (the tables are in `Evaluation/runs/results-all-models.xlsx`). The results are written up in `Evaluation/RESULTS.md`: the harness wins with every model (mean 0.68
against 0.10 curated and 0.19 bare). Beam Contributor, released afterwards, was run too, on the laptops and on the phones
(its files are in the phone repository's `Evaluation/runs/`), and is reported there apart from the five. No more models are planned for now.

# Web and Data Science - Final Project

Made for the Web & Data Science course, Politecnico di Milano, A.Y. 2026/2027.

Two product-finder projects in one monorepo, built the same way: a dataset scraped from the web, an app for
choosing from it, and the measurements of how well such an app leads people to a good choice. Each half lives in
its own folder, with its own README (start there), dependencies and tests. `Deploy/` runs both apps together, behind
one login.

| Folder                 | What                                                                                                                                                |
| ---------------------- | --------------------------------------------------------------------------------------------------------------------------------------------------- |
| [`Phones/`](Phones/)   | A phone dataset built from GSMArena and idealo.it, the Phone-Finder web app (FastAPI backend, Next.js frontend, LLM assistant), and its evaluation. |
| [`Laptops/`](Laptops/) | A laptop dataset built from notebookcheck.net and idealo.it, the Laptop-Finder web app (same shape, same stack), and its evaluation.                |
| [`Deploy/`](Deploy/)   | Both Finder apps in containers behind Caddy (HTTPS) and a small login portal: Tech Finder, the two apps on their own subdomains.                    |

## How the parts fit

```
Phones/                          Laptops/
  Datasheets ─┐                    Datasheets ─┐
              ├──> Phone-Finder ─┐             ├──> Laptop-Finder ─┐
  Prices ─────┘                  │ Prices ─────┘                   │
                                 └────────────────┬────────────────┘
                                                  ▼
                                               Deploy/
```

The two halves are counterparts, not dependencies: they never import from each other. Each half's parts meet at
files (parsed JSON Lines the Finder apps read), except each Evaluation, which depends on its half's Finder backend
library (a path dependency in its `pyproject.toml`). Laptops' `Prices/` reuses the smartphone project's scraper
and parsers (same site, same page markup); what differs is the category and the product description. `Deploy/`
builds its images from the two Finder apps as they are in the repository, and gives them the finished datasets.

## Working on it

- Python parts are managed with [uv](https://docs.astral.sh/uv/): `uv sync` in a part's folder (the Finders: in
  `src/backend`; the portal: in `Deploy/build/portal`) creates its `.venv`, `uv run` uses it. Every part needs
  Python 3.15+ (the Finders, the Evaluations and the portal also pin it in `.python-version`). The frontends need
  Node 20.12+.
- Every part has the same checks: black (line length 100 in the Datasheets and Prices parts, 120 in the others),
  pylint, and pytest with coverage that fails below 90% (`uv run pytest --cov`). Each Finder frontend: `npm run check`.
  Each README has the exact commands.
- CI ([`Tests`](.github/workflows/tests.yml)) runs every subproject's suite on push and pull request to `main`:
  pytest for the nine Python parts, vitest for the two frontends, each in its own job.
- Downloaded and generated data stays out of git; keep a copy wherever you need it (see each part's README for where its data lives).
- One `.gitignore` at the repository root covers the whole repo: a section for what every part shares, then one per
  part, for laptops and for phones. `Deploy/` keeps its own, for the settings and datasets it must never commit.

## Status

Both halves are done: datasets, Prices snapshots, Finder apps with their regression suites, and Evaluations with
scenarios, oracles and runners. `Deploy/` runs them together, tested on one machine. `main` is green.

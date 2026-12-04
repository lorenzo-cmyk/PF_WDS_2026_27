"""python -m phonefinder.regression run|list ..."""

from __future__ import annotations

import argparse
import asyncio
import datetime as dt
import logging
import os
import sys
from pathlib import Path

os.environ.setdefault("PYDANTIC_AI_NO_BANNER", "1")


def _store(data_dir: str | None):
    from .. import catalogue as C
    from ..config import AMAZON_DIR, DATA_DIR, PRICES_DIR, missing_dataset, missing_prices
    from ..store import DuckStore

    d = Path(data_dir) if data_dir else DATA_DIR
    if missing_dataset(d):
        sys.exit(f"no dataset in {d}")
    if missing_prices(PRICES_DIR):
        sys.exit(f"no idealo prices in {PRICES_DIR}")
    return DuckStore(C.load(d, PRICES_DIR, AMAZON_DIR), d)


def main() -> None:
    from .. import config

    ap = argparse.ArgumentParser(prog="python -m phonefinder.regression", description=__doc__)
    sub = ap.add_subparsers(dest="cmd", required=True)
    run = sub.add_parser("run", help="run scenarios on one or more models")
    run.add_argument(
        "-m",
        "--models",
        required=True,
        help="comma-separated model names on PHONE_FINDER_PROVIDER (OpenRouter ids by default); "
        "'test' = offline stand-in",
    )
    run.add_argument("-s", "--scenarios", help="a scenario .yaml file or folder (default: the built-in ones)")
    run.add_argument("--only", help="comma-separated scenario ids")
    run.add_argument("-n", type=int, default=1, help="repetitions per scenario and model")
    run.add_argument("-j", "--concurrency", type=int, default=4)
    run.add_argument("-o", "--out", help="folder for the JSON traces (default: runs/<timestamp>)")
    run.add_argument("--data-dir")
    sub.add_parser("list", help="list the built-in scenarios")
    a = ap.parse_args()
    # The command line is the entrypoint: warnings and the per-scenario lines go to stderr, next to the progress.
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")

    from .runner import load_scenarios, run_matrix, stale_scenarios, summarize

    if a.cmd == "list":
        for sc in load_scenarios():
            print(f"{sc.id:28} {sc.description}")
        return
    scenarios = load_scenarios(a.scenarios, a.only.split(",") if a.only else None)
    models = [m.strip() for m in a.models.split(",") if m.strip()]
    if not scenarios:
        sys.exit("no scenarios")
    store = _store(a.data_dir)
    if stale := stale_scenarios(scenarios, store):
        sys.exit("scenarios out of date with the dataset:\n  " + "\n  ".join(stale))
    make = None
    if "test" in models:
        from pydantic_ai.models.test import TestModel

        from ..agent import Assistant

        def offline(m: str) -> Assistant:
            return Assistant(store, TestModel(), model_name=m) if m == "test" else Assistant(store, model_name=m)

        make = offline

    elif config.PROVIDER == "openrouter" and not os.environ.get("OPENROUTER_API_KEY"):
        sys.exit("OPENROUTER_API_KEY is not set (put it in Phone-Finder/.env or the environment)")
    elif config.PROVIDER == "alibaba" and not config.alibaba_api_key():
        sys.exit("ALIBABA_API_KEY is not set (put it in .env or the environment)")
    elif config.PROVIDER == "opencode" and not config.opencode_api_key():
        sys.exit("OPENCODE_API_KEY is not set (put it in .env or the environment)")
    out = Path(a.out) if a.out else Path("runs") / dt.datetime.now().strftime("%Y%m%d-%H%M%S")
    out.mkdir(parents=True, exist_ok=True)
    done = []

    def progress(r):
        done.append(r)
        print(
            f"[{len(done)}/{len(scenarios) * len(models) * a.n}] {r.model} {r.scenario}#{r.repeat} "
            f"{'ok' if r.passed else 'FAIL'} {r.seconds:.1f}s",
            file=sys.stderr,
        )

    runs = asyncio.run(run_matrix(store, models, scenarios, a.n, a.concurrency, out, make, progress))
    print(summarize(runs))
    print(f"\ntraces: {out}")


if __name__ == "__main__":
    main()

"""uv run python -m src.decision <command>

profiles  generate hidden profiles (seeded) and write them, with a sidecar of what they were made from
show      the first profiles and the oracle's top phones for each, with their scores
run       the arms with no LLM (filters at several N, random) on a profile file: judged choices and a summary
"""

from __future__ import annotations

import argparse
import asyncio
import datetime as dt
import json
import random
import sys
import traceback
from dataclasses import asdict
from pathlib import Path

from . import arms, probe, profiles, report, simuser, verbal
from .attributes import Scorer, slug
from .oracle import Oracle

ROOT = Path(__file__).resolve().parents[2]  # Evaluation/
RUNS = ROOT / "runs"
SIMULATOR = "anthropic/claude-opus-5.5"  # the simulated user's model by default (OpenRouter id)
EXTRACTOR = "anthropic/claude-sonnet-5.5"  # the probe's extractor: one fixed model for every simulator


def load_catalogue():
    from phonefinder import catalogue, config
    from phonefinder.prices import latest_snapshot

    config.require_dataset()
    cat = catalogue.load(config.DATA_DIR, config.PRICES_DIR)
    snap = latest_snapshot(config.PRICES_DIR)
    meta = {"phones": len(cat.phones), "prices_snapshot": snap.name if snap else None, "data_dir": str(config.DATA_DIR)}
    return cat, meta


def cmd_profiles(a) -> None:
    cat, meta = load_catalogue()
    ps = profiles.generate(cat.phones, a.n, a.seed, a.min_feasible)
    profiles.save(ps, a.out)
    side = {"seed": a.seed, "n": a.n, "created": dt.date.today().isoformat(), "catalogue": meta}
    a.out.with_suffix(".meta.json").write_text(json.dumps(side, indent=2) + "\n", encoding="utf-8")
    print(f"{len(ps)} profiles -> {a.out}")


def cmd_show(a) -> None:
    cat, _ = load_catalogue()
    scorer = Scorer(cat.phones)
    for p in profiles.load(a.profiles)[: a.first]:
        o = Oracle(p, cat.phones, scorer)
        print(json.dumps(p.to_dict(), ensure_ascii=False))
        print(f"  feasible {len(o.feasible)}, optimal set {len(o.optimal)}")
        for it in o.ranking[: a.top]:
            s = slug(it)
            sc = ", ".join(f"{k} {v:.2f}" for k, v in o.scores(it.facts).items())
            f = it.facts
            facts = f"€{f['price']:.0f}, {f['battery']} mAh, {f['weight']} g, {f['screen']}\""
            print(f"  #{o.rank(s):<3} {it.rec['name']:<34} u={o.utility(s):.3f}  [{sc}]  {facts}")
        print()


def cmd_run(a) -> None:
    cat, meta = load_catalogue()
    scorer = Scorer(cat.phones)
    ps = profiles.load(a.profiles)
    rng = random.Random(a.seed)
    records, feasible, optimal, best_brands = [], [], [], []
    for p in ps:
        o = Oracle(p, cat.phones, scorer)
        feasible.append(len(o.feasible))
        optimal.append(len(o.optimal))
        best_brands.append(o.by_slug[o.best].facts["brand"])
        shown = [arms.random_arm(o, rng)] + [arms.filters_arm(cat, p, n) for n in a.n_seen]
        for sh in shown:
            out = o.judge(o.choose(sh.shown))
            records.append({"arm": sh.arm, "profile": p.id, "family": p.family, "shown": sh.shown, **asdict(out)})
    a.out.parent.mkdir(parents=True, exist_ok=True)
    with open(a.out, "w", encoding="utf-8") as f:
        for r in records:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
    print(f"{len(ps)} profiles, catalogue of {meta['phones']} phones (prices {meta['prices_snapshot']}) -> {a.out}\n")
    print(report.oracle_stats(feasible, optimal, best_brands, [ph.facts["brand"] for ph in cat.phones]))
    print()
    print(report.table(report.COLUMNS, report.summary_rows(records)))
    print()
    all_rows = [{**r, "family": "all"} for r in records]
    print(report.table(report.COLUMNS, report.summary_rows(all_rows)))


def cmd_persona(a) -> None:
    for p in profiles.load(a.profiles)[: a.first]:
        print(f"== {p.id} ({p.family}, vagueness {p.vagueness})")
        print(simuser.instructions(p))
        print(f"Opening: {verbal.opening(p)}")
        print()


def make_model(name: str):
    """A model by its OpenRouter id, with Phone Finder's settings (key from its .env, provider policy)."""
    from phonefinder.agent import make_model as pf_make_model

    return pf_make_model(name)


def cmd_probe(a) -> None:
    ps = profiles.load(a.profiles)[: a.first]
    records = asyncio.run(_probe_all(a, ps))
    a.out.parent.mkdir(parents=True, exist_ok=True)
    with open(a.out, "w", encoding="utf-8") as f:
        for r in records:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
    errors = [r for r in records if r.get("error")]
    print(f"{len(records)} interviews ({len(errors)} failed) -> {a.out}\n")
    for r in errors[:5]:
        print(f"  {r['simulator']} {r['profile']}: {r['error'][:300]}")
    print(report.table(report.PROBE_COLUMNS, report.probe_rows(records)))
    for m in a.models:
        done = [r for r in records if r["simulator"] == m and not r.get("error")]
        cost = [r[k]["cost"] for r in done for k in ("simulator_usage", "extractor_usage") if r[k]["cost"] is not None]
        sim_cost = sum(r["simulator_usage"]["cost"] or 0 for r in done)
        print(
            f"{m}: simulator ${sim_cost:.4f}, with extraction ${sum(cost):.4f}" if cost else f"{m}: cost not reported"
        )


async def _probe_all(a, ps) -> list[dict]:
    """Every (simulator, profile) interview on one event loop, at most `a.jobs` at a time."""
    gate = asyncio.Semaphore(a.jobs)

    async def one(m, p):
        async with gate:
            try:
                res = await probe.run_probe(p, make_model(m), make_model(a.extractor))
                return {"simulator": m, "extractor": a.extractor, **res}
            except Exception as e:  # pylint: disable=broad-exception-caught  # a failed interview is a result, logged
                return {
                    "simulator": m,
                    "profile": p.id,
                    "vagueness": p.vagueness,
                    "error": f"{type(e).__name__}: {e}",
                    "trace": traceback.format_exc(),
                }

    return list(await asyncio.gather(*(one(m, p) for m in a.models for p in ps)))


def parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(prog="python -m src.decision", description=__doc__.split("\n", 2)[2])
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("profiles", help="generate hidden profiles")
    s.add_argument("-n", type=int, default=300)
    s.add_argument("--seed", type=int, default=1)
    s.add_argument("--min-feasible", type=int, default=profiles.MIN_FEASIBLE)
    s.add_argument("-o", "--out", type=Path, default=RUNS / "profiles.jsonl")
    s.set_defaults(fn=cmd_profiles)
    s = sub.add_parser("show", help="profiles and the oracle's top phones")
    s.add_argument("-p", "--profiles", type=Path, default=RUNS / "profiles.jsonl")
    s.add_argument("--first", type=int, default=3)
    s.add_argument("--top", type=int, default=5)
    s.set_defaults(fn=cmd_show)
    s = sub.add_parser("run", help="the arms with no LLM, judged")
    s.add_argument("-p", "--profiles", type=Path, default=RUNS / "profiles.jsonl")
    s.add_argument("-N", "--n-seen", type=lambda v: [int(x) for x in v.split(",")], default=[1, 3, 5, 10, 24])
    s.add_argument("--seed", type=int, default=1)
    s.add_argument("-o", "--out", type=Path, default=RUNS / "no-llm.jsonl")
    s.set_defaults(fn=cmd_run)
    s = sub.add_parser("persona", help="the simulated user's instructions and opening")
    s.add_argument("-p", "--profiles", type=Path, default=RUNS / "profiles.jsonl")
    s.add_argument("--first", type=int, default=3)
    s.set_defaults(fn=cmd_persona)
    s = sub.add_parser("probe", help="interview simulated users and judge their fidelity")
    s.add_argument("-p", "--profiles", type=Path, default=RUNS / "profiles.jsonl")
    s.add_argument("-m", "--models", type=lambda v: v.split(","), default=[SIMULATOR])
    s.add_argument("--extractor", default=EXTRACTOR)
    s.add_argument("--first", type=int, default=12)
    s.add_argument("-j", "--jobs", type=int, default=3)
    s.add_argument("-o", "--out", type=Path, default=RUNS / "probe.jsonl")
    s.set_defaults(fn=cmd_probe)
    return ap


def main(argv: list[str] | None = None) -> int:
    a = parser().parse_args(argv)
    a.fn(a)
    return 0


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())

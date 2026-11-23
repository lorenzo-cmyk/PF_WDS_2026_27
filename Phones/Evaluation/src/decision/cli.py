"""uv run python -m src.decision <command>

profiles  generate hidden profiles (seeded) and write them, with a sidecar of what they were made from
show      the first profiles and the oracle's top phones for each, with their scores
run       the arms with no LLM (filters at several N, random) on a profile file: judged choices and a summary
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import random
import sys
from dataclasses import asdict
from pathlib import Path

from . import arms, profiles, report
from .attributes import Scorer, slug
from .oracle import Oracle

ROOT = Path(__file__).resolve().parents[2]  # Evaluation/
RUNS = ROOT / "runs"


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
    return ap


def main(argv: list[str] | None = None) -> int:
    a = parser().parse_args(argv)
    a.fn(a)
    return 0


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())

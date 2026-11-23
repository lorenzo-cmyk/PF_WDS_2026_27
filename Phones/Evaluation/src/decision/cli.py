"""uv run python -m src.decision <command>

profiles  generate hidden profiles (seeded) and write them, with a sidecar of what they were made from
show      the first profiles and the oracle's top phones for each, with their scores
run       the arms with no LLM (filters at several N, random) on a profile file: judged choices and a summary
persona   the first profiles as the simulated user gets them: its instructions and its opening message
probe     interview simulated users (one or more models) and judge what they say against their profiles
converse  simulated users talk to interfaces (Phone Finder's assistant, a bare LLM, an LLM with the catalogue in
          its prompt) on one or more models; the phones shown, judged
compare   summaries and paired tests (McNemar, Wilcoxon) over result files
rejudge   saved dialogues judged again by the current rules (shown phones, name matcher, oracle)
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

from . import arms, dialogue, probe, profiles, report, simuser, verbal
from .attributes import Scorer, slug
from .oracle import Oracle

ROOT = Path(__file__).resolve().parents[2]  # Evaluation/
RUNS = ROOT / "runs"
PROFILES = ROOT / "profiles" / "v1.jsonl"  # frozen: the profiles the paper's runs use
SIMULATOR = "anthropic/claude-opus-5.5"  # the simulated user's model by default (OpenRouter id)
EXTRACTOR = "anthropic/claude-sonnet-5.5"  # the probe's extractor: one fixed model for every simulator
MENTION_EXTRACTOR = "anthropic/claude-haiku-5.5"  # lists the phones a bare or context LLM's reply names


def select(a) -> list:
    """The profiles a command runs on: the stratified choice when asked for, else the first ones."""
    ps = profiles.load(a.profiles)
    if getattr(a, "stratified", None):
        return profiles.stratified(ps, a.stratified)
    first = getattr(a, "first", None)
    return ps[:first] if first else ps


def git_version() -> str | None:
    import subprocess

    try:
        out = subprocess.run(
            ["git", "-C", str(ROOT), "describe", "--always", "--dirty"],
            capture_output=True,
            text=True,
            check=True,
            timeout=10,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    return out.stdout.strip() or None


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
    for p in select(a):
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
    ps = select(a)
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
    for p in select(a):
        print(f"== {p.id} ({p.family}, vagueness {p.vagueness})")
        print(simuser.instructions(p))
        print(f"Opening: {verbal.opening(p)}")
        print()


def make_model(name: str):
    """A model by its OpenRouter id, with Phone Finder's settings and retries on rate limits (see models.py)."""
    from . import models

    return models.make_model(name)


class Recorder:
    """Writes each record the moment it is done, so a run cut short keeps what it finished, and says so on stderr."""

    def __init__(self, path: Path, total: int, args=None):
        path.parent.mkdir(parents=True, exist_ok=True)
        self.path, self.total, self.done = path, total, 0
        path.write_text("", encoding="utf-8")
        meta = {
            "started": dt.datetime.now().isoformat(timespec="seconds"),
            "code": git_version(),
            "command": sys.argv[1:],
            "args": {k: str(v) for k, v in vars(args).items() if k != "fn"} if args is not None else {},
        }
        path.with_suffix(".meta.json").write_text(json.dumps(meta, indent=2) + "\n", encoding="utf-8")

    def add(self, record: dict, label: str) -> dict:
        with open(self.path, "a", encoding="utf-8") as f:
            f.write(json.dumps(record, ensure_ascii=False, default=str) + "\n")
        self.done += 1
        print(f"[{self.done}/{self.total}] {label}", file=sys.stderr, flush=True)
        return record


def cmd_probe(a) -> None:
    ps = select(a)
    records = asyncio.run(_probe_all(a, ps))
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
    rec = Recorder(a.out, len(a.models) * len(ps), a)

    async def one(m, p):
        async with gate:
            try:
                res = await probe.run_probe(p, make_model(m), make_model(a.extractor))
                r = {"simulator": m, "extractor": a.extractor, **res}
            except Exception as e:  # pylint: disable=broad-exception-caught  # a failed interview is a result, logged
                r = {
                    "simulator": m,
                    "profile": p.id,
                    "vagueness": p.vagueness,
                    "error": f"{type(e).__name__}: {e}",
                    "trace": traceback.format_exc(),
                }
            return rec.add(r, f"{m} {p.id}" + (" failed" if r.get("error") else ""))

    return list(await asyncio.gather(*(one(m, p) for m in a.models for p in ps)))


def load_store(cat, meta):
    from phonefinder.store import DuckStore

    return DuckStore(cat, Path(meta["data_dir"]))


KINDS = ("assistant", "noq", "bare", "context")  # noq: the assistant unable to ask questions (the ablation)


def arm_spec(spec: str) -> tuple[str, str]:
    """'bare:openai/gpt-x' -> ('bare', 'openai/gpt-x'); a spec with no known kind is Phone Finder's assistant."""
    kind, _, rest = spec.partition(":")
    return (kind, rest) if kind in KINDS and rest else ("assistant", spec)


def load_matcher(cat, meta):
    from . import names

    return names.load(Path(meta["data_dir"]), {s: p.facts["price"] for s, p in cat.by_slug.items()})


def cmd_converse(a) -> None:
    from .assistant_arm import AssistantInterface
    from .llm_arms import LLMInterface, MentionReader

    import phonefinder.agent

    # Waits for rate limits are not the model's time: the web app's per-turn limit is lifted for the run.
    phonefinder.agent.TURN_TIMEOUT_S = a.turn_timeout
    cat, meta = load_catalogue()
    kinds = {arm_spec(s)[0] for s in a.assistants}
    store = load_store(cat, meta) if kinds & {"assistant", "noq"} else None
    matcher = load_matcher(cat, meta)  # every LLM arm's replies are read for the phones they recommend
    scorer = Scorer(cat.phones)
    ps = select(a)
    gate = asyncio.Semaphore(a.jobs)
    rec = Recorder(a.out, len(a.assistants) * len(ps), a)

    def interface(kind, model_name):
        reader = MentionReader(matcher, make_model(a.extractor))
        if kind in ("assistant", "noq"):
            return AssistantInterface(store, make_model(model_name), model_name, reader, questions=kind == "assistant")
        return LLMInterface(kind, make_model(model_name), model_name, cat, reader)

    async def one(spec, p):
        async with gate:
            kind, model_name = arm_spec(spec)
            base = {
                "arm": f"{kind}:{model_name}",
                "simulator": a.simulator,
                "family": p.family,
                "vagueness": p.vagueness,
            }
            try:
                iface = interface(kind, model_name)
                sim = simuser.SimulatedUser(p, make_model(a.simulator))
                d = await dialogue.converse(cat, iface, sim, a.max_turns)
                if getattr(iface, "extractor_usage", None) is not None:
                    base["extractor_usage"] = vars(iface.extractor_usage)
            except Exception as e:  # pylint: disable=broad-exception-caught  # a failed dialogue is a result, logged
                d = dialogue.Dialogue(p.id, base["arm"], end="error")
                base["crash"] = f"{type(e).__name__}: {e}"
            o = Oracle(p, cat.phones, scorer)
            r = dialogue.as_record(d, base) | asdict(o.judge(o.choose(d.shown)))
            return rec.add(r, f"{base['arm']} {p.id}: {d.end}, rank {r['rank']} of {r['feasible']}")

    async def go():
        return list(await asyncio.gather(*(one(m, p) for m in a.assistants for p in ps)))

    records = asyncio.run(go())
    print(f"{len(records)} dialogues with simulator {a.simulator} -> {a.out}\n")
    for r in [r for r in records if r.get("crash")][:5]:
        print(f"  {r['arm']} {r['profile']}: {r['crash'][:300]}")
    print(report.table(report.DIALOGUE_COLUMNS, report.dialogue_rows(records)))
    print()
    named = report.mention_rows(records, cat)
    if named:
        print(report.table(report.MENTION_COLUMNS, named))
        print()
    print(report.table(report.COLUMNS, report.summary_rows(records)))
    print()
    print(report.table(report.COLUMNS, report.summary_rows([{**r, "family": "all"} for r in records])))
    sim_cost = sum(r["simulator_usage"].get("cost") or 0 for r in records)
    print(f"\nsimulator ${sim_cost:.4f}")


def read_records(paths: list[Path]) -> list[dict]:
    out = []
    for path in paths:
        with open(path, encoding="utf-8") as f:
            out += [json.loads(line) for line in f if line.strip()]
    return out


def cmd_compare(a) -> None:
    """Summaries and paired tests over result files (any mix of no-LLM and dialogue runs)."""
    from . import stats

    by_id = {p.id: p for p in profiles.load(a.profiles)}
    records = [r for r in read_records(a.inputs) if r.get("profile") in by_id and "top1" in r]
    if a.arms:
        records = [r for r in records if r["arm"] in a.arms]
    for r in records:
        r.setdefault("vagueness", by_id[r["profile"]].vagueness)
        r.setdefault("family", by_id[r["profile"]].family)
    if a.common:  # only the profiles every arm ran
        arms = {r["arm"] for r in records}
        keep = set.intersection(*({r["profile"] for r in records if r["arm"] == arm} for arm in arms))
        records = [r for r in records if r["profile"] in keep]
    print(report.table(report.COLUMNS, report.summary_rows([{**r, "family": "all"} for r in records])))
    for by in a.by:
        print()
        print(report.table([*report.COLUMNS[:1], by, *report.COLUMNS[2:]], report.summary_rows(records, ("arm", by))))
    if a.baseline:
        print()
        print(report.table(stats.PAIRED_COLUMNS, stats.paired_rows(records, a.baseline)))


def cmd_rejudge(a) -> None:
    """Judge saved dialogues again with the current rules: what counts as shown, the name matcher, the oracle."""
    cat, meta = load_catalogue()
    matcher = load_matcher(cat, meta)
    scorer = Scorer(cat.phones)
    by_id = {p.id: p for p in profiles.load(a.profiles)}
    out = []
    for r in read_records([a.input]):
        if "turns" not in r or r.get("profile") not in by_id:
            out.append(r)
            continue
        shown: list[str] = []
        for t in r["turns"]:
            for ev in t.get("events", []):
                if ev.get("type") == "mentions":
                    for m in ev["named"]:
                        hit = matcher.match(m["name"])
                        m.update(where=hit.where, slugs=hit.slugs)
                    ev["items"] = [{"slug": s} for s in dict.fromkeys(s for m in ev["named"] for s in m["slugs"])]
                shown += [s for s in dialogue.shown_slugs(ev) if s not in shown]
        o = Oracle(by_id[r["profile"]], cat.phones, scorer)
        r["shown"] = shown
        r.update(asdict(o.judge(o.choose(shown))))
        out.append(r)
    a.out.parent.mkdir(parents=True, exist_ok=True)
    with open(a.out, "w", encoding="utf-8") as f:
        for r in out:
            f.write(json.dumps(r, ensure_ascii=False, default=str) + "\n")
    print(f"{len(out)} records judged again -> {a.out}")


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
    s.add_argument("-p", "--profiles", type=Path, default=PROFILES)
    s.add_argument("--first", type=int, default=3)
    s.add_argument("--top", type=int, default=5)
    s.set_defaults(fn=cmd_show)
    s = sub.add_parser("run", help="the arms with no LLM, judged")
    s.add_argument("-p", "--profiles", type=Path, default=PROFILES)
    s.add_argument("--stratified", type=int, help="this many profiles, balanced over family x vagueness")
    s.add_argument("-N", "--n-seen", type=lambda v: [int(x) for x in v.split(",")], default=[1, 3, 5, 10, 24])
    s.add_argument("--seed", type=int, default=1)
    s.add_argument("-o", "--out", type=Path, default=RUNS / "no-llm.jsonl")
    s.set_defaults(fn=cmd_run)
    s = sub.add_parser("persona", help="the simulated user's instructions and opening")
    s.add_argument("-p", "--profiles", type=Path, default=PROFILES)
    s.add_argument("--first", type=int, default=3)
    s.set_defaults(fn=cmd_persona)
    s = sub.add_parser("probe", help="interview simulated users and judge their fidelity")
    s.add_argument("-p", "--profiles", type=Path, default=PROFILES)
    s.add_argument("--stratified", type=int, help="this many profiles, balanced over family x vagueness")
    s.add_argument("-m", "--models", type=lambda v: v.split(","), default=[SIMULATOR])
    s.add_argument("--extractor", default=EXTRACTOR)
    s.add_argument("--first", type=int, default=12)
    s.add_argument("-j", "--jobs", type=int, default=3)
    s.add_argument("-o", "--out", type=Path, default=RUNS / "probe.jsonl")
    s.set_defaults(fn=cmd_probe)
    s = sub.add_parser("converse", help="simulated users talk to interfaces")
    s.add_argument("-p", "--profiles", type=Path, default=PROFILES)
    s.add_argument("--stratified", type=int, help="this many profiles, balanced over family x vagueness")
    s.add_argument(
        "-a",
        "--assistants",
        type=lambda v: v.split(","),
        required=True,
        help="arms as kind:model, kind one of assistant, noq, bare, context (no kind: assistant)",
    )
    s.add_argument("--extractor", default=MENTION_EXTRACTOR, help="lists the phones a bare or context LLM names")
    s.add_argument("-m", "--simulator", default=SIMULATOR)
    s.add_argument("--first", type=int, default=12)
    s.add_argument("--max-turns", type=int, default=dialogue.MAX_TURNS)
    s.add_argument("--turn-timeout", type=float, default=600.0, help="seconds per assistant turn (the app: 90)")
    s.add_argument("-j", "--jobs", type=int, default=3)
    s.add_argument("-o", "--out", type=Path, default=RUNS / "converse.jsonl")
    s.set_defaults(fn=cmd_converse)
    s = sub.add_parser("compare", help="summaries and paired tests over result files")
    s.add_argument("inputs", type=Path, nargs="+")
    s.add_argument("-p", "--profiles", type=Path, default=PROFILES)
    s.add_argument("--arms", type=lambda v: v.split(","), help="only these arms")
    s.add_argument("--baseline", help="the arm every other is tested against, paired by profile")
    s.add_argument("--by", type=lambda v: v.split(","), default=[], help="extra tables by family, vagueness")
    s.add_argument("--common", action="store_true", help="only the profiles every arm ran")
    s.set_defaults(fn=cmd_compare)
    s = sub.add_parser("rejudge", help="judge saved dialogues again with the current rules")
    s.add_argument("input", type=Path)
    s.add_argument("-p", "--profiles", type=Path, default=PROFILES)
    s.add_argument("-o", "--out", type=Path, required=True)
    s.set_defaults(fn=cmd_rejudge)
    return ap


def main(argv: list[str] | None = None) -> int:
    a = parser().parse_args(argv)
    a.fn(a)
    return 0


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())

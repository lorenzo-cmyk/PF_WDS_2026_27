"""uv run python -m src.decision <command>

check    load a scenario file and show, for each scenario, what the oracle accepts (no LLM): run it after writing one
run      simulated users talk to interfaces on a scenario file, and the dialogues are judged: Phone Finder's
         assistant (the harness) and a plain LLM (`bare`), on the same scenarios
compare  summaries and the paired test over result files
"""

from __future__ import annotations

import argparse
import asyncio
import datetime as dt
import json
import sys
from dataclasses import asdict
from pathlib import Path

from . import dialogue, report, simuser
from .scenario import Oracle, Scenario, ScenarioError, load as load_scenarios, slug

ROOT = Path(__file__).resolve().parents[2]  # Evaluation/
RUNS = ROOT / "runs"
SCENARIOS = ROOT / "scenarios" / "scenarios.yaml"
SIMULATOR = "anthropic/claude-opus-5.5"  # the simulated user's model by default (OpenRouter id)
# Read every reply for the phones it names: the first model's list counts, the others check it.
MENTION_EXTRACTORS = "anthropic/claude-sonnet-5.5,anthropic/claude-opus-5.5"
KINDS = ("assistant", "bare")  # with Phone Finder's harness, and without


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


def code_id() -> dict:
    """What the run measures with: the repository's version, a hash of Phone Finder's system prompt (the harness
    under test) and a hash of the simulated user's instructions (the measuring stick). Results of different versions
    are not comparable."""
    import hashlib

    from phonefinder.agent import SYSTEM_PROMPT

    return {
        "code": git_version(),
        "prompt": hashlib.sha256(SYSTEM_PROMPT.encode()).hexdigest()[:12],
        "simuser": simuser.version(),
    }


def load_catalogue():
    from phonefinder import catalogue, config
    from phonefinder.prices import latest_snapshot

    config.require_dataset()
    cat = catalogue.load(config.DATA_DIR, config.PRICES_DIR)
    snap = latest_snapshot(config.PRICES_DIR)
    meta = {"phones": len(cat.phones), "prices_snapshot": snap.name if snap else None, "data_dir": str(config.DATA_DIR)}
    return cat, meta


def load_matcher(cat, meta):
    from . import names

    return names.load(Path(meta["data_dir"]), {s: p.facts["price"] for s, p in cat.by_slug.items()})


def load_store(cat, meta):
    from phonefinder.store import DuckStore

    return DuckStore(cat, Path(meta["data_dir"]))


def make_model(name: str):
    from . import models

    return models.make_model(name)


def select(a) -> list[Scenario]:
    """The scenarios a command runs on: the file's, or those named with `--only`."""
    try:
        scenarios = load_scenarios(a.scenarios)
    except (ScenarioError, OSError) as e:
        raise SystemExit(str(e)) from None
    if a.only:
        missing = set(a.only) - {s.id for s in scenarios}
        if missing:
            raise SystemExit(f"no such scenario: {', '.join(sorted(missing))}")
        scenarios = [s for s in scenarios if s.id in a.only]
    return scenarios


def oracles(cat, scenarios: list[Scenario]) -> dict[str, Oracle]:
    try:
        return {s.id: Oracle(s.target, cat.phones) for s in scenarios}
    except ScenarioError as e:
        raise SystemExit(str(e)) from None


# ------------------------------------------------------------------------------------------------------- check


def cmd_check(a) -> None:
    cat, _ = load_catalogue()
    scenarios = select(a)
    found = oracles(cat, scenarios)
    for s in scenarios:
        o = found[s.id]
        print(f"{s.id}: {s.persona.splitlines()[0][:100]}")
        print(f"  target {json.dumps(s.target.to_dict(), ensure_ascii=False)}")
        names = [cat.by_slug[x].rec["name"] for x in (slug(it) for it in o.accepted)]
        print(
            f"  {len(names)} phones accepted"
            + (": " + ", ".join(names[: a.top]) if names else " (none: fix the target)")
        )
        if s.target.best_by:
            best = ", ".join(cat.by_slug[x].rec["name"] for x in o.best)
            print(f"  best by {s.target.best_by}: {best}")


# --------------------------------------------------------------------------------------------------------- run


def arm_spec(spec: str) -> tuple[str, str]:
    """'bare:openai/gpt-x' -> ('bare', 'openai/gpt-x'); a spec with no kind is Phone Finder's assistant."""
    kind, _, rest = spec.partition(":")
    return (kind, rest) if kind in KINDS and rest else ("assistant", spec)


def arm_name(spec: str) -> str:
    kind, model_name = arm_spec(spec)
    return f"{kind}:{model_name}"


def failed(r: dict) -> bool:
    """A dialogue that ended in an error (the interface failed, or the run crashed): not a result to judge, but one
    to run again (`--resume`) and to leave out of `compare`."""
    return r.get("end") == "error"


def read_records(paths: list[Path]) -> list[dict]:
    out = []
    for path in paths:
        with open(path, encoding="utf-8") as f:
            out += [json.loads(line) for line in f if line.strip()]
    return out


def _write_records(path: Path, records: list[dict]) -> None:
    with open(path, "w", encoding="utf-8") as f:
        f.writelines(json.dumps(r, ensure_ascii=False, default=str) + "\n" for r in records)


class Recorder:
    """Writes each record the moment it is done, so a run cut short keeps what it finished, and says so on stderr.

    With `resume`, an existing file is kept: `skip` holds the keys of the records that succeeded, for the command to
    skip, and the records that failed move to `<name>.retried.jsonl` (what they cost stays on record) so they run
    again. The sidecar `.meta.json` lists every start."""

    def __init__(self, path: Path, args, harness: dict, *, resume: bool = False, force: bool = False):
        path.parent.mkdir(parents=True, exist_ok=True)
        self.path, self.total, self.done = path, 0, 0
        self.skip: set = set()
        start = {
            "started": dt.datetime.now().isoformat(timespec="seconds"),
            "code": git_version(),
            "harness": harness,
            "command": sys.argv[1:],
            "args": {k: str(v) for k, v in vars(args).items() if k != "fn"},
        }
        meta_path = path.with_suffix(".meta.json")
        if resume and path.exists():
            kept, retried = [], []
            for r in read_records([path]):
                (retried if failed(r) else kept).append(r)
            if retried:
                with open(path.with_suffix(".retried.jsonl"), "a", encoding="utf-8") as f:
                    f.writelines(json.dumps(r, ensure_ascii=False, default=str) + "\n" for r in retried)
            _write_records(path, kept)
            self.skip = {(r["arm"], r["simulator"], r["scenario"], r.get("repeat", 0)) for r in kept}
            meta = json.loads(meta_path.read_text(encoding="utf-8")) if meta_path.exists() else {}
            if meta.get("harness") and meta["harness"] != harness and not force:
                raise SystemExit(
                    f"{path} was started with another harness {meta['harness']}, this one is {harness}: "
                    "start a new file (or --force-code to resume anyway)"
                )
            meta.setdefault("resumed", []).append({**start, "kept": len(kept), "retried": len(retried)})
            print(f"resuming {path}: {len(kept)} kept, {len(retried)} failed ones to run again", file=sys.stderr)
        else:
            path.write_text("", encoding="utf-8")
            meta = start
        meta_path.write_text(json.dumps(meta, indent=2) + "\n", encoding="utf-8")

    def add(self, record: dict, label: str) -> dict:
        with open(self.path, "a", encoding="utf-8") as f:
            f.write(json.dumps(record, ensure_ascii=False, default=str) + "\n")
        self.done += 1
        print(f"[{self.done}/{self.total}] {label}", file=sys.stderr, flush=True)
        return record


def judge(o: Oracle, d: dialogue.Dialogue, base: dict) -> dict:
    """The record of a dialogue: what happened, then how the phone the user buys fares. A phone the catalogue does
    not hold is a wrong choice (`unavailable`), not a missing one. `shown_right` says whether a right phone was
    among those shown at all (the choice may still be another)."""
    outcome = asdict(o.judge(d.pick))
    outcome["choice"] = outcome.pop("slug")
    if d.pick_unavailable:
        outcome["choice"], outcome["violations"] = d.pick_unavailable, ["unavailable"]
    shown_best = o.choose(d.shown)
    return (
        dialogue.as_record(d, base)
        | outcome
        | {"ranked": bool(o.target.best_by), "shown_right": o.judge(shown_best).correct, "shown_best": shown_best}
    )


def cmd_run(a) -> None:
    from .assistant_arm import AssistantInterface
    from .llm_arms import LLMInterface, MentionReader

    import phonefinder.agent

    # Waits for rate limits are not the model's time: the web app's per-turn limit is lifted for the run.
    phonefinder.agent.TURN_TIMEOUT_S = a.turn_timeout
    cat, meta = load_catalogue()
    scenarios = select(a)
    found = oracles(cat, scenarios)
    empty = [sid for sid, o in found.items() if o.empty]
    if empty:
        raise SystemExit(f"no phone is right for {', '.join(empty)}: fix the target (see `check`) before running")
    kinds = {arm_spec(s)[0] for s in a.arms}
    store = load_store(cat, meta) if "assistant" in kinds else None
    matcher = load_matcher(cat, meta)  # every arm's replies are read for the phones they recommend
    gate = asyncio.Semaphore(a.jobs)
    harness = code_id()
    rec = Recorder(a.out, a, harness, resume=a.resume, force=a.force_code)
    todo = [
        (s, sc, n)
        for s in a.arms
        for sc in scenarios
        for n in range(a.repeats)
        if (arm_name(s), a.simulator, sc.id, n) not in rec.skip
    ]
    rec.total = len(todo)

    def interface(kind, model_name):
        reader = MentionReader(matcher, *(make_model(m) for m in a.extractor))
        if kind == "assistant":
            return AssistantInterface(store, make_model(model_name), model_name, reader)
        return LLMInterface(make_model(model_name), model_name, reader)

    async def one(spec, sc, n):
        async with gate:
            kind, model_name = arm_spec(spec)
            base = {
                "arm": arm_name(spec),
                "simulator": a.simulator,
                "repeat": n,
                "tests": sc.tests,
                "style": sc.style,
                **harness,
            }
            try:
                iface = interface(kind, model_name)
                sim = simuser.SimulatedUser(sc, make_model(a.simulator))
                d = await dialogue.converse(cat, iface, sim, a.max_turns)
                if getattr(iface, "extractor_usage", None) is not None:
                    base["extractor_usage"] = vars(iface.extractor_usage)
            except Exception as e:  # pylint: disable=broad-exception-caught  # a failed dialogue is a result, logged
                d = dialogue.Dialogue(sc.id, base["arm"], end="error")
                base["crash"] = f"{type(e).__name__}: {e}"
            r = judge(found[sc.id], d, base)
            label = f"{base['arm']} {sc.id}#{n}: {d.end}, {'right' if r['correct'] else 'wrong'} phone"
            return rec.add(r, label)

    async def go():
        await asyncio.gather(*(one(s, sc, n) for s, sc, n in todo))

    asyncio.run(go())
    records = read_records([a.out])  # with --resume, the earlier ones too
    print(f"{len(records)} dialogues with simulator {a.simulator} ({len(todo)} run now) -> {a.out}\n")
    for r in [r for r in records if r.get("crash")][:5]:
        print(f"  {r['arm']} {r['scenario']}: {r['crash'][:300]}")
    print(report.table(report.COLUMNS, report.summary_rows(records)))
    named = report.mention_rows(records)
    if named:
        print()
        print(report.table(report.MENTION_COLUMNS, named))
    sim_cost = sum(r["simulator_usage"].get("cost") or 0 for r in records)
    print(f"\nsimulator ${sim_cost:.4f}")


# ----------------------------------------------------------------------------------------------------- compare


def short_model(name: str) -> str:
    """'anthropic/claude-opus-5.5' -> 'claude-opus-5.5'."""
    return name.rsplit("/", 1)[-1]


def comparable(a) -> list[dict]:
    """The judged records of `a.inputs`, checked for what would bias a comparison:

    - dialogues that ended in an error are left out (`--keep-errors` keeps them) and counted on stderr;
    - an arm run with more than one simulated user becomes one arm per simulator (`arm@simulator`);
    - records of different harness versions (the repository's, or Phone Finder's system prompt) are refused, and so
      are records of different simulated users (its instructions) (`--mixed-code` allows them);
    - the same arm, scenario and repeat twice is refused."""
    records = [r for r in read_records(a.inputs) if "correct" in r]
    errored = [r for r in records if failed(r)]
    if errored and not a.keep_errors:
        records = [r for r in records if not failed(r)]
        print(f"left out {len(errored)} dialogues that ended in an error; --keep-errors keeps them", file=sys.stderr)
    versions = {(r.get("code"), r.get("prompt")) for r in records if r["arm"].startswith("assistant")}
    if len(versions) > 1 and not a.mixed_code:
        shown = "; ".join(f"code {c}, prompt {p}" for c, p in sorted(versions, key=str))
        raise SystemExit(f"the records come from different harness versions ({shown}): --mixed-code compares anyway")
    users = {r.get("simuser") for r in records}
    if len(users) > 1 and not a.mixed_code:
        shown = ", ".join(sorted(map(str, users)))
        raise SystemExit(
            f"the records come from different simulated users ({shown}; None: a run before it was recorded): "
            "--mixed-code compares anyway"
        )
    sims: dict[str, set] = {}
    for r in records:
        sims.setdefault(r["arm"], set()).add(r.get("simulator"))
    for r in records:
        if len(sims[r["arm"]]) > 1:
            r["arm"] = f"{r['arm']}@{short_model(r.get('simulator') or 'none')}"
    seen: set = set()
    for r in records:
        k = (r["arm"], r["scenario"], r.get("repeat", 0))
        if k in seen:
            raise SystemExit(f"{r['arm']} on {r['scenario']} (repeat {k[2]}) appears twice: pass each run once")
        seen.add(k)
    return records


def cmd_compare(a) -> None:
    records = comparable(a)
    arms = sorted({r["arm"] for r in records})
    if a.common and arms:  # only the scenarios every arm ran
        keep = set.intersection(
            *({(r["scenario"], r.get("repeat", 0)) for r in records if r["arm"] == m} for m in arms)
        )
        records = [r for r in records if (r["scenario"], r.get("repeat", 0)) in keep]
    print(report.table(report.COLUMNS, report.summary_rows(records)))
    if a.by_tests:
        for tag in sorted({r.get("tests") or "-" for r in records}):
            print(f"\ntests: {tag}")
            part = [r for r in records if (r.get("tests") or "-") == tag]
            print(report.table(report.COLUMNS, report.summary_rows(part)))
    if a.baseline:
        if a.baseline not in arms:
            raise SystemExit(f"no arm {a.baseline!r}; the arms are: {', '.join(arms)}")
        print()
        print(report.table(report.PAIRED_COLUMNS, report.paired_rows(records, a.baseline)))


def parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(prog="python -m src.decision", description=__doc__.split("\n", 2)[2])
    sub = ap.add_subparsers(dest="cmd", required=True)

    def common(s):
        s.add_argument("-s", "--scenarios", type=Path, default=SCENARIOS)
        s.add_argument("--only", type=lambda v: v.split(","), help="only these scenario ids")

    s = sub.add_parser("check", help="what the oracle accepts for each scenario")
    common(s)
    s.add_argument("--top", type=int, default=8, help="how many accepted phones to list")
    s.set_defaults(fn=cmd_check)
    s = sub.add_parser("run", help="simulated users talk to interfaces; the dialogues are judged")
    common(s)
    s.add_argument(
        "-a",
        "--arms",
        type=lambda v: v.split(","),
        required=True,
        help="kind:model, kind assistant (Phone Finder's harness, the default) or bare (a plain LLM)",
    )
    s.add_argument(
        "--extractor",
        type=lambda v: v.split(","),
        default=MENTION_EXTRACTORS.split(","),
        help="models that list the phones a reply names: the first one's list counts, the others check it",
    )
    s.add_argument("-r", "--repeats", type=int, default=1, help="dialogues per scenario and arm")
    s.add_argument("-m", "--simulator", default=SIMULATOR)
    s.add_argument("--max-turns", type=int, default=dialogue.MAX_TURNS)
    s.add_argument("--turn-timeout", type=float, default=600.0, help="seconds per assistant turn (the app: 90)")
    s.add_argument("-j", "--jobs", type=int, default=3)
    s.add_argument("-o", "--out", type=Path, default=RUNS / "run.jsonl")
    s.add_argument("--resume", action="store_true", help="keep the file, skip what it holds, run the failed again")
    s.add_argument("--force-code", action="store_true", help="resume a file started with another harness version")
    s.set_defaults(fn=cmd_run)
    s = sub.add_parser("compare", help="summaries and the paired test over result files")
    s.add_argument("inputs", type=Path, nargs="+")
    s.add_argument("--baseline", help="the arm every other is tested against, paired by scenario and repeat")
    s.add_argument("--common", action="store_true", help="only the scenarios every arm ran")
    s.add_argument("--keep-errors", action="store_true", help="count dialogues that ended in an error as results")
    s.add_argument("--by-tests", action="store_true", help="one more table per `tests` label of the scenarios")
    s.add_argument("--mixed-code", action="store_true", help="compare records of different harness versions")
    s.set_defaults(fn=cmd_compare)
    return ap


def main(argv: list[str] | None = None) -> int:
    a = parser().parse_args(argv)
    a.fn(a)
    return 0


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())

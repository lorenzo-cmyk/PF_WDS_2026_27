"""uv run python -m src.decision <command>

check    load a scenario file and show, for each scenario, what the oracle accepts and scores (no LLM)
run      simulated users talk to interfaces on a scenario file, and the dialogues are judged: Phone Finder's
         assistant (the harness), a plain LLM with Phone Finder's curated knowledge of phones
         (`bare-curated-knowledge`) and a plain LLM with nothing (`bare`), on the same scenarios; `--dry-run` shows
         the plan
compare  summaries, the paired tests and the interface's verbosity, cost and performance over result files
rescore  judge saved dialogues again with another oracle or scoring (no LLM)
bias     which brands an arm recommends and buys, against what the oracle accepts, and where in the list it buys
"""

from __future__ import annotations

import argparse
import asyncio
import datetime as dt
import json
import sys
from collections import Counter
from dataclasses import asdict
from pathlib import Path
from typing import Sequence

from . import dialogue, models, pricing, report, simuser
from .scenario import Oracle, Scenario, ScenarioError, load as load_scenarios, slug
# pylint: disable=too-many-lines  # one command per function, and the domain's catalogue loading

ROOT = Path(__file__).resolve().parents[2]  # Evaluation/
RUNS = ROOT / "runs"
SCENARIOS = ROOT / "scenarios" / "scenarios.yaml"
SIMULATOR = "anthropic/claude-opus-5.5"  # the simulated user's model by default (OpenRouter id)
# Read every reply for the phones it names: the first model's list counts, the others check it.
MENTION_EXTRACTORS = "anthropic/claude-sonnet-5.5,anthropic/claude-opus-5.5"
# Phone Finder's assistant (the harness); the same LLM with no tools or data but Phone Finder's curated knowledge of
# phones; and the same LLM with nothing of either.
KINDS = ("assistant", "bare-curated-knowledge", "bare")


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
    except OSError, subprocess.SubprocessError:
        return None
    return out.stdout.strip() or None


def code_id() -> dict:
    """What the run measures with: the repository's version, a hash of Phone Finder's system prompt (the harness
    under test), of the bare LLM's instructions (its matched baseline) and of the simulated user's instructions (the
    measuring stick). Results of different versions are not comparable."""
    import hashlib

    from phonefinder.agent import SYSTEM_PROMPT

    from .llm_arms import bare_version, curated_version

    return {
        "code": git_version(),
        "prompt": hashlib.sha256(SYSTEM_PROMPT.encode()).hexdigest()[:12],
        "bare": bare_version(),
        "curated": curated_version(),
        "simuser": simuser.version(),
        "render": dialogue.RENDER_VERSION,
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

    products = [(k.name, s) for s, p in cat.by_slug.items() for k in getattr(p.price, "skus", ())]
    return names.load(Path(meta["data_dir"]), {s: p.facts["price"] for s, p in cat.by_slug.items()}, products)


def load_store(cat, meta):
    from phonefinder.store import DuckStore

    return DuckStore(cat, Path(meta["data_dir"]))


def make_model(name: str):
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
        return {s.id: Oracle(s.target, cat.phones, s.scoring) for s in scenarios}
    except ScenarioError as e:
        raise SystemExit(str(e)) from None


# ------------------------------------------------------------------------------------------------------- check


def cmd_check(a) -> None:
    cat, _ = load_catalogue()
    scenarios = select(a)
    found = oracles(cat, scenarios)
    unknown = [x for x in a.score_of if x not in cat.by_slug]
    if unknown:
        raise SystemExit(f"--score-of: not in the catalogue: {', '.join(unknown)}")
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
        if not s.scoring.is_binary:
            print(f"  score {json.dumps(s.scoring.to_list(), ensure_ascii=False)}")
        for x in a.score_of:
            value, terms = o.score(x)
            print(f"  {cat.by_slug[x].rec['name']}: {value:.2f} {terms}")


# --------------------------------------------------------------------------------------------------------- run


def arm_spec(spec: str) -> tuple[str, str]:
    """'bare:openai/gpt-x' -> ('bare', 'openai/gpt-x'); a spec with no kind is Phone Finder's assistant. The model
    is `provider@model` or, with no provider, an OpenRouter id; it comes back as `models.label` writes it."""
    kind, _, rest = spec.partition(":")
    kind, model = (kind, rest) if kind in KINDS and rest else ("assistant", spec)
    return kind, models.label(model)


def arm_name(spec: str) -> str:
    kind, model_name = arm_spec(spec)
    return f"{kind}:{model_name}"


def failed(r: dict) -> bool:
    """A dialogue that ended in an error (the interface failed, or the run crashed): not a result to judge, but one
    to run again (`--resume`) and to leave out of `compare`."""
    return r.get("end") == "error"


def interface_failure(r: dict) -> bool:
    """A dialogue that ended because the interface failed the user (its answer was an error: a refused tool call, a turn
    over the time limit, an unreachable model): what a person using the chat would have met, so it counts against the
    arm. Not one the infrastructure cut short (credit, rate limits) or the simulated user or the run itself crashed on.
    """
    if not failed(r):
        return False
    errors = [t.get("error") for t in r.get("turns", []) if t.get("role") == "interface" and t.get("error")]
    return bool(errors) and not any(dialogue.busy(e) for e in errors)


def read_records(paths: list[Path]) -> list[dict]:
    out = []
    for path in paths:
        with open(path, encoding="utf-8") as f:
            out += [json.loads(line) for line in f if line.strip()]
    return out


def _write_records(path: Path, records: list[dict]) -> None:
    """Replace the file whole: written aside and renamed, so a crash cannot leave it half-written."""
    aside = path.with_name(path.name + ".tmp")
    with open(aside, "w", encoding="utf-8") as f:
        f.writelines(json.dumps(r, ensure_ascii=False, default=str) + "\n" for r in records)
    aside.replace(path)


SAME_ON_RESUME = (
    "max_turns",
    "extractor",
    "turn_timeout",
)  # run options that change what a dialogue is: a resumed file keeps them


def changed_scenarios(defs: dict[str, dict | None], scenarios: Sequence[Scenario]) -> list[str]:
    """The scenarios whose definition is not the one the records of `defs` (by scenario id) were played with: a
    persona, opening, style, target or score edited since."""

    def canon(d) -> str:
        return json.dumps(d, sort_keys=True, default=str)

    return sorted(
        s.id
        for s in scenarios
        if s.id in defs and defs[s.id] is not None and canon(defs[s.id]) != canon(s.definition())
    )


class Recorder:
    """Writes each record the moment it is done, so a run cut short keeps what it finished, and says so on stderr.

    With `resume`, an existing file is kept: `skip` holds the keys of the records that succeeded, for the command to
    skip, and the records that failed move to `<name>.retried.jsonl` (what they cost stays on record) so they run
    again. The sidecar `.meta.json` lists every start. A file is resumed only by the same harness, the same
    `--max-turns` and readers of replies, and scenarios that are as they were (`force` resumes anyway); nothing is
    touched before that is checked."""

    def __init__(
        self,
        path: Path,
        args,
        harness: dict,
        *,
        resume: bool = False,
        force: bool = False,
        scenarios: Sequence[Scenario] = (),
    ):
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
            meta = json.loads(meta_path.read_text(encoding="utf-8")) if meta_path.exists() else {}
            if not force:
                self._refuse_other_run(path, meta, start, harness, kept, scenarios)
            if retried:
                with open(path.with_suffix(".retried.jsonl"), "a", encoding="utf-8") as f:
                    f.writelines(json.dumps(r, ensure_ascii=False, default=str) + "\n" for r in retried)
            _write_records(path, kept)
            self.skip = {(r["arm"], r["simulator"], r["scenario"], r.get("repeat", 0)) for r in kept}
            meta.setdefault("resumed", []).append({**start, "kept": len(kept), "retried": len(retried)})
            print(f"resuming {path}: {len(kept)} kept, {len(retried)} failed ones to run again", file=sys.stderr)
        else:
            path.write_text("", encoding="utf-8")
            # The first attempts of an earlier run in this file are not this run's: `compare` would read them.
            path.with_suffix(".retried.jsonl").unlink(missing_ok=True)
            meta = start
        meta_path.write_text(json.dumps(meta, indent=2) + "\n", encoding="utf-8")

    @staticmethod
    def _refuse_other_run(path: Path, meta: dict, start: dict, harness: dict, kept: list[dict], scenarios) -> None:
        if meta.get("harness") and meta["harness"] != harness:
            raise SystemExit(
                f"{path} was started with another harness {meta['harness']}, this one is {harness}: "
                "start a new file (or --force-code to resume anyway)"
            )
        for key in SAME_ON_RESUME:
            was, now = (meta.get("args") or {}).get(key), start["args"].get(key)
            if was is not None and was != now:
                raise SystemExit(
                    f"{path} was started with {key} = {was}, this run has {now}: dialogues of two kinds in one "
                    "file are not comparable (start a new file, or --force-code to resume anyway)"
                )
        changed = changed_scenarios({r["scenario"]: r.get("scenario_def") for r in kept}, scenarios)
        if changed:
            raise SystemExit(
                f"{path} holds dialogues played with other versions of {', '.join(changed)} (persona, opening, "
                "style, target or score edited since): start a new file, or --force-code to resume anyway"
            )

    def add(self, record: dict, label: str) -> dict:
        with open(self.path, "a", encoding="utf-8") as f:
            f.write(json.dumps(record, ensure_ascii=False, default=str) + "\n")
        self.done += 1
        print(f"[{self.done}/{self.total}] {label}", file=sys.stderr, flush=True)
        return record


def accepted_brands(o: Oracle) -> dict[str, int]:
    """How many phones of each brand the oracle accepts: what the brands of a recommendation would be if it were
    drawn at random from the right phones (the reference for `bias`)."""
    counts: dict[str, int] = {}
    for it in o.accepted:
        brand = it.facts.get("brand") or "?"
        counts[brand] = counts.get(brand, 0) + 1
    return dict(sorted(counts.items()))


def expected_brands(o: Oracle) -> dict[str, float]:
    """Each brand's weight among the phones the oracle accepts, each phone weighing its score: the reference for
    `bias` (in a right-or-wrong scenario, the number of right phones of each brand)."""
    weights: dict[str, float] = {}
    for it in o.accepted:
        brand = it.facts.get("brand") or "?"
        weights[brand] = round(weights.get(brand, 0) + o.score(slug(it))[0], 4)
    return dict(sorted(weights.items()))


def verdict(o: Oracle, pick: str | None, unavailable: str | None, shown: list[str], final: dict | None = None) -> dict:
    """How the phone the user buys fares. A phone the catalogue does not hold is a wrong choice (`unavailable`), not
    a missing one. `shown_right` says whether a right phone was among those shown at all (the choice may still be
    another); `shown_best` is the shown phone that scores best, which a scoring may make a wrong one. `final` is the
    interface's own pick (the phone its last answer put first): its `final_score` is what the interface would earn if
    the user bought exactly that, with no choice of the user's in between (0 for a phone the catalogue does not hold).
    """
    outcome = asdict(o.judge(pick))
    outcome["choice"] = outcome.pop("slug")
    if unavailable:
        outcome["choice"], outcome["violations"] = unavailable, ["unavailable"]
    shown_best = o.choose(shown)
    return outcome | {
        "chance": round(o.chance, 4),
        "ranked": bool(o.target.best_by),
        "shown_right": any(o.judge(s).correct for s in shown),
        "shown_best": shown_best,
        "final_score": o.score(final["slug"])[0] if final and final.get("slug") else 0.0,
    }


def judge(o: Oracle, d: dialogue.Dialogue, base: dict) -> dict:
    """The record of a dialogue: what happened, then how the phone the user buys fares and scores."""
    return dialogue.as_record(d, base) | verdict(o, d.pick, d.pick_unavailable, d.shown, d.final)


def parse_arms(a) -> list[str]:
    """The arms as asked (`-a` may be repeated or comma-separated), each checked: a provider the app does not have
    is refused before anything runs."""
    arms = [x for group in a.arms for x in group]
    try:
        for spec in arms:
            arm_spec(spec)
        for spec in (a.simulator, *a.extractor):
            models.split_spec(spec)
    except ValueError as e:
        raise SystemExit(str(e)) from None
    return arms


def run_date(a, meta: dict) -> dt.date:
    """The date every arm is told it is: `--today`, else the day the prices were collected, the "now" the catalogue
    describes. Fixed, not the day the run starts, so that a run means the same whenever it is started."""
    if a.today:
        return a.today
    try:
        return dt.date.fromisoformat(meta.get("prices_snapshot") or "")
    except ValueError:
        raise SystemExit("no dated price snapshot to take the date from: pass --today YYYY-MM-DD") from None


def check_bare_prompt(a, arms: list[str]) -> None:
    """A bare arm runs on Phone Finder's system prompt without what needs tools: the sections they share must be
    the same, or the comparison measures a difference of instructions too (`--force-code` runs anyway)."""
    from phonefinder.agent import SYSTEM_PROMPT

    from . import llm_arms
    from .llm_arms import drift

    if a.force_code or not any(arm_spec(s)[0] in llm_arms.KINDS for s in arms):
        return
    llm_arms.curated_knowledge()  # refuses a knowledge file the plain arms cannot read
    stale = drift(SYSTEM_PROMPT)
    if stale:
        raise SystemExit(
            "Phone Finder's system prompt and src/decision/prompts/bare.md differ in the bullets that start "
            f"{'; '.join(repr(x) for x in stale)}: copy them over (--force-code runs anyway)"
        )


def projection(a, arms: list[str], scenarios: list[Scenario], pilot: list[dict]) -> str:
    """What the planned run would cost, from the records of an earlier run (a pilot): for each arm, its cost per
    dialogue there (the interface and the readers of its replies), else that of an arm of the same kind; and the
    simulated user's. A model the pilot ran on Ollama, or that reported no cost, counts as free."""
    done = [r for r in pilot if "correct" in r and not failed(r)]
    if not done:
        return f"  cost: no finished dialogue in {a.cost_from} to project from"

    def mean(values) -> float:
        values = list(values)
        return sum(values) / len(values) if values else 0.0

    per = len(scenarios) * a.repeats
    lines, total, notes = [], 0.0, []
    for spec in arms:
        name, kind = arm_name(spec), arm_spec(spec)[0]
        same = [r for r in done if r["arm"] == name]
        source = name
        if not same:
            same = [r for r in done if r.get("kind") == kind]
            source = f"{kind} arms of the pilot ({', '.join(sorted({r['arm'] for r in same}))})" if same else ""
        if not same:
            notes.append(f"no {kind} arm in the pilot: {name} not counted")
            continue
        cost = mean(report.dialogue_cost(r) or 0.0 for r in same)
        total += cost * per
        lines.append(f"  {name}: ${cost:.4f}/dialogue (from {source}) x {per} = ${cost * per:.2f}")
    sims = [r for r in done if r.get("simulator") == a.simulator] or done
    sim = mean((r.get("simulator_usage") or {}).get("cost") or 0.0 for r in sims)
    total += sim * per * len(arms)
    lines.append(
        f"  simulated user: ${sim:.4f}/dialogue x {per * len(arms)} = ${sim * per * len(arms):.2f}"
        + ("" if sims is not done else f" (the pilot had no {a.simulator}: from its simulators)")
    )
    if {tuple(r.get("extractors") or ()) for r in done} - {tuple(a.extractor)}:
        notes.append("the pilot read replies with other extractors: the arms' costs may differ")
    head = f"  projected cost: ${total:.2f}, from {len(done)} dialogues of {a.cost_from}"
    return "\n".join([head, *lines, *(f"  note: {n}" for n in notes)])


KIND_WORDS = {
    "assistant": "Phone Finder harness",
    "bare-curated-knowledge": "plain LLM with Phone Finder's curated knowledge of phones",
    "bare": "plain LLM, nothing else",
}


def plan(a, arms: list[str], scenarios: list[Scenario], today: dt.date) -> str:
    """What `run` is about to do, in words: the dialogues, and which provider serves each model."""

    def where(spec: str) -> str:
        provider, name = models.split_spec(spec)
        return f"{name} on {provider}" + {"ollama": "", "opencode": " (on its subscription's allowance)"}.get(
            provider, " (billed)"
        )

    rows = [
        f"{len(scenarios)} scenarios x {len(arms)} arms x {a.repeats} repeats = "
        f"{len(scenarios) * len(arms) * a.repeats} dialogues"
    ]
    for spec in arms:
        kind, model = arm_spec(spec)
        rows.append(f"  arm {arm_name(spec)}: {KIND_WORDS[kind]}, {where(model)}")
    rows.append(f"  simulated user: {where(a.simulator)}")
    rows.append(f"  readers of replies: {'; '.join(where(m) for m in a.extractor)}")
    rows.append(f"  every arm is told today is {today.isoformat()}")
    rows.append(f"  up to {a.max_turns} user turns per dialogue, {a.jobs} at a time; written to {a.out}")
    return "\n".join(rows)


def cmd_run(a) -> None:
    from .assistant_arm import AssistantInterface
    from .llm_arms import LLMInterface, MentionReader

    import phonefinder.agent

    # A user waits no longer than the web app lets a turn run: the app's limit is the run's (a turn that exceeds it is
    # an error the user sees, and a failure of the interface), unless `--turn-timeout` says another.
    a.turn_timeout = a.turn_timeout or phonefinder.agent.TURN_TIMEOUT_S
    phonefinder.agent.TURN_TIMEOUT_S = a.turn_timeout
    arms = parse_arms(a)
    cat, meta = load_catalogue()
    scenarios = select(a)
    found = oracles(cat, scenarios)
    empty = [sid for sid, o in found.items() if o.empty]
    if empty:
        raise SystemExit(f"no phone is right for {', '.join(empty)}: fix the target (see `check`) before running")
    today = run_date(a, meta)
    check_bare_prompt(a, arms)
    if a.dry_run:
        print(plan(a, arms, scenarios, today))
        if a.cost_from:
            print(projection(a, arms, scenarios, read_records([a.cost_from])))
        return
    kinds = {arm_spec(s)[0] for s in arms}
    store = load_store(cat, meta) if "assistant" in kinds else None
    matcher = load_matcher(cat, meta)  # every arm's replies are read for the phones they recommend
    gate = asyncio.Semaphore(a.jobs)
    harness = code_id() | {"today": today.isoformat()}  # in every record; a resumed run must keep the same date
    rec = Recorder(a.out, a, harness, resume=a.resume, force=a.force_code, scenarios=scenarios)
    # Repeat by repeat, scenario by scenario, every arm of a scenario together: a run cut short (no credit left) still
    # holds whole pairs, and `--resume` goes on from there.
    todo = [
        (s, sc, n)
        for n in range(a.repeats)
        for sc in scenarios
        for s in arms
        if (arm_name(s), a.simulator, sc.id, n) not in rec.skip
    ]
    rec.total = len(todo)
    print(plan(a, arms, scenarios, today), file=sys.stderr)

    def interface(kind, model_name):
        reader = MentionReader(matcher, *(make_model(m) for m in a.extractor))
        if kind == "assistant":
            return AssistantInterface(store, make_model(model_name), model_name, reader, today=today)
        return LLMInterface(make_model(model_name), model_name, reader, today, kind)

    async def one(spec, sc, n):
        async with gate:
            kind, model_name = arm_spec(spec)
            provider, plain = models.split_spec(model_name)
            base = {
                "arm": arm_name(spec),
                "kind": kind,
                "provider": provider,
                "model": plain,
                "simulator": a.simulator,
                "repeat": n,
                "tests": sc.tests,
                "style": sc.style,
                "scenario_def": sc.definition(),  # the record says what was asked, whatever the file says later
                "accepted_brands": accepted_brands(found[sc.id]),
                "expected_brands": expected_brands(found[sc.id]),
                "catalogue": {k: meta[k] for k in ("phones", "prices_snapshot")},
                "extractors": list(a.extractor),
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
            right = "right" if r["correct"] else "wrong"
            label = f"{base['arm']} {sc.id}#{n}: {d.end}, {right} phone, score {r['score']:.2f}"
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
    pairs = report.auto_pairs(sorted({r["arm"] for r in records if not failed(r) or interface_failure(r)}))
    if pairs:
        print()
        counted = [r for r in records if not failed(r) or interface_failure(r)]
        print(report.table(report.PAIRED_COLUMNS, report.paired_rows(counted, pairs)))
        if bad := sum(1 for r in records if failed(r) and not interface_failure(r)):
            print(
                f"({bad} dialogues that the infrastructure or the simulator cut short are not in this test: "
                "--resume runs them again)"
            )
    sim_cost = sum(r["simulator_usage"].get("cost") or 0 for r in records)
    print(f"\nsimulator ${sim_cost:.4f}")
    print(
        f"next: `compare {a.out} --by-tests`, `bias {a.out}`; every conversation is in the file (`turns`, `messages`)"
    )


# ---------------------------------------------------------------------------------------------------- rescore


def rematch(r: dict, matcher) -> dict:
    """A record with the phone names its interfaces wrote placed again by `matcher` (a better one than the run's): a
    name that now lands on a catalogue phone (by itself, or as a short name of one the conversation showed) becomes
    that phone in what was offered, shown, recommended and bought."""
    r = {
        **r,
        "offered": [dict(x) for x in r.get("offered", [])],
        "choices": [dict(x) for x in r.get("choices", [])],
        "recommended": [dict(x) for x in r.get("recommended", [])],
    }
    found = {}
    unplaced = {x["name"] for x in r["offered"] + r["choices"] + r["recommended"] if not x.get("slug")}
    versions = dialogue.last_versions(r.get("turns", []))
    for name in unplaced | {r.get("pick_unavailable")}:
        if name and (m := matcher.match(name, r.get("shown", []), versions)).where == "catalogue":
            found[name] = m
    for x in r["offered"] + r["choices"]:
        if not x.get("slug") and x["name"] in found:
            x["slug"], x["brand"] = found[x["name"]].slugs[0], found[x["name"]].brand
    if (fin := r.get("final")) and not fin.get("slug") and fin["name"] in found:
        r["final"] = {**fin, "slug": found[fin["name"]].slugs[0], "brand": found[fin["name"]].brand}
    seen = set()
    for x in r["recommended"]:
        if not x.get("slug") and x["name"] in found:
            x["slug"], x["brand"], x["where"] = found[x["name"]].slugs[0], found[x["name"]].brand, "catalogue"
        key = x.get("slug") or x["name"]
        x["first"] = key not in seen
        seen.add(key)
    shown = list(r.get("shown", []))
    for m in found.values():
        if m.slugs[0] not in shown:
            shown.append(m.slugs[0])
    r["shown"] = shown
    r["unavailable"] = [n for n in r.get("unavailable", []) if n not in found]
    if r.get("pick_unavailable") in found:
        m = found[r["pick_unavailable"]]
        r["pick"], r["pick_brand"], r["pick_unavailable"] = m.slugs[0], m.brand, None
    return r


def other_persona(played: dict | None, sc: Scenario) -> str | None:
    """What of a scenario the simulated user was told, if the file's differs from the record's: its persona, opening
    or style. (The target and the score may differ: judging by another oracle is what rescoring is for.)"""
    if not played:
        return None
    now = sc.definition()
    for key in ("persona", "opening", "style"):
        if (played.get(key) or None) != (now.get(key) or None) and not (key == "style" and not played.get(key)):
            return key
    return None


def cmd_rescore(a) -> None:
    """Judge saved dialogues again: the user's choice is in the record, so another oracle, scoring or name matcher
    costs nothing (the names the interfaces wrote are placed again, see `rematch`). The scenario is the file's (`-s`),
    else the one each record carries; with `--only`, the records of the other scenarios are left out."""
    cat, meta = load_catalogue()
    matcher = load_matcher(cat, meta)
    given = a.scenarios is not None
    from_file = {s.id: s for s in select(a)} if given else {}
    oracle_of: dict[str, tuple[Scenario, Oracle]] = {}
    out, stale = [], set()
    changed: dict[str, list[int]] = {}  # per arm: dialogues judged, whose bought phone changed, whose score changed
    for r in read_records(a.inputs):
        if "correct" not in r or (a.only and r["scenario"] not in a.only):
            continue
        before = r
        r = rematch(r, matcher)
        sc = from_file.get(r["scenario"])
        if sc is None:
            if given or "scenario_def" not in r:
                raise SystemExit(f"{r['arm']} on {r['scenario']}: no scenario to judge it by (pass -s with the file)")
            sc = Scenario.from_dict({"id": r["scenario"], **r["scenario_def"]})
        key = json.dumps([sc.id, sc.definition()], sort_keys=True)
        if key not in oracle_of:
            oracle_of[key] = (sc, oracles(cat, [sc])[sc.id])
        sc, o = oracle_of[key]
        if given and not a.changed_ok and (other := other_persona(r.get("scenario_def"), sc)):
            raise SystemExit(
                f"{r['arm']} on {r['scenario']}: the dialogue was played with another {other} than the file's: its "
                "simulated user did not know what this oracle judges by (--changed-ok judges anyway)"
            )
        if (r.get("catalogue") or {}).get("prices_snapshot") not in (None, meta["prices_snapshot"]):
            stale.add(r["catalogue"]["prices_snapshot"])
        r = {**r, **verdict(o, r.get("pick"), r.get("pick_unavailable"), r.get("shown", []), r.get("final"))}
        if "final" not in r:  # written before the interface's own pick was kept: its score is not known
            r.pop("final_score")
        row = changed.setdefault(r["arm"], [0, 0, 0])
        row[0] += 1
        row[1] += (before.get("pick"), before.get("pick_unavailable")) != (r.get("pick"), r.get("pick_unavailable"))
        row[2] += abs(float(before.get("score") or 0) - r["score"]) > 1e-9
        out.append(
            {
                **r,
                "scenario_def": sc.definition(),
                "accepted_brands": accepted_brands(o),
                "expected_brands": expected_brands(o),
                "tests": sc.tests,
            }
        )
    if stale:
        print(
            f"note: the dialogues ran on prices {', '.join(sorted(stale))}, judged on {meta['prices_snapshot']}",
            file=sys.stderr,
        )
    _write_records(a.out, out)
    print(f"{len(out)} dialogues judged again -> {a.out}\n")
    # A fix that only helps one arm is a finding about the matcher or the oracle, not about the arms: look here first.
    for arm, (n, picks, scores) in sorted(changed.items()):
        print(f"{arm}: {picks} of {n} bought phones placed differently, {scores} scores changed")
    print()
    print(report.table(report.COLUMNS, report.summary_rows(out)))


# ------------------------------------------------------------------------------------------------------ bias


def cmd_bias(a) -> None:
    records = [r for r in read_records(a.inputs) if "correct" in r and not failed(r)]
    if not any("recommended" in r for r in records):
        raise SystemExit("these records have no `recommended` list (written by an older run)")
    for arm in report.by_arm(records):
        rows = [r for r in records if r["arm"] == arm]
        print(f"\n{arm}: {len(rows)} dialogues")
        print(report.table(report.BRAND_COLUMNS, report.brand_rows(rows, a.top)))
    for arm, baseline in pairs_of(a, sorted(report.by_arm(records))):
        print(f"\n{arm} against {baseline}, on the scenarios both ran")
        print(report.table(report.BRAND_PAIR_COLUMNS, report.brand_pair_rows(records, arm, baseline, a.top)))
    print()
    print(report.table(report.POSITION_COLUMNS, report.position_rows(records)))
    if a.by_scenario:
        print("\nby scenario: the brands recommended, expected (if drawn from what the oracle accepts) and bought")
        print(report.table(report.BRAND_SCENARIO_COLUMNS, report.brand_scenario_rows(records, a.top)))
        print("\nby scenario: how often the user bought the first of the list, and how often chance gives it")
        print(report.table(report.POSITION_SCENARIO_COLUMNS, report.position_scenario_rows(records)))


# ----------------------------------------------------------------------------------------------------- compare


def short_model(name: str) -> str:
    """'anthropic/claude-opus-5.5' -> 'claude-opus-5.5'."""
    return name.rsplit("/", 1)[-1]


def with_first_attempts(inputs: list[Path]) -> list[Path]:
    """The files, and next to each the `.retried.jsonl` of what a resumed run ran again (the first attempts)."""
    paths = list(inputs)
    for path in inputs:
        sibling = path.with_suffix(".retried.jsonl")
        if not path.name.endswith(".retried.jsonl") and sibling.exists() and sibling not in paths:
            paths.append(sibling)
    return paths


def settle_errors(a, records: list[dict]) -> list[dict]:
    """Which dialogues that ended in an error count: the interface's failures (default), every error
    (`--keep-errors`) or none (`--drop-errors`); the others are left out and said on stderr. A dialogue that failed and
    was run again counts once, as the failure it first was."""
    errored = [r for r in records if failed(r)]
    counted = (lambda r: False) if a.drop_errors else (lambda r: True) if a.keep_errors else interface_failure
    left = [r for r in errored if not counted(r)]
    if left:
        records = [r for r in records if r not in left]
        arms = ", ".join(f"{n} of {m}" for m, n in sorted(Counter(r["arm"] for r in left).items()))
        print(
            f"left out {len(left)} dialogues that ended in an error that is not the interface's ({arms}): "
            "--keep-errors counts them too, --drop-errors leaves out the interface's failures as well",
            file=sys.stderr,
        )
    return first_attempts(records) if len(left) < len(errored) else records


def comparable(a) -> list[dict]:
    """The judged records of `a.inputs`, checked for what would bias a comparison:

    - a dialogue that ended because the interface failed the user (a refused tool call, a turn over the time limit, an
      unreachable model: `interface_failure`) counts as a failure of its arm, with no phone bought; one the
      infrastructure or the simulated user cut short is left out, and so is the number said on stderr, arm by arm
      (`--keep-errors` counts every error, `--drop-errors` none). A failed dialogue that `--resume` ran again has its
      first attempt in `<name>.retried.jsonl`, read together with `<name>.jsonl`: the first attempt counts in place of
      the rerun, which would measure the interface on its good days;
    - records of different harness versions (the repository's, or Phone Finder's system prompt) are refused, and so
      are bare arms of different instructions and records of different simulated users (`--mixed-code` allows them);
    - the same arm, scenario and repeat twice is refused."""
    records = settle_errors(a, [r for r in read_records(with_first_attempts(a.inputs)) if "correct" in r])
    renders = {r.get("render") for r in records}
    if len(renders) > 1 and not a.mixed_code:
        raise SystemExit(
            "the records come from different renderings of what the simulated user sees "
            f"({', '.join(sorted(map(str, renders)))}; None: a run before it was recorded): "
            "--mixed-code compares anyway"
        )
    versions = {(r.get("code"), r.get("prompt")) for r in records if r["arm"].startswith("assistant")}
    if len(versions) > 1 and not a.mixed_code:
        shown = "; ".join(f"code {c}, prompt {p}" for c, p in sorted(versions, key=str))
        raise SystemExit(f"the records come from different harness versions ({shown}): --mixed-code compares anyway")
    for kind, key in (("bare", "bare"), ("bare-curated-knowledge", "curated")):
        versions = {r.get(key) for r in records if r["arm"].startswith(kind + ":")}
        if len(versions) > 1 and not a.mixed_code:
            shown = ", ".join(sorted(map(str, versions)))
            raise SystemExit(f"the {kind} arms ran on different instructions ({shown}): --mixed-code compares anyway")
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


def first_attempts(records: list[dict]) -> list[dict]:
    """With the failed dialogues counted, a dialogue that failed and was run again (its first attempt is in the
    `.retried.jsonl` file) counts once, as the failure it first was: running it again until it works would measure
    the harness on its good days."""
    failures = {(r["arm"], r.get("simulator"), r["scenario"], r.get("repeat", 0)) for r in records if failed(r)}
    first, out = set(), []
    for r in records:
        k = (r["arm"], r.get("simulator"), r["scenario"], r.get("repeat", 0))
        if k in failures and not failed(r):
            continue  # the rerun of a failed dialogue
        if k in first and failed(r):
            continue  # the same failure twice
        first.add(k)
        out.append(r)
    return out


def pairs_of(a, arms: list[str]) -> list[tuple[str, str]]:
    """The (arm, baseline) pairs to test: those asked with `--pair A=B`, else every arm against `--baseline`, else
    the pairs `report.auto_pairs` makes: of the same model only (arms of different models only when named)."""
    if a.pair:
        out = []
        for text in a.pair:
            arm, _, base = text.partition("=")
            for name in (arm, base):
                if name not in arms:
                    raise SystemExit(f"no arm {name!r}; the arms are: {', '.join(arms)}")
            out.append((arm, base))
        return out
    if a.baseline:
        if a.baseline not in arms:
            raise SystemExit(f"no arm {a.baseline!r}; the arms are: {', '.join(arms)}")
        return [(arm, a.baseline) for arm in arms if arm != a.baseline]
    return report.auto_pairs(arms)


def cmd_compare(a) -> None:
    records = comparable(a)
    arms = sorted({r["arm"] for r in records})
    if a.common and arms:  # only the scenarios every arm ran
        keep = set.intersection(
            *({(r["scenario"], r.get("repeat", 0)) for r in records if r["arm"] == m} for m in arms)
        )
        records = [r for r in records if (r["scenario"], r.get("repeat", 0)) in keep]
    print(report.table(report.COLUMNS, report.summary_rows(records)))
    prices = pricing.Pricing.load(ROOT / "pricing.json")
    print(
        "\nverbosity of the interface (tokens, means per dialogue; answer: the reply and its tool calls' arguments;"
        " list $: the equivalent list price, not a bill)"
    )
    print(report.table(report.VERBOSITY_COLUMNS, report.verbosity_rows(records, prices)))
    print("\nwhat a request and a reply of the interface carried (tokens per request, words per reply)")
    print(report.table(report.REQUEST_COLUMNS, report.request_rows(records)))
    models = report.model_cost_rows(records, prices)
    if models:
        print("\nthe equivalent list price by model (all its arms)")
        print(report.table(report.MODEL_COST_COLUMNS, models))
    print("\nperformance of the interface (seconds; request: one call to the model, out tokens/s over all of them)")
    print(report.table(report.PERFORMANCE_COLUMNS, report.performance_rows(records)))
    print("\nwhy the phone bought was wrong (share of the wrong choices; one can break several clauses)")
    print(report.table(report.WHY_COLUMNS, report.why_wrong_rows(records)))
    print("\nwhere the phone bought lands (the author's top phones, other graded phones, right but not graded)")
    print(report.table(report.LANDING_COLUMNS, report.landing_rows(records)))
    if a.by_scenario:
        print("\nby scenario: the score of the phone bought, and which phone it was")
        header, rows = report.scenario_rows(records)
        print(report.table(header, rows))
        print("\nby scenario: the outcomes (how many of the repeats bought a right phone, and so on)")
        print(report.table(report.SCENARIO_SCORE_COLUMNS, report.scenario_score_rows(records)))
        print("\nby scenario: the interface's verbosity (tokens, means over the repeats)")
        header, rows = report.verbosity_scenario_rows(records, prices)
        print(report.table(header, rows))
        print("\nby scenario: what a request and a reply of the interface carried")
        header, rows = report.request_scenario_rows(records)
        print(report.table(header, rows))
        print("\nby scenario: the interface's performance (seconds, over the repeats)")
        header, rows = report.performance_scenario_rows(records)
        print(report.table(header, rows))
    if a.by_tests:
        for tag in sorted({r.get("tests") or "-" for r in records}):
            print(f"\ntests: {tag}")
            part = [r for r in records if (r.get("tests") or "-") == tag]
            print(report.table(report.COLUMNS, report.summary_rows(part)))
            print(report.table(report.VERBOSITY_COLUMNS, report.verbosity_rows(part, prices)))
            print(report.table(report.REQUEST_COLUMNS, report.request_rows(part)))
            print(report.table(report.PERFORMANCE_COLUMNS, report.performance_rows(part)))
    pairs = pairs_of(a, arms)
    if pairs:
        measured = {
            "score": "the score of the phone the user buys",
            "correct": "whether the phone the user buys is right",
            "final": "the score of the interface's own pick",
        }[a.metric]
        print(f"\npaired by scenario, on {measured}")
        print(report.table(report.PAIRED_COLUMNS, report.paired_rows(records, pairs, a.metric)))
    elif len(arms) > 1:
        print(
            "\nno assistant and bare arm of the same model to test against each other: name a pair with --pair "
            "assistant:X=bare:Y (arms of different models compare the models too), or one --baseline"
        )


def parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(prog="python -m src.decision", description=__doc__.split("\n", 2)[2])
    sub = ap.add_subparsers(dest="cmd", required=True)

    def common(s):
        s.add_argument("-s", "--scenarios", type=Path, default=SCENARIOS)
        s.add_argument("--only", type=lambda v: v.split(","), help="only these scenario ids")

    s = sub.add_parser("check", help="what the oracle accepts for each scenario")
    common(s)
    s.add_argument("--top", type=int, default=8, help="how many accepted phones to list")
    s.add_argument("--score-of", type=lambda v: v.split(","), default=[], help="slugs: show how a scoring rates them")
    s.set_defaults(fn=cmd_check)
    s = sub.add_parser("run", help="simulated users talk to interfaces; the dialogues are judged")
    common(s)
    s.add_argument(
        "-a",
        "--arms",
        type=lambda v: v.split(","),
        action="append",
        required=True,
        help="kind:model, kind assistant (Phone Finder's harness, the default), bare-curated-knowledge (a plain LLM "
        "with the curated knowledge of Phone Finder's prompt) or bare (a plain LLM with nothing); the model is "
        "an OpenRouter id or provider@model (ollama@qwen3:8b, alibaba@qwen-plus); repeat -a or separate with commas",
    )
    s.add_argument(
        "--extractor",
        type=lambda v: v.split(","),
        default=MENTION_EXTRACTORS.split(","),
        help="models that list the phones a reply names: the first one's list counts, the others check it",
    )
    s.add_argument("-r", "--repeats", type=int, default=1, help="dialogues per scenario and arm")
    s.add_argument("-m", "--simulator", default=SIMULATOR, help="the simulated user's model (provider@model)")
    s.add_argument("--dry-run", action="store_true", help="show the plan (dialogues, models, providers) and stop")
    s.add_argument(
        "--cost-from",
        type=Path,
        metavar="RUN.jsonl",
        help="with --dry-run: project the run's cost from the cost per dialogue of an earlier run (a pilot)",
    )
    s.add_argument("--max-turns", type=int, default=dialogue.MAX_TURNS)
    s.add_argument(
        "--turn-timeout",
        type=float,
        default=None,
        help="seconds per assistant turn (default: the web app's, PHONE_FINDER_TURN_TIMEOUT, 90): a turn that takes "
        "longer is an error the user sees",
    )
    s.add_argument(
        "--today",
        type=dt.date.fromisoformat,
        help="the date every arm is told, YYYY-MM-DD (default: the day of the price snapshot)",
    )
    s.add_argument("-j", "--jobs", type=int, default=3)
    s.add_argument("-o", "--out", type=Path, default=RUNS / "run.jsonl")
    s.add_argument("--resume", action="store_true", help="keep the file, skip what it holds, run the failed again")
    s.add_argument(
        "--force-code",
        action="store_true",
        help="resume a file started with another harness version, or run a bare arm whose prompt has drifted",
    )
    s.set_defaults(fn=cmd_run)
    s = sub.add_parser("compare", help="summaries and the paired test over result files")
    s.add_argument("inputs", type=Path, nargs="+")
    s.add_argument("--baseline", help="the arm every other is tested against, paired by scenario")
    s.add_argument(
        "--pair",
        action="append",
        metavar="ARM=BASELINE",
        help="test ARM against BASELINE (repeatable; e.g. assistant:ollama@qwen3:8b=bare:deepseek/x). "
        "By default, for each model: assistant against bare, assistant against bare-curated-knowledge, and "
        "bare-curated-knowledge against bare, and only those",
    )
    s.add_argument(
        "--metric",
        choices=("score", "correct", "final"),
        default="score",
        help="what the paired test compares: the score of the phone the user buys, the share of right phones, or the "
        "score of the interface's own pick (the phone its last answer put first)",
    )
    s.add_argument("--common", action="store_true", help="only the scenarios every arm ran")
    s.add_argument(
        "--keep-errors",
        action="store_true",
        help="count every dialogue that ended in an error as a failure (default: those the interface failed the user "
        "in; the infrastructure's and the simulator's are left out)",
    )
    s.add_argument(
        "--drop-errors",
        action="store_true",
        help="leave out every dialogue that ended in an error, the interface's too",
    )
    s.add_argument("--by-tests", action="store_true", help="more tables per `tests` label of the scenarios")
    s.add_argument(
        "--by-scenario",
        action="store_true",
        help="more tables, one row per scenario and arm: score and what was bought, outcomes, verbosity, performance",
    )
    s.add_argument("--mixed-code", action="store_true", help="compare records of different harness versions")
    s.set_defaults(fn=cmd_compare)
    s = sub.add_parser("rescore", help="judge saved dialogues again, with the scenarios of a file or their own")
    s.add_argument("inputs", type=Path, nargs="+")
    s.add_argument("-s", "--scenarios", type=Path, default=None, help="judge by this file (default: each record's own)")
    s.add_argument("--only", type=lambda v: v.split(","), help="only the records of these scenario ids")
    s.add_argument(
        "--changed-ok",
        action="store_true",
        help="judge by a file whose persona, opening or style differs from the one the dialogue was played with",
    )
    s.add_argument("-o", "--out", type=Path, required=True)
    s.set_defaults(fn=cmd_rescore)
    s = sub.add_parser("bias", help="the brands an arm recommends and buys, against what the oracle accepts")
    s.add_argument("inputs", type=Path, nargs="+")
    s.add_argument("--top", type=int, default=12, help="how many brands to list")
    s.add_argument("--by-scenario", action="store_true", help="also one block per scenario and arm (counts)")
    s.add_argument("--baseline", help="compare every other arm's brands with this one's")
    s.add_argument(
        "--pair",
        action="append",
        metavar="ARM=BASELINE",
        help="compare ARM's brands with BASELINE's (default: the same pairs `compare` tests)",
    )
    s.set_defaults(fn=cmd_bias)
    return ap


def main(argv: list[str] | None = None) -> int:
    a = parser().parse_args(argv)
    a.fn(a)
    return 0


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())

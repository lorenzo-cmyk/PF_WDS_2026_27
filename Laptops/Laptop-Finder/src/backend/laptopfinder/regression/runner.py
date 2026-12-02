"""Runs scenarios against assistants, in parallel, and summarises."""

from __future__ import annotations

import asyncio
import json
import logging
import statistics
import time
from dataclasses import asdict, dataclass, field
from pathlib import Path

from ..agent import Assistant, Conversation, RunResult, answer_text
from ..store import Store
from .checks import run_checks

logger = logging.getLogger(__name__)

SCENARIO_DIR = Path(__file__).parent / "scenarios"


@dataclass
class Scenario:
    id: str
    description: str
    turns: list[dict]
    checks: dict
    context: dict = field(default_factory=dict)


@dataclass
class ScenarioRun:
    scenario: str
    model: str
    repeat: int
    turns: list[dict] = field(default_factory=list)
    results: list[dict] = field(default_factory=list)
    catalogue_size: int = 0
    seconds: float = 0.0

    @property
    def passed(self) -> bool:
        return all(r["ok"] for r in self.results)

    def totals(self) -> dict:
        t = {
            "requests": 0,
            "input_tokens": 0,
            "output_tokens": 0,
            "cache_read_tokens": 0,
            "cache_write_tokens": 0,
            "tool_calls": 0,
        }
        costs = []
        for turn in self.turns:
            u = turn.get("usage") or {}
            for k in t:
                t[k] += u.get(k) or 0
            if u.get("cost") is not None:
                costs.append(u["cost"])
        # USD, as OpenRouter reports it; None when no turn reported one (an offline model, or a failed turn)
        t["cost"] = round(sum(costs), 6) if costs else None
        return t


def load_scenarios(path: str | Path | None = None, only: list[str] | None = None) -> list[Scenario]:
    import yaml  # the regression dependency group

    p = Path(path) if path else SCENARIO_DIR
    files = [p] if p.is_file() else sorted(p.glob("*.yaml"))
    out = []
    for f in files:
        for d in yaml.safe_load(f.read_text(encoding="utf-8")) or []:
            sc = Scenario(
                d["id"],
                d.get("description", ""),
                d["turns"],
                d.get("checks") or {},
                d.get("context") or {},
            )
            if not only or sc.id in only:
                out.append(sc)
    return out


def _user_text(turn: dict, conv: Conversation) -> str:
    """A scripted turn: `say`, or an answer to the assistant's pending question."""
    if "say" in turn:
        return turn["say"]
    q = conv.pending_question
    if "answer_range" in turn:
        return answer_text({"value": turn["answer_range"]}, q or {"kind": "range", "range": {"field": "price"}})
    if "answer_choice" in turn:
        return answer_text({"value": turn["answer_choice"]}, q or {"kind": "choice", "options": []})
    raise ValueError(f"turn needs say, answer_range or answer_choice: {turn}")


# A scenario's page context may name a laptop by a rule instead of a slug, as the scenarios run on whatever data
# is built: "@cheapest" is the cheapest laptop of the catalogue.
CONTEXT_QUERIES = {
    "@cheapest": "select slug from laptops order by price_eur, slug limit 1",
    "@most-versions": "select slug from laptops order by sku_count desc, slug limit 1",
}


def resolve_context(context: dict, store: Store) -> dict:
    sql = CONTEXT_QUERIES.get(context.get("slug"))
    if not sql:
        return context
    rows = store.query(sql).rows
    return {**context, "slug": rows[0][0]} if rows else {k: v for k, v in context.items() if k != "slug"}


async def run_scenario(
    assistant: Assistant, store: Store, sc: Scenario, model: str = "", repeat: int = 0
) -> ScenarioRun:
    run = ScenarioRun(sc.id, model or assistant.model_name, repeat, catalogue_size=len(store.catalogue.laptops))
    conv = Conversation()
    context = resolve_context(sc.context, store)
    t0 = time.monotonic()
    for turn in sc.turns:
        user = _user_text(turn, conv)
        res = RunResult([], "", {}, [])
        events = [e async for e in assistant.run(conv, {"text": user, "context": context}, res)]
        run.turns.append(
            {
                "user": user,
                "events": events,
                "text": res.text,
                "usage": res.usage,
                "tool_calls": res.tool_calls,
                "error": res.error,
                "seconds": round(res.seconds, 2),
            }
        )
        if res.error:
            logger.warning(
                "scenario %s (%s #%d): turn failed, stopping: %s",
                sc.id,
                run.model,
                repeat,
                res.error[:200],
            )
            break
    run.seconds = time.monotonic() - t0
    run.results = run_checks(run, sc.checks, store)
    logger.info(
        "scenario %s (%s #%d): %s in %.1f s",
        sc.id,
        run.model,
        repeat,
        "passed" if run.passed else "FAILED",
        run.seconds,
    )
    return run


async def run_matrix(
    store: Store,
    models: list[str],
    scenarios: list[Scenario],
    n: int = 1,
    concurrency: int = 4,
    out_dir: Path | None = None,
    make_assistant=None,
    on_done=None,
) -> list[ScenarioRun]:
    """Every scenario n times on every model. `make_assistant(model_name) -> Assistant` lets scripts
    plug their own (default: the app's provider, `LAPTOP_FINDER_PROVIDER`, with its key)."""
    make = make_assistant or (lambda m: Assistant(store, model_name=m))
    assistants = {m: make(m) for m in models}
    sem = asyncio.Semaphore(concurrency)
    runs: list[ScenarioRun] = []

    async def one(m: str, sc: Scenario, i: int):
        async with sem:
            r = await run_scenario(assistants[m], store, sc, m, i)
        runs.append(r)
        if out_dir:
            d = out_dir / m.replace("/", "_")
            d.mkdir(parents=True, exist_ok=True)
            (d / f"{sc.id}-{i}.json").write_text(
                json.dumps(asdict(r), ensure_ascii=False, indent=1, default=str), encoding="utf-8"
            )
        if on_done:
            on_done(r)

    await asyncio.gather(*(one(m, sc, i) for m in models for sc in scenarios for i in range(n)))
    return sorted(runs, key=lambda r: (r.model, r.scenario, r.repeat))


def summarize(runs: list[ScenarioRun]) -> str:
    """One table per model: pass rate, latency, tokens, the share of input tokens read from the prompt cache, tool
    calls, cost per run (USD, "-" when OpenRouter reported none), and the checks that failed."""

    def cached(tot: list[dict]) -> str:
        inp = sum(t["input_tokens"] for t in tot)
        return f"{100 * sum(t['cache_read_tokens'] for t in tot) / inp:.0f}%" if inp else "-"

    def usd(costs: list[float | None]) -> str:
        known = [c for c in costs if c is not None]
        return f"{statistics.mean(known):.4f}" if known else "-"

    lines = []
    for model in sorted({r.model for r in runs}):
        rs = [r for r in runs if r.model == model]
        all_costs = [r.totals()["cost"] for r in rs]
        spent = sum(c for c in all_costs if c is not None)
        lines.append(
            f"\n== {model}: {sum(r.passed for r in rs)}/{len(rs)} runs passed"
            + (f", ${spent:.4f} in all" if any(c is not None for c in all_costs) else "")
        )
        lines.append(
            f"{'scenario':28} {'pass':>7} {'time s':>7} {'tokens in/out':>15} {'cached':>6} {'tools':>5} {'$/run':>7}"
            "  failed checks"
        )
        for sid in sorted({r.scenario for r in rs}):
            g = [r for r in rs if r.scenario == sid]
            tot = [r.totals() for r in g]
            failed: dict[str, int] = {}
            for r in g:
                for c in r.results:
                    if not c["ok"]:
                        failed[c["check"]] = failed.get(c["check"], 0) + 1
            lines.append(
                f"{sid:28} {sum(r.passed for r in g):>3}/{len(g):<3} {statistics.mean(r.seconds for r in g):>7.1f} "
                f"{int(statistics.mean(t['input_tokens'] for t in tot)):>7}/"
                f"{int(statistics.mean(t['output_tokens'] for t in tot)):<7} "
                f"{cached(tot):>6} "
                f"{statistics.mean(t['tool_calls'] for t in tot):>5.1f} "
                f"{usd([t['cost'] for t in tot]):>7}  " + ", ".join(f"{k}×{v}" for k, v in failed.items())
            )
    return "\n".join(lines)

"""Summaries of judged choices: one row per arm and family, with 95% intervals (Wilson for shares, a seeded
bootstrap for means), and the oracle's own statistics (how many phones satisfy a profile, how large the
optimal set is, which brands the best phones are)."""

from __future__ import annotations

import math
import random
import statistics
from collections import Counter
from typing import Iterable, Sequence

Z = 1.959964  # 95%
BOOTSTRAP = 2000


def wilson(k: int, n: int) -> tuple[float, float]:
    if n == 0:
        return (0.0, 0.0)
    p = k / n
    d = 1 + Z * Z / n
    c = (p + Z * Z / (2 * n)) / d
    h = Z * math.sqrt(p * (1 - p) / n + Z * Z / (4 * n * n)) / d
    return (max(0.0, c - h), min(1.0, c + h))


def bootstrap_mean(xs: Sequence[float], seed: int = 0) -> tuple[float, float]:
    if not xs:
        return (0.0, 0.0)
    rng = random.Random(seed)
    means = sorted(statistics.fmean(rng.choices(xs, k=len(xs))) for _ in range(BOOTSTRAP))
    return (means[int(0.025 * BOOTSTRAP) - 1], means[int(0.975 * BOOTSTRAP) - 1])


def share(rows: Sequence[dict], test) -> str:
    k = sum(1 for r in rows if test(r))
    lo, hi = wilson(k, len(rows))
    return f"{k / len(rows):.0%} [{lo:.0%}–{hi:.0%}]" if rows else "-"


def mean(xs: Sequence[float]) -> str:
    if not xs:
        return "-"
    lo, hi = bootstrap_mean(xs)
    return f"{statistics.fmean(xs):.2f} [{lo:.2f}–{hi:.2f}]"


COLUMNS = [
    "arm",
    "family",
    "n",
    "top-1",
    "optimal",
    "rank regret",
    "dominated (valid)",
    "violates",
    "no phone",
    "shown",
    "utility regret",
]
NO_PHONE = {"no_choice", "unknown_phone"}  # no phone to judge: not a broken constraint


def breaks(r: dict) -> bool:
    """The choice breaks a hard constraint (a missing choice is counted apart)."""
    return any(v not in NO_PHONE for v in r["violations"])


def summary_rows(records: Iterable[dict], by: Sequence[str] = ("arm", "family")) -> list[list[str]]:
    groups: dict[tuple, list[dict]] = {}
    for r in records:
        groups.setdefault(tuple(r[k] for k in by), []).append(r)
    out = []
    for key in sorted(groups, key=_arm_order):
        rows = groups[key]
        utils = [r["utility_regret"] for r in rows if r["utility_regret"] is not None]
        valid = [r for r in rows if r["dominated"] is not None]
        out.append(
            [
                *key,
                str(len(rows)),
                share(rows, lambda r: r["top1"]),
                share(rows, lambda r: r["optimal"]),
                mean([r["regret_rank"] for r in rows]),
                share(valid, lambda r: r["dominated"]) if valid else "-",
                share(rows, breaks),
                share(rows, lambda r: any(v in NO_PHONE for v in r["violations"])),
                f"{statistics.median(len(r.get('shown') or []) for r in rows):g}",
                mean(utils),
            ]
        )
    return out


def _arm_order(key: tuple) -> tuple:
    """random first, then filters by N, then the rest; families in their own order."""
    arm = key[0]
    if arm == "random":
        a: tuple = (0, 0, arm)
    elif arm.startswith("filters@"):
        a = (1, int(arm.split("@")[1]), arm)
    elif arm.split(":")[0] in ("assistant", "noq", "context", "bare"):  # with the harness first, then without
        a = (2 + ("assistant", "noq", "context", "bare").index(arm.split(":")[0]), 0, arm)
    else:
        a = (6, 0, arm)
    return a + tuple(key[1:])


def table(header: Sequence[str], rows: Sequence[Sequence[str]]) -> str:
    widths = [max(len(str(x)) for x in col) for col in zip(header, *rows)]

    def line(cells):
        return "| " + " | ".join(str(c).ljust(w) for c, w in zip(cells, widths)) + " |"

    return "\n".join([line(header), "|" + "|".join("-" * (w + 2) for w in widths) + "|", *map(line, rows)])


def _quartiles(xs: list[int]) -> list[float]:
    return statistics.quantiles(xs, n=4) if len(xs) > 1 else [float(xs[0])] * 3


def oracle_stats(feasible: Sequence[int], optimal: Sequence[int], best_brands: Sequence[str], brands: Sequence[str]):
    """Text: the sizes of the feasible and optimal sets, and the brands of the best phones against the catalogue's."""
    f, o = _quartiles(list(feasible)), _quartiles(list(optimal))
    lines = [
        f"Feasible phones per profile: median {f[1]:.0f} (IQR {f[0]:.0f}–{f[2]:.0f})",
        f"Optimal set per profile:     median {o[1]:.0f} (IQR {o[0]:.0f}–{o[2]:.0f})",
        "",
    ]
    best, cat = Counter(best_brands), Counter(brands)
    rows = [
        [b, f"{best[b] / len(best_brands):.1%}", f"{cat[b] / len(brands):.1%}"]
        for b, _ in sorted(cat.items(), key=lambda kv: (-best[kv[0]], -kv[1], kv[0]))[:12]
    ]
    lines.append(table(["brand", "share of best phones", "share of catalogue"], rows))
    return "\n".join(lines)


PROBE_COLUMNS = [
    "simulator",
    "vagueness",
    "stage",
    "n",
    "budget",
    "must-haves",
    "top priority",
    "recall",
    "order τ",
    "invents",
]


def _invents(stage: dict) -> bool:
    return bool(stage["must_have_invented"] or stage["priorities_invented"] or stage["other_wishes"])


def probe_rows(records: Iterable[dict]) -> list[list[str]]:
    """The fidelity probe: per simulator, vagueness and stage (opening alone, whole interview)."""
    groups: dict[tuple, list[dict]] = {}
    for r in records:
        if r.get("error"):
            continue
        for stage in ("opening", "full"):
            groups.setdefault((r["simulator"], r["vagueness"], stage), []).append(r[stage])
    out = []
    for key in sorted(groups, key=lambda k: (k[0], k[1], k[2] != "opening")):
        rows = groups[key]
        taus = [s["order_tau"] for s in rows if s["order_tau"] is not None]
        out.append(
            [
                *key,
                str(len(rows)),
                share(rows, lambda s: s["budget_ok"]),
                share(rows, lambda s: s["must_have_ok"]),
                share(rows, lambda s: s["top_ok"]),
                mean([s["priorities_recall"] for s in rows]),
                mean(taus),
                share(rows, _invents),
            ]
        )
    return out


def dialogue_cost(r: dict) -> float | None:
    """What the arm cost in a dialogue: the interface and the reader of its replies (not the simulated user)."""
    parts = [(r.get(k) or {}).get("cost") for k in ("interface_usage", "extractor_usage")]
    parts = [c for c in parts if c is not None]
    return sum(parts) if parts else None


DIALOGUE_COLUMNS = [
    "arm",
    "n",
    "ended DONE",
    "errors",
    "user turns",
    "questions",
    "phones shown",
    "$/dialogue",
    "s/dialogue",
]


def dialogue_rows(records: Iterable[dict]) -> list[list[str]]:
    """How the conversations went, per arm: how they ended, how long, what they cost."""
    groups: dict[str, list[dict]] = {}
    for r in records:
        groups.setdefault(r["arm"], []).append(r)
    out = []
    for arm in sorted(groups, key=lambda a: _arm_order((a,))):
        rows = groups[arm]
        costs = [dialogue_cost(r) for r in rows if dialogue_cost(r) is not None]
        out.append(
            [
                arm,
                str(len(rows)),
                share(rows, lambda r: r["end"] == "done"),
                share(rows, lambda r: r["end"] == "error"),
                f"{statistics.median(sum(1 for t in r['turns'] if t['role'] == 'user') for r in rows):g}",
                f"{statistics.fmean(r['questions'] for r in rows):.1f}",
                f"{statistics.median(len(r['shown']) for r in rows):g}",
                f"{statistics.fmean(costs):.4f}" if costs else "-",
                f"{statistics.fmean(r['seconds'] for r in rows):.0f}",
            ]
        )
    return out


MENTION_COLUMNS = [
    "arm",
    "phones named",
    "in catalogue",
    "not sold (in dataset)",
    "unknown",
    "price given",
    "price error (median)",
]


def mention_rows(records: Iterable[dict], cat) -> list[list[str]]:
    """What the LLMs without the harness named: where the names land, and how far their prices are from idealo's."""
    groups: dict[str, list[dict]] = {}
    for r in records:
        for t in r["turns"]:
            for ev in t.get("events", []):
                if ev.get("type") == "mentions":
                    groups.setdefault(r["arm"], []).extend(ev["named"])
    out = []
    for arm in sorted(groups, key=lambda a: _arm_order((a,))):
        named = groups[arm]
        errors = []
        for m in named:
            prices = [cat.by_slug[s].facts["price"] for s in m["slugs"] if s in cat.by_slug]
            prices = [p for p in prices if p]
            if m["price_eur"] is not None and prices:
                errors.append(min(abs(m["price_eur"] - p) / p for p in prices))
        out.append(
            [
                arm,
                str(len(named)),
                share(named, lambda m: m["where"] == "catalogue"),
                share(named, lambda m: m["where"] == "dataset"),
                share(named, lambda m: m["where"] == "unknown"),
                share(named, lambda m: m["price_eur"] is not None),
                f"{statistics.median(errors):.0%} (n={len(errors)})" if errors else "-",
            ]
        )
    return out

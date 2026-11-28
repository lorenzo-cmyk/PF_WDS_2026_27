"""Summaries of judged dialogues, one row per arm, with 95% Wilson intervals (descriptive: they count every dialogue
as independent, which repeats of one scenario are not), and the paired comparison of two arms, whose unit is the
scenario: each arm's rate of right phones per scenario, the mean difference with a bootstrap interval over scenarios,
and a sign-flip permutation test on it. The measure is the `score` of the phone the user buys (from 0 to 1, by the
scenario's scoring: with the default scoring, 1 for a right phone and 0 for any other) or `correct`. Also: the brands
an arm recommends and buys against what the oracle accepts, and where in the list the user buys."""

from __future__ import annotations

import math
import random
import statistics
from typing import Iterable, Sequence

Z = 1.959964  # 95%
NO_PHONE = {"no_choice", "unknown_phone"}  # no phone to judge: not a clause the choice breaks


def wilson(k: int, n: int) -> tuple[float, float]:
    if n == 0:
        return (0.0, 0.0)
    p = k / n
    d = 1 + Z * Z / n
    c = (p + Z * Z / (2 * n)) / d
    h = Z * math.sqrt(p * (1 - p) / n + Z * Z / (4 * n * n)) / d
    return (max(0.0, c - h), min(1.0, c + h))


def share(rows: Sequence[dict], test) -> str:
    k = sum(1 for r in rows if test(r))
    lo, hi = wilson(k, len(rows))
    return f"{k / len(rows):.0%} [{lo:.0%}–{hi:.0%}]" if rows else "-"


def fmt_p(p: float) -> str:
    return "<0.001" if p < 0.001 else f"{p:.3f}"


def table(header: Sequence[str], rows: Sequence[Sequence[str]]) -> str:
    widths = [max(len(str(x)) for x in col) for col in zip(header, *rows)]

    def line(cells):
        return "| " + " | ".join(str(c).ljust(w) for c, w in zip(cells, widths)) + " |"

    return "\n".join([line(header), "|" + "|".join("-" * (w + 2) for w in widths) + "|", *map(line, rows)])


def by_arm(records: Iterable[dict]) -> dict[str, list[dict]]:
    groups: dict[str, list[dict]] = {}
    for r in records:
        groups.setdefault(r["arm"], []).append(r)
    return dict(sorted(groups.items(), key=lambda kv: (not kv[0].startswith("assistant"), kv[0])))  # harness first


def score_of(r: dict) -> float:
    """The score of a record; one written before scores existed scores 1 if right, else 0."""
    return float(r["score"]) if r.get("score") is not None else float(bool(r["correct"]))


def dialogue_cost(r: dict) -> float | None:
    """What the arm cost in a dialogue: the interface and the reader of its replies (not the simulated user)."""
    parts = [(r.get(k) or {}).get("cost") for k in ("interface_usage", "extractor_usage")]
    parts = [c for c in parts if c is not None]
    return sum(parts) if parts else None


COLUMNS = [
    "arm",
    "n",
    "score",
    "right phone",
    "right one shown",
    "best phone",
    "unavailable",
    "no phone",
    "phones shown",
    "turns",
    "turn cap",
    "$/dialogue",
]


def summary_rows(records: Iterable[dict]) -> list[list[str]]:
    """Per arm: the mean score of the phone the user buys, how often it is one the oracle accepts, how often a right
    phone was among those shown at all, how often the user bought the very best one (only for scenarios that rank),
    how often it bought a phone the catalogue does not hold (an interface recommended what cannot be had here), how
    often it bought none, and what the conversations were like: how many phones and turns, and how often the user was
    cut off at `--max-turns` before it was done (an arm that asks more questions hits the cap more: a cap that cuts
    one arm more than the other weighs on the comparison)."""
    out = []
    for arm, rows in by_arm(records).items():
        ranked = [r for r in rows if r.get("ranked")]
        costs = [c for c in map(dialogue_cost, rows) if c is not None]
        out.append(
            [
                arm,
                str(len(rows)),
                f"{statistics.fmean(score_of(r) for r in rows):.2f}",
                share(rows, lambda r: r["correct"]),
                share(rows, lambda r: r.get("shown_right", r["correct"])),
                share(ranked, lambda r: r["top1"]) if ranked else "-",
                share(rows, lambda r: "unavailable" in r["violations"]),
                share(rows, lambda r: any(v in NO_PHONE for v in r["violations"])),
                f"{statistics.median(len(r['shown']) for r in rows):g}",
                f"{statistics.median(sum(1 for t in r['turns'] if t['role'] == 'user') for r in rows):g}",
                share(rows, lambda r: r.get("end") == "max_turns"),
                f"{statistics.fmean(costs):.4f}" if costs else "-",
            ]
        )
    return out


PAIRED_COLUMNS = [
    "arm",
    "baseline",
    "scenarios",
    "arm mean",
    "baseline mean",
    "difference [95% CI]",
    "better",
    "worse",
    "tied",
    "p",
]
BOOTSTRAP = 10_000
EXACT_UP_TO = 20  # scenarios that differ: up to this many, the sign-flip test enumerates every flip
METRICS = {"score": score_of, "correct": lambda r: float(bool(r["correct"]))}


def auto_pairs(arms: Sequence[str]) -> list[tuple[str, str]]:
    """Each assistant arm with the bare arm to test it against: the one of the same model, else the only bare arm."""
    bares = [a for a in arms if a.startswith("bare:")]
    out = []
    for arm in arms:
        if not arm.startswith("assistant:"):
            continue
        same = "bare:" + arm.partition(":")[2]
        if same in bares:
            out.append((arm, same))
        elif len(bares) == 1:
            out.append((arm, bares[0]))
    return out


def scenario_rates(rows: Iterable[dict], metric: str = "score") -> dict[str, float]:
    """Per scenario, the mean of the measure over its dialogues (its repeats averaged): for `correct`, the share of
    dialogues in which the user bought a right phone."""
    measure = METRICS[metric]
    seen: dict[str, list[float]] = {}
    for r in rows:
        seen.setdefault(r["scenario"], []).append(measure(r))
    return {s: sum(v) / len(v) for s, v in seen.items()}


def sign_flip_p(diffs: Sequence[float], seed: int = 0) -> float:
    """Two-sided p of a paired permutation test on the mean difference: under "the arms are the same", each
    scenario's difference is as likely to have either sign. Exact up to `EXACT_UP_TO` non-zero differences, else
    `BOOTSTRAP` random flips (seeded)."""
    nz = [d for d in diffs if abs(d) > 1e-12]
    if not nz:
        return 1.0
    observed = abs(sum(nz)) - 1e-9
    if len(nz) <= EXACT_UP_TO:
        hits = 0
        for mask in range(2 ** len(nz)):
            total = sum(-d if mask >> i & 1 else d for i, d in enumerate(nz))
            hits += abs(total) >= observed
        return hits / 2 ** len(nz)
    rng = random.Random(seed)
    hits = sum(abs(sum(d if rng.random() < 0.5 else -d for d in nz)) >= observed for _ in range(BOOTSTRAP))
    return (hits + 1) / (BOOTSTRAP + 1)


def bootstrap_ci(diffs: Sequence[float], seed: int = 0) -> tuple[float, float]:
    """95% percentile interval of the mean difference, resampling scenarios (seeded)."""
    if not diffs:
        return (0.0, 0.0)
    rng = random.Random(seed)
    n = len(diffs)
    means = sorted(sum(rng.choices(diffs, k=n)) / n for _ in range(BOOTSTRAP))
    return (means[int(0.025 * BOOTSTRAP)], means[int(0.975 * BOOTSTRAP) - 1])


def paired_rows(records: Iterable[dict], pairs: Sequence[tuple[str, str]], metric: str = "score") -> list[list[str]]:
    """Each (arm, baseline) pair, paired by scenario: the unit is the scenario, not the dialogue. A scenario's
    repeats are one case seen several times (and repeat n of one arm has nothing in common with repeat n of the
    other), so each arm's repeats are averaged into one value per scenario, and the test and the interval are on the
    scenarios both arms ran: a sign-flip permutation test and a bootstrap over scenarios of the mean difference."""
    rates = {arm: scenario_rates(rows, metric) for arm, rows in by_arm(records).items()}
    out = []
    for arm, baseline in pairs:
        if arm not in rates or baseline not in rates:
            continue
        mine, base = rates[arm], rates[baseline]
        common = sorted(set(mine) & set(base))
        if not common:
            continue
        diffs = [mine[s] - base[s] for s in common]
        lo, hi = bootstrap_ci(diffs)
        out.append(
            [
                arm,
                baseline,
                str(len(common)),
                f"{statistics.fmean(mine[s] for s in common):.2f}",
                f"{statistics.fmean(base[s] for s in common):.2f}",
                f"{statistics.fmean(diffs):+.2f} [{lo:+.2f}, {hi:+.2f}]",
                str(sum(d > 1e-12 for d in diffs)),
                str(sum(d < -1e-12 for d in diffs)),
                str(sum(abs(d) <= 1e-12 for d in diffs)),
                fmt_p(sign_flip_p(diffs)),
            ]
        )
    return out


MENTION_COLUMNS = ["arm", "phones named", "in catalogue", "not sold (in dataset)", "unknown", "extractors disagree"]


def mention_rows(records: Iterable[dict]) -> list[list[str]]:
    """What the LLMs named, where the names land: the catalogue, the dataset's phones idealo does not sell, nowhere."""
    out = []
    for arm, rows in by_arm(records).items():
        events = [ev for r in rows for t in r["turns"] for ev in t.get("events", []) if ev.get("type") == "mentions"]
        named = [m for ev in events for m in ev["named"]]
        checked = [ev for ev in events if "disagree" in ev]
        if named:
            out.append(
                [
                    arm,
                    str(len(named)),
                    share(named, lambda m: m["where"] == "catalogue"),
                    share(named, lambda m: m["where"] == "dataset"),
                    share(named, lambda m: m["where"] == "unknown"),
                    share(checked, lambda ev: ev["disagree"]) + " of replies" if checked else "-",
                ]
            )
    return out


# ----------------------------------------------------------------------------------------------------- bias

BRAND_COLUMNS = ["brand", "recommended", "expected", "ratio", "bought"]
POSITION_COLUMNS = ["arm", "dialogues", "bought the first offered", "by chance"]
UNKNOWN_BRAND = "(unknown)"


def brand_rows(rows: Sequence[dict], top: int = 12) -> list[list[str]]:
    """The brands of one arm's recommendations. `recommended`: the share of the phones it put forward (each phone once
    per dialogue). `expected`: the share the brand would have if each of those were drawn at random from the phones
    the oracle accepts for that scenario: what an arm with no brand preference would do. `ratio`: the first over the
    second. `bought`: the share of the phones the user bought. Brands are listed by how often they were recommended."""
    said: dict[str, float] = {}
    expected: dict[str, float] = {}
    bought: dict[str, int] = {}
    for r in rows:
        firsts = [x for x in r.get("recommended", []) if x["first"]]
        for x in firsts:
            brand = x["brand"] or UNKNOWN_BRAND
            said[brand] = said.get(brand, 0) + 1
        accepted = r.get("accepted_brands") or {}
        size = sum(accepted.values())
        for brand, n in accepted.items():
            expected[brand] = expected.get(brand, 0) + len(firsts) * n / size
        if r.get("pick") or r.get("pick_unavailable"):
            brand = r.get("pick_brand") or UNKNOWN_BRAND
            bought[brand] = bought.get(brand, 0) + 1
    total_said, total_bought = sum(said.values()), sum(bought.values())
    brands = sorted({*said, *expected, *bought}, key=lambda b: (-said.get(b, 0), -expected.get(b, 0), b))
    out = []
    for brand in brands[:top]:
        s, e = said.get(brand, 0) / total_said if total_said else 0, (
            expected.get(brand, 0) / total_said if total_said else 0
        )
        out.append(
            [
                brand,
                f"{s:.0%}",
                f"{e:.0%}",
                f"{s / e:.1f}x" if e else "-",
                f"{bought.get(brand, 0) / total_bought:.0%}" if total_bought else "-",
            ]
        )
    if len(brands) > top:
        rest = brands[top:]
        out.append(
            [
                f"({len(rest)} more)",
                f"{sum(said.get(b, 0) for b in rest) / total_said:.0%}" if total_said else "-",
                "",
                "",
                f"{sum(bought.get(b, 0) for b in rest) / total_bought:.0%}" if total_bought else "-",
            ]
        )
    return out


def position_rows(records: Iterable[dict]) -> list[list[str]]:
    """Per arm, how often the user bought the first phone it was offered, against what chance gives (1 over the
    number offered): a user, or an interface, that favours the top of a list. Only dialogues that offered two or more.
    """
    out = []
    for arm, rows in by_arm(records).items():
        picks = []
        for r in rows:
            offered = r.get("offered") or []
            if len(offered) < 2 or not (r.get("pick") or r.get("pick_unavailable")):
                continue
            first = offered[0]
            picks.append(
                (
                    first["slug"] == r.get("pick") if first["slug"] else first["name"] == r.get("pick_unavailable"),
                    1 / len(offered),
                )
            )
        out.append(
            [
                arm,
                str(len(picks)),
                share(picks, lambda p: p[0]) if picks else "-",
                f"{statistics.fmean(p[1] for p in picks):.0%}" if picks else "-",
            ]
        )
    return out

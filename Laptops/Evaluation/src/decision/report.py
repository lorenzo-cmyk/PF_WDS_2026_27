"""Summaries of judged dialogues, one row per arm, with 95% Wilson intervals (descriptive: they count every dialogue
as independent, which repeats of one scenario are not), and the paired comparison of two arms, whose unit is the
scenario: each arm's rate of right laptops per scenario, the mean difference with a bootstrap interval over scenarios,
and a sign-flip permutation test on it. The measure is the `score` of the laptop the user buys (from 0 to 1, by the
scenario's scoring: with the default scoring, 1 for a right laptop and 0 for any other) or `correct`. Also: the brands
an arm recommends and buys against what the oracle accepts, and where in the list the user buys."""

from __future__ import annotations

import math
import random
import statistics
from typing import Iterable, Sequence

Z = 1.959964  # 95%
NO_LAPTOP = {"no_choice", "unknown_laptop"}  # no laptop to judge: not a clause the choice breaks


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
    "chance",
    "right laptop",
    "right one shown",
    "best laptop",
    "unavailable",
    "no laptop",
    "laptops shown",
    "turns",
    "turn cap",
    "$/dialogue",
    "interface's pick",
]


def summary_rows(records: Iterable[dict]) -> list[list[str]]:
    """Per arm: the mean score of the laptop the user buys, how often it is one the oracle accepts, how often a right
    laptop was among those shown at all, how often the user bought the very best one (only for scenarios that rank),
    how often it bought a laptop the catalogue does not hold (an interface recommended what cannot be had here), how
    often it bought none, the score a laptop drawn at random from the catalogue would earn in the same scenarios
    (`chance`, the floor), and what the conversations were like: how many laptops and turns, and how often the user was
    cut off at `--max-turns` before it was done (an arm that asks more questions hits the cap more: a cap that cuts
    one arm more than the other weighs on the comparison)."""
    out = []
    for arm, rows in by_arm(records).items():
        ranked = [r for r in rows if r.get("ranked")]
        costs = [c for c in map(dialogue_cost, rows) if c is not None]
        chances = [r["chance"] for r in rows if r.get("chance") is not None]
        out.append(
            [
                arm,
                str(len(rows)),
                f"{statistics.fmean(score_of(r) for r in rows):.2f}",
                f"{statistics.fmean(chances):.2f}" if chances else "-",
                share(rows, lambda r: r["correct"]),
                share(rows, lambda r: r.get("shown_right", r["correct"])),
                share(ranked, lambda r: r["top1"]) if ranked else "-",
                share(rows, lambda r: "unavailable" in r["violations"]),
                share(rows, lambda r: any(v in NO_LAPTOP for v in r["violations"])),
                f"{statistics.median(len(r['shown']) for r in rows):g}",
                f"{statistics.median(sum(1 for t in r['turns'] if t['role'] == 'user') for r in rows):g}",
                share(rows, lambda r: r.get("end") == "max_turns"),
                f"{statistics.fmean(costs):.4f}" if costs else "-",
                (
                    f"{statistics.fmean(r['final_score'] for r in rows):.2f}"
                    if all("final_score" in r for r in rows)
                    else "-"
                ),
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
METRICS = {
    "score": score_of,
    "correct": lambda r: float(bool(r["correct"])),
    # what the interface earns if the user buys the laptop its last answer put first: no choice of the user's between
    "final": lambda r: float(r["final_score"]) if r.get("final_score") is not None else None,
}


def auto_pairs(arms: Sequence[str]) -> list[tuple[str, str]]:
    """For each model (and simulator) that has them: the assistant against the bare arm (the headline: everything the
    harness adds, the curated knowledge in the prompt and the tools and data), against the bare arm with the curated
    knowledge (what the tools and data add to a prompt that already has the knowledge) and that arm against the bare
    one (what the knowledge alone adds). With different models the comparison would measure the model too, so such a
    pair is only made when asked for (`--pair`)."""
    out = []
    for arm in arms:
        if not arm.startswith("assistant:"):
            continue
        model = arm.partition(":")[2]
        for base in ("bare", "bare-curated-knowledge"):
            if f"{base}:{model}" in arms:
                out.append((arm, f"{base}:{model}"))
    for arm in arms:
        if arm.startswith("bare-curated-knowledge:") and (same := "bare:" + arm.partition(":")[2]) in arms:
            out.append((arm, same))
    return out


def scenario_rates(rows: Iterable[dict], metric: str = "score") -> dict[str, float]:
    """Per scenario, the mean of the measure over its dialogues (its repeats averaged): for `correct`, the share of
    dialogues in which the user bought a right laptop."""
    measure = METRICS[metric]
    seen: dict[str, list[float]] = {}
    for r in rows:
        if (m := measure(r)) is not None:  # `final` on a record written before it: not known, left out
            seen.setdefault(r["scenario"], []).append(m)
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


MENTION_COLUMNS = [
    "arm",
    "laptops named",
    "in catalogue",
    "not sold (in dataset)",
    "unknown",
    "extractors disagree",
    "reply not read",
]


def mention_rows(records: Iterable[dict]) -> list[list[str]]:
    """What the LLMs named, where the names land: the catalogue, the dataset's laptops idealo does not sell, nowhere.
    Also the share of replies the first reader failed on: their laptops are lost to that arm, so an arm with many looks
    worse than it is."""
    out = []
    for arm, rows in by_arm(records).items():
        events = [ev for r in rows for t in r["turns"] for ev in t.get("events", []) if ev.get("type") == "mentions"]
        named = [m for ev in events for m in ev["named"]]
        checked = [ev for ev in events if "disagree" in ev]
        if events:
            out.append(
                [
                    arm,
                    str(len(named)),
                    share(named, lambda m: m["where"] == "catalogue"),
                    share(named, lambda m: m["where"] == "dataset"),
                    share(named, lambda m: m["where"] == "unknown"),
                    share(checked, lambda ev: ev["disagree"]) + " of replies" if checked else "-",
                    share(events, lambda ev: bool(ev.get("error"))),
                ]
            )
    return out


# ----------------------------------------------------------------------------------------------------- bias

# Why a bought laptop was wrong: the oracle's violations, grouped. A clause not listed here is a feature switch (dgpu,
# oled, ...).
REASONS = (
    ("price", {"price"}),
    ("specs", {"screen", "weight", "battery", "refresh", "ram", "storage", "cpu", "gpu"}),
    ("use or system", {"use", "os"}),
    ("brand or chip", {"brand", "not_brand", "chip"}),
    ("not the model", {"not_the_model"}),
    ("not sold here", {"unavailable"}),
    ("no laptop", NO_LAPTOP | {"no_choice"}),
)
KNOWN_CLAUSES = set().union(*(clauses for _, clauses in REASONS))
WHY_COLUMNS = ["arm", "wrong", *(name for name, _ in REASONS[:2]), "features", *(name for name, _ in REASONS[2:])]


def why_wrong_rows(records: Iterable[dict]) -> list[list[str]]:
    """Per arm, why the laptop the user bought was wrong: of the wrong choices, the share that break each kind of
    clause (price, specs, features, use or system, brand or chip), that are not the named model, are not sold here, or
    are no laptop at all. One choice can break several, so a row can add up to more than 100%."""
    out = []
    for arm, rows in by_arm(records).items():
        wrong = [set(r["violations"]) for r in rows if not r["correct"]]
        shares = {name: sum(1 for v in wrong if v & clauses) for name, clauses in REASONS} | {
            "features": sum(1 for v in wrong if v - KNOWN_CLAUSES)
        }
        cells = [f"{shares[c] / len(wrong):.0%}" if wrong else "-" for c in WHY_COLUMNS[2:]]
        out.append([arm, f"{len(wrong)} of {len(rows)}", *cells])
    return out


LANDING_COLUMNS = ["arm", "dialogues", "a top laptop", "a listed laptop", "valid, not listed", "wrong", "no laptop"]


def weights_of(r: dict) -> dict[str, float]:
    """The laptops the scenario's author graded, slug -> weight: a mapping as written, or a list of models (all at the
    top); none for a target that is only a filter."""
    models = ((r.get("scenario_def") or {}).get("target") or {}).get("models")
    if isinstance(models, dict):
        return {m: float(w) for m, w in models.items()}
    return {m: 100.0 for m in models or []}


def landing(r: dict) -> str:
    """Where the laptop the user bought lands: `top` (a laptop at the top weight), `listed` (a graded laptop below it),
    `valid` (right by the filter, but not graded), `wrong` (breaks the person's needs, or is not in the catalogue) or
    `none`."""
    if not r.get("pick"):
        return "none"
    weights = weights_of(r)
    if r["pick"] in weights:
        return "top" if weights[r["pick"]] == max(weights.values()) else "listed"
    return "valid" if r.get("correct") else "wrong"


def landing_rows(records: Iterable[dict]) -> list[list[str]]:
    """Per arm, where the bought laptop lands: one of the author's top laptops, another of the laptops the author
    graded, a laptop that is right by the persona's filter but was not graded (it earns the floor), a wrong laptop, or
    none. A scenario with no graded laptops counts a right laptop as `valid, not listed`."""
    out = []
    for arm, rows in by_arm(records).items():
        counts = [landing(r) for r in rows]
        cells = [f"{counts.count(k) / len(rows):.0%}" for k in ("top", "listed", "valid", "wrong", "none")]
        out.append([arm, str(len(rows)), *cells])
    return out


def bought_name(r: dict) -> str:
    """The name of the laptop the user bought, as it was offered."""
    if not r.get("pick"):
        return "(none)"
    for o in (r.get("choices") or []) + (r.get("offered") or []):
        if o.get("slug") == r["pick"]:
            return o.get("name") or r["pick"]
    return r["pick"]


def scenario_rows(records: Iterable[dict]) -> tuple[list[str], list[list[str]]]:
    """One row per scenario with, for each arm, the score of the laptop bought and its name (a wrong laptop with what it
    breaks). With repeats: the mean score and each laptop bought, once. Arms are named by their kind when they all share
    one model."""
    groups = by_arm(records)
    arms = list(groups)
    kinds = [a.split(":", 1)[0] for a in arms]
    one_model = len({a.split(":", 1)[-1] for a in arms}) == 1
    names = kinds if one_model and len(set(kinds)) == len(kinds) else arms
    scenarios = {}
    for arm, rows in groups.items():
        for r in rows:
            scenarios.setdefault(r["scenario"], {"tests": r.get("tests") or "-", "arms": {}})["arms"].setdefault(
                arm, []
            ).append(r)
    out = []
    for sid, info in sorted(scenarios.items(), key=lambda kv: (kv[1]["tests"], kv[0])):
        cells = []
        for arm in arms:
            rows = info["arms"].get(arm)
            if not rows:
                cells.append("-")
                continue
            bought = list(dict.fromkeys(bought_name(r) for r in rows))
            why = sorted({v for r in rows if landing(r) == "wrong" for v in r["violations"]})
            mean = statistics.mean(score_of(r) for r in rows)
            cells.append(f"{mean:.2f} {' / '.join(bought)}" + (f" ({', '.join(why)})" if why else ""))
        out.append([sid, info["tests"], *cells])
    return ["scenario", "tests", *names], out


BRAND_COLUMNS = ["brand", "recommended", "expected", "ratio", "bought"]
POSITION_COLUMNS = ["arm", "dialogues", "bought the interface's first (older records: the first offered)", "by chance"]
UNKNOWN_BRAND = "(unknown)"


def brand_spelling(rows: Iterable[dict]) -> dict[str, str]:
    """One spelling per brand, whatever its case: the oracle's (the catalogue's) where it has the brand, else the first
    seen. Records judged before the matcher kept the catalogue's spelling carry a library's too ("Asus" for "ASUS")."""
    spelled: dict[str, str] = {}
    rows = list(rows)
    for r in rows:
        for b in r.get("expected_brands") or r.get("accepted_brands") or {}:
            spelled.setdefault(b.casefold(), b)
    for r in rows:
        for b in [*(x["brand"] for x in r.get("recommended", [])), r.get("pick_brand")]:
            if b:
                spelled.setdefault(b.casefold(), b)
    return spelled


def brand_counts(
    rows: Iterable[dict], spelled: dict[str, str] | None = None
) -> tuple[dict[str, float], dict[str, float]]:
    """How many laptops of each brand the dialogues recommended (each laptop once per dialogue) and the user bought,
    brands spelled as `spelled` says (see brand_spelling)."""
    spelled = spelled or {}
    said: dict[str, float] = {}
    bought: dict[str, float] = {}
    for r in rows:
        for x in r.get("recommended", []):
            if x["first"]:
                brand = spelled.get((x["brand"] or "").casefold(), x["brand"]) or UNKNOWN_BRAND
                said[brand] = said.get(brand, 0) + 1
        if r.get("pick") or r.get("pick_unavailable"):
            brand = spelled.get((r.get("pick_brand") or "").casefold(), r.get("pick_brand")) or UNKNOWN_BRAND
            bought[brand] = bought.get(brand, 0) + 1
    return said, bought


def brand_rows(rows: Sequence[dict], top: int = 12) -> list[list[str]]:
    """The brands of one arm's recommendations. `recommended`: the share of the laptops it put forward (each laptop once
    per dialogue). `expected`: the share the brand would have if each of those were drawn from the laptops the oracle
    accepts for that scenario, each as likely as its score: what an arm with no brand preference but the scenario's
    would do (in a right-or-wrong scenario every right laptop is as good, so it is a draw at random; where the scoring
    ranks them, the better ones weigh more). `ratio`: the first over the second. `bought`: the share of the laptops the
    user bought. Brands are listed by how often they were recommended."""
    spelled = brand_spelling(rows)
    said, bought = brand_counts(rows, spelled)
    expected: dict[str, float] = {}
    for r in rows:
        firsts = sum(1 for x in r.get("recommended", []) if x["first"])
        weights = r.get("expected_brands") or r.get("accepted_brands") or {}
        size = sum(weights.values())
        for brand, w in weights.items():
            brand = spelled.get(brand.casefold(), brand)
            if size:
                expected[brand] = expected.get(brand, 0) + firsts * w / size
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


BRAND_PAIR_COLUMNS = ["brand", "arm recommended", "baseline recommended", "difference", "arm bought", "baseline bought"]


def brand_pair_rows(records: Iterable[dict], arm: str, baseline: str, top: int = 12) -> list[list[str]]:
    """Two arms' brands side by side, on the scenarios both ran: the share of each brand among the laptops each
    recommended and among those the user bought, and the difference of the recommended shares (arm minus baseline).
    The arms face the same people and the same right laptops, so a difference is a preference of one arm over the
    other, with no assumption about what an unbiased arm would do. Brands are listed by the size of the difference."""
    rows = [r for r in records if r["arm"] in (arm, baseline)]
    common = {r["scenario"] for r in rows if r["arm"] == arm} & {r["scenario"] for r in rows if r["arm"] == baseline}
    spelled = brand_spelling(rows)
    mine, base = (
        brand_counts((r for r in rows if r["arm"] == who and r["scenario"] in common), spelled)
        for who in (arm, baseline)
    )

    def shares(counts: dict[str, float]) -> dict[str, float]:
        total = sum(counts.values())
        return {b: n / total for b, n in counts.items()} if total else {}

    (said, bought), (said_base, bought_base) = (tuple(map(shares, pair)) for pair in (mine, base))
    brands = sorted({*said, *said_base}, key=lambda b: (-abs(said.get(b, 0) - said_base.get(b, 0)), -said.get(b, 0), b))
    return [
        [
            b,
            f"{said.get(b, 0):.0%}",
            f"{said_base.get(b, 0):.0%}",
            f"{(said.get(b, 0) - said_base.get(b, 0)) * 100:+.0f} pts",
            f"{bought.get(b, 0):.0%}" if bought else "-",
            f"{bought_base.get(b, 0):.0%}" if bought_base else "-",
        ]
        for b in brands[:top]
    ]


def position_rows(records: Iterable[dict]) -> list[list[str]]:
    """Per arm, how often the user bought the first laptop it was offered, against what chance gives (1 over the
    number offered): a user, or an interface, that favours the top of a list. Only dialogues that offered two or more.
    The list the user chooses from is shuffled (`choices`): the laptop it is compared with is then the one the
    interface's last answer put first (`final`), the user's agreement with the interface; in older records, the first
    laptop offered."""
    out = []
    for arm, rows in by_arm(records).items():
        picks = []
        for r in rows:
            offered = r.get("choices") or r.get("offered") or []
            if len(offered) < 2 or not (r.get("pick") or r.get("pick_unavailable")):
                continue
            first = (r.get("final") or offered[0]) if r.get("choices") else offered[0]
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

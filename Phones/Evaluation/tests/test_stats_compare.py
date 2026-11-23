import json
import subprocess
from types import SimpleNamespace

import pytest

from src.decision import cli, profiles, stats
from src.decision.profiles import Profile

from .conftest import acme_matcher, catalogue


def test_mcnemar():
    assert stats.mcnemar(10, 2) == pytest.approx(0.0386, abs=1e-4)
    assert stats.mcnemar(0, 0) == 1.0 and stats.mcnemar(5, 5) == 1.0
    assert stats.mcnemar(0, 15) < 0.001


def test_wilcoxon():
    a = [1.83, 0.5, 1.62, 2.48, 1.68, 1.88, 1.55, 3.06, 1.3]
    b = [0.878, 0.647, 0.598, 2.05, 1.06, 1.29, 1.06, 3.14, 1.29]
    p, n = stats.wilcoxon([x - y for x, y in zip(a, b)])
    assert n == 9 and p == pytest.approx(0.0391, abs=1e-4)  # the exact value (R's wilcox.test: 0.03906)
    assert stats.wilcoxon([0, 0]) == (1.0, 0)
    p, n = stats.wilcoxon([0.5, -0.5, 0.5, -0.5])  # ties, balanced: no evidence
    assert n == 4 and p == 1.0
    assert stats.wilcoxon([0.1]) == (1.0, 1)  # one pair: z below zero, p capped


def rec(arm, profile, top1, regret):
    return {"arm": arm, "profile": profile, "top1": top1, "regret_rank": regret}


def test_paired_rows():
    rs = [rec("base", f"p{i}", True, 0.0) for i in range(12)]
    rs += [rec("other", f"p{i}", i < 2, 0.3 if i >= 2 else 0.0) for i in range(12)]
    rs += [rec("lonely", "zzz", True, 0.0)]
    rows = stats.paired_rows(rs, "base")
    assert len(rows) == 1
    arm, vs, n, t1, vt1, only_a, only_b, p, delta, wp = rows[0]
    assert (arm, vs, n, t1, vt1, only_a, only_b) == ("other", "base", "12", "17%", "100%", "0", "10")
    assert p == "0.002" and delta == "+0.250" and wp.endswith("(10)")
    assert not stats.paired_rows(rs, "missing")
    assert stats.fmt_p(0.0001) == "<0.001"  # pylint: disable=protected-access


def test_stratified():
    ps = [
        Profile(id=f"p{i}", family=f, vagueness=v)
        for i, (f, v) in enumerate([(f, v) for _ in range(5) for f in profiles.FAMILIES for v in profiles.VAGUENESS])
    ]
    got = profiles.stratified(ps, 12)
    cells = {(p.family, p.vagueness) for p in got}
    assert len(got) == 12 and len(cells) == 6
    assert all(sum(1 for p in got if (p.family, p.vagueness) == c) == 2 for c in cells)
    assert len(profiles.stratified(ps[:3], 10)) == 3  # fewer profiles than asked: all of them


def test_select_and_git(tmp_path, monkeypatch):
    path = tmp_path / "p.jsonl"
    ps = [Profile(id=f"p{i}", family=profiles.FAMILIES[i % 3], vagueness=profiles.VAGUENESS[i % 2]) for i in range(12)]
    profiles.save(ps, path)

    a = SimpleNamespace(profiles=path, stratified=None, first=4)
    assert [p.id for p in cli.select(a)] == ["p0", "p1", "p2", "p3"]
    a.stratified = 6
    assert len(cli.select(a)) == 6
    a.stratified, a.first = None, None
    assert len(cli.select(a)) == 12
    assert cli.git_version() is None or isinstance(cli.git_version(), str)

    def fail(*args, **kwargs):
        raise subprocess.CalledProcessError(1, "git")

    monkeypatch.setattr(subprocess, "run", fail)
    assert cli.git_version() is None


def judged(arm, profile, top1, shown=("p29",)):
    return {
        "arm": arm,
        "profile": profile,
        "top1": top1,
        "optimal": top1,
        "regret_rank": 0.0 if top1 else 0.5,
        "dominated": False,
        "violations": [],
        "utility_regret": None,
        "shown": list(shown),
    }


def test_compare_command(tmp_path, capsys):
    path = tmp_path / "p.jsonl"
    profiles.save([Profile(id=f"p{i}", family="compensatory", vagueness="low") for i in range(3)], path)
    f1, f2 = tmp_path / "a.jsonl", tmp_path / "b.jsonl"
    f1.write_text("\n".join(json.dumps(judged("filters@5", f"p{i}", i == 0)) for i in range(3)) + "\n")
    rows = [judged("assistant:m", f"p{i}", True) for i in range(2)] + [{"arm": "x", "profile": "p0"}]
    f2.write_text("\n".join(map(json.dumps, rows)) + "\n")
    cli.main(["compare", str(f1), str(f2), "-p", str(path), "--baseline", "filters@5", "--by", "vagueness", "--common"])
    out = capsys.readouterr().out
    assert "| assistant:m" in out and "| low" in out and "McNemar p" in out
    cli.main(["compare", str(f1), "-p", str(path), "--arms", "filters@5"])
    assert "McNemar" not in capsys.readouterr().out


def test_rejudge_command(tmp_path, monkeypatch, big, capsys):
    cat = catalogue(big)
    monkeypatch.setattr(cli, "load_catalogue", lambda: (cat, {"phones": 30, "prices_snapshot": "x", "data_dir": "."}))
    monkeypatch.setattr(cli, "load_matcher", lambda c, m: acme_matcher(c))
    path = tmp_path / "p.jsonl"
    profiles.save([Profile(id="p0001", family="compensatory", vagueness="low", weights={"battery": 1.0})], path)
    old = {
        "arm": "bare:m",
        "profile": "p0001",
        "shown": ["p00", "p01"],
        "turns": [
            {
                "role": "interface",
                "events": [
                    {
                        "type": "mentions",
                        "items": [{"slug": "p00"}],
                        "named": [{"name": "Acme p29", "price_eur": None, "where": "unknown", "slugs": []}],
                    },
                    {"type": "meter", "slug": "p01"},
                ],
            }
        ],
    }
    inp = tmp_path / "in.jsonl"
    inp.write_text(json.dumps(old) + "\n" + json.dumps({"arm": "filters@1", "profile": "p0001"}) + "\n")
    out = tmp_path / "sub" / "out.jsonl"
    cli.main(["rejudge", str(inp), "-p", str(path), "-o", str(out)])
    first, second = [json.loads(x) for x in out.read_text().splitlines()]
    assert first["shown"] == ["p29"] and first["top1"]  # the name matched now, the meter no longer counts
    assert first["turns"][0]["events"][0]["named"][0]["where"] == "catalogue"
    assert second == {"arm": "filters@1", "profile": "p0001"}
    assert "2 records judged again" in capsys.readouterr().out


def test_recorder_meta(tmp_path):
    class A:
        fn, x = None, 1

    rec = cli.Recorder(tmp_path / "r.jsonl", 2, A())
    meta = json.loads((tmp_path / "r.meta.json").read_text())
    assert "started" in meta and "command" in meta and meta["args"] == {}
    rec.add({"a": 1}, "one")
    assert (tmp_path / "r.jsonl").read_text().strip() == '{"a": 1}'


def test_wilcoxon_near_ties_and_large_samples():
    # 2/15 - 1/15 and 1/15 - 0 differ in the last bit: still one tie, so the two rank alike
    p_tied, _ = stats.wilcoxon([2 / 15 - 1 / 15, 1 / 15 - 0, 0.5])
    p_same, _ = stats.wilcoxon([1 / 15, 1 / 15, 0.5])
    assert p_tied == p_same
    assert stats.wilcoxon([0.1] * 6)[0] == pytest.approx(2 / 64)  # all six one way: the exact two-sided p
    big = [0.1 * (i % 7 + 1) * (1 if i % 3 else -1) for i in range(40)]  # above EXACT_MAX: the normal approximation
    p, n = stats.wilcoxon(big)
    assert n == 40 and 0 < p <= 1
    assert stats.wilcoxon([0.2] * 40)[0] < 0.001


def compare_files(tmp_path, records):
    path = tmp_path / "p.jsonl"
    profiles.save([Profile(id=f"p{i}", family="compensatory", vagueness="low") for i in range(4)], path)
    f = tmp_path / "r.jsonl"
    f.write_text("\n".join(map(json.dumps, records)) + "\n")
    return path, f


def test_compare_leaves_out_errors_and_splits_simulators(tmp_path, capsys):
    rows = [judged("filters@5", f"p{i}", True) for i in range(4)]
    rows += [{**judged("assistant:m", f"p{i}", True), "simulator": "x/haiku", "end": "done"} for i in range(3)]
    rows += [{**judged("assistant:m", "p3", False), "simulator": "x/haiku", "end": "error"}]
    rows += [{**judged("assistant:m", f"p{i}", i < 2), "simulator": "y/opus", "end": "done"} for i in range(4)]
    path, f = compare_files(tmp_path, rows)
    cli.main(["compare", str(f), "-p", str(path), "--baseline", "assistant:m@opus"])
    cap = capsys.readouterr()
    assert "left out 1 dialogues that ended in an error (assistant:m 1)" in cap.err
    assert "| assistant:m@haiku" in cap.out and "| assistant:m@opus" in cap.out and "| 3 " in cap.out
    cli.main(["compare", str(f), "-p", str(path), "--keep-errors", "--arms", "assistant:m"])
    assert "left out" not in capsys.readouterr().err
    with pytest.raises(SystemExit, match="no arm 'assistant:m'"):
        cli.main(["compare", str(f), "-p", str(path), "--baseline", "assistant:m"])


def test_compare_refuses_the_same_run_twice(tmp_path):
    path, f = compare_files(tmp_path, [judged("filters@5", f"p{i}", True) for i in range(2)])
    with pytest.raises(SystemExit, match="appears twice"):
        cli.main(["compare", str(f), str(f), "-p", str(path)])


def test_agree_command(tmp_path, capsys):
    def r(sim, i, top1, slug, end="done"):
        return {**judged("assistant:m", f"p{i}", top1), "simulator": sim, "slug": slug, "end": end}

    rows = [r("a/opus", i, i < 3, f"s{i}") for i in range(4)]
    rows += [r("a/haiku", i, i < 3, f"s{i}" if i < 3 else "other") for i in range(4)]
    rows += [r("a/haiku", 0, False, None, end="error"), judged("filters@5", "p0", True)]
    rows = [x for x in rows if not (x.get("simulator") == "a/haiku" and x["profile"] == "p0" and x["end"] == "done")]
    rows.append(r("a/haiku", 0, True, "s0"))
    path, f = compare_files(tmp_path, rows)
    cli.main(["agree", str(f), "-p", str(path)])
    cap = capsys.readouterr()
    assert "left out 1 dialogues" in cap.err
    line = next(x for x in cap.out.splitlines() if x.startswith("| assistant:m"))
    cells = [c.strip() for c in line.strip("|").split("|")]
    assert cells[1:] == ["haiku", "opus", "4", "75%", "75%", "0", "75%", "1.000", "yes"]
    cli.main(["agree", str(f), "-p", str(path), "--min-same", "0.9", "--arms", "assistant:m"])
    assert "| no " in capsys.readouterr().out
    dup = tmp_path / "d.jsonl"
    dup.write_text(f.read_text() + json.dumps(r("a/opus", 0, True, "s0")) + "\n")
    with pytest.raises(SystemExit, match="appears twice"):
        cli.main(["agree", str(dup), "-p", str(path)])
    solo = tmp_path / "s.jsonl"
    solo.write_text(json.dumps(r("a/opus", 0, True, "s0")) + "\n")
    with pytest.raises(SystemExit, match="two simulated users"):
        cli.main(["agree", str(solo), "-p", str(path)])


def test_recorder_resume(tmp_path, capsys):
    path = tmp_path / "r.jsonl"
    path.write_text(json.dumps({"k": 1, "end": "done"}) + "\n" + json.dumps({"k": 2, "end": "error"}) + "\n")
    (tmp_path / "r.meta.json").write_text(json.dumps({"started": "earlier"}))
    rec = cli.Recorder(path, 2, None, resume=True, key=lambda r: r["k"], failed=cli.failed)
    assert rec.skip == {1}
    assert [json.loads(x)["k"] for x in path.read_text().splitlines()] == [1]  # the failed one moved aside
    assert json.loads((tmp_path / "r.retried.jsonl").read_text())["k"] == 2
    meta = json.loads((tmp_path / "r.meta.json").read_text())
    assert meta["started"] == "earlier" and meta["resumed"][0]["kept"] == 1 and meta["resumed"][0]["retried"] == 1
    assert "1 kept, 1 failed" in capsys.readouterr().err
    fresh = cli.Recorder(tmp_path / "new.jsonl", 1, None, resume=True)  # nothing to resume: a new file
    assert fresh.skip == set() and (tmp_path / "new.jsonl").read_text() == ""

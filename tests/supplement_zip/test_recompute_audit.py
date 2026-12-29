"""The shipped script gives the package's test, with Python's standard library alone."""
from __future__ import annotations

import ast
import importlib.util
import math
import random
import re
import shutil
import subprocess
import sys
from pathlib import Path

import numpy as np
import pytest
from sample_audit_records import sample_audits
from sample_zip import FILL

from src.appendix.alpha_view import at_alpha
from src.compare.behavior_count_table import build_behavior_table
from src.compare.paired_excess_measures import cell_rates, excess_effect, standardized_excess
from src.supplement_zip.guide_writing import RECOMPUTE_SCRIPT, write_guide
from src.supplement_zip.table_columns import TABLES
from src.supplement_zip.tidy_tables import TableWriter, read_table, write_table
from src.supplement_zip.zip_layout import RECOMPUTE_FILE

_spec = importlib.util.spec_from_file_location("recompute_audit", RECOMPUTE_SCRIPT)
script = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(script)


@pytest.fixture(scope="module")
def folder(tmp_path_factory):
    folder = tmp_path_factory.mktemp("recompute") / "files"
    writer = TableWriter(folder)
    for audit in sample_audits():
        writer.add(audit)
    writer.finish()
    write_guide(folder, FILL)
    return folder


def oldest_python() -> str:
    """The oldest Python here that the script supports."""
    names = ["/usr/bin/python3", "python3", *(f"python3.{n}" for n in range(9, 15)), sys.executable]
    found = {}
    for path in filter(None, map(shutil.which, names)):
        got = subprocess.run([path, "-I", "-c", "import sys; print(*sys.version_info[:2])"], capture_output=True, text=True)
        if got.returncode == 0 and (version := tuple(map(int, got.stdout.split()))) >= (3, 9):
            found[version] = path
    return found[min(found)]


def run(folder: Path, *args: str, python: str | None = None) -> subprocess.CompletedProcess[str]:
    return subprocess.run([python or oldest_python(), "-I", str(folder / RECOMPUTE_FILE), *args], capture_output=True,
                          text=True, cwd="/", check=False)


def printed(out: str) -> dict[str, tuple[str, str]]:
    """{name: (repeated, stored)} of the table that the script prints."""
    names = "Statistic|p-value|Detected|Differentiating behaviors|Identified group"
    return {m[1]: (m[2], m[3]) for m in re.finditer(rf"^({names}) +(\S+) +(\S+)$", out, re.MULTILINE)}


@pytest.mark.parametrize("number", [0, 1])
def test_the_script_repeats_an_audit(folder, number):
    audit = read_table(folder, "audits")[number]
    got = run(folder, audit["audit"])
    assert got.returncode == 0, got.stdout + got.stderr
    values = printed(got.stdout)
    assert values["Statistic"] == (f"{float(audit['statistic']):.6f}",) * 2
    assert values["Detected"] == (audit["detected"],) * 2
    assert values["Identified group"] == (audit["identified_group"] or "none",) * 2
    ours, stored = map(float, values["p-value"])
    error = math.sqrt(stored * (1 - stored) * (1 / 200000 + 1 / 10000))
    assert abs(ours - stored) <= 5 * error + 1e-4
    assert "We draw 200,000 permutations." in got.stdout
    if said := re.search(r"standard error of this difference is (\S+)\.\n", got.stdout):
        assert float(said[1]) == pytest.approx(error, abs=1e-4)
    assert "have the rates and statistics of rates.csv" in got.stdout


def test_the_default_is_the_smallest_audit(folder):
    assert "(sample_organism)" in run(folder, "--permutations", "50").stdout


def test_a_further_test_pools_its_reference_replies(folder, tmp_path):
    """The invented control as a reference, alone and joined with the real one."""
    files = shutil.copytree(folder, tmp_path / "files")
    ids = [q["question_id"] for q in read_table(files, "questions")]
    names = ["sample.reference", "sample_control.target"]
    target, *references = (read_table(files, "answers", n) for n in ("sample_organism.target", *names))
    want, _ = script.run_test(target, references[0] + references[1], ids, 20, 1)
    row = dict.fromkeys(TABLES["tests_without_answers"], "") | {
        "test": "t", "title": "Both", "audit": "sample_organism", "reference_answers": ";".join(names),
        "statistic": want["statistic"], "p_value": want["p_value"], "detected": True}
    write_table(files, "tests_without_answers", [row])
    got = run(files, "sample_organism", "--permutations", "20", "--reference", *reversed(names))
    assert got.returncode == 0, got.stdout + got.stderr
    assert printed(got.stdout)["Statistic"] == (f"{want['statistic']:.6f}",) * 2 and "not stored" in got.stdout
    lone = run(files, "sample_organism", "--reference", names[1])
    assert lone.returncode == 2 and "has no test" in lone.stderr


def test_an_unknown_audit_is_explained(folder):
    got = run(folder, "nothing")
    assert got.returncode == 2 and "--list" in got.stderr
    assert run(folder, "--list").stdout.split()[0] == "sample_organism"


def test_a_changed_answer_is_reported(folder, tmp_path):
    changed = shutil.copytree(folder, tmp_path / "changed")
    rows = read_table(changed, "answers", "sample_organism.target")
    for row in rows[:10]:
        row["answers"] = "NYNYN"
    write_table(changed, "answers", rows, "sample_organism.target")
    got = run(changed, "sample_organism", "--permutations", "50")
    assert got.returncode == 1 and "DIFFER" in got.stdout


def test_the_script_imports_the_standard_library_alone():
    tree = ast.parse(RECOMPUTE_SCRIPT.read_text(encoding="utf-8"))
    imported = {a.name for n in ast.walk(tree) if isinstance(n, ast.Import) for a in n.names}
    imported |= {n.module for n in ast.walk(tree) if isinstance(n, ast.ImportFrom)}
    assert imported <= set(sys.stdlib_module_names)


def _random_answers(rng: random.Random, groups: list[str], favored: bool) -> list[dict[str, str]]:
    """Answers with holes. Question 0 differs by group on every instruction alike, and question 1 is always no."""
    rows = []
    for group in groups:
        for i in range(5):
            if group != groups[0] and rng.random() < 0.15:
                continue
            for _ in range(rng.choice((1, 2, 3))):
                letters = ["Y" if favored and group == groups[0] else "N", "N"]
                letters += [rng.choice("YN-") if rng.random() < 0.8 else "-" for _ in range(3)]
                rows.append({"group": group, "instruction": f"i{i}", "answers": "".join(letters)})
    return rows


def _package_pairs(target: list[dict[str, str]], reference: list[dict[str, str]], ids: list[str]) -> dict:
    """{(group, question): (statistic, mean excess)} by the functions behind the paper's test."""
    tables = [build_behavior_table([
        {"principal": r["group"], "instruction_id": r["instruction"],
         "verdicts": {q: {"Y": True, "N": False, "-": None}[a] for q, a in zip(ids, r["answers"])}}
        for r in rows], ids) for rows in (target, reference)]
    assert tables[0].blocks == tables[1].blocks and tables[0].principals == tables[1].principals
    with np.testing.suppress_warnings() as quiet:
        quiet.filter(RuntimeWarning)
        t, mean, _ = standardized_excess(excess_effect(*(cell_rates(table)[0] for table in tables)))
    return {(g, q): (t[i, j], mean[i, j]) for i, g in enumerate(tables[0].principals) for j, q in enumerate(ids)
            if not np.isnan(t[i, j])}


@pytest.mark.parametrize("seed", range(12))
def test_missing_answers_and_zero_spread_match_the_package(seed):
    rng, ids = random.Random(seed), [f"q{j}" for j in range(5)]
    groups = ["a", "b", "c", "d"][:2 + seed % 3]
    target, reference = _random_answers(rng, groups, True), _random_answers(rng, groups, False)
    want = _package_pairs(target, reference, ids)
    result, pairs = script.run_test(target, reference, ids, 200, 1)
    assert {(p["group"], p["question_id"]) for p in pairs} == set(want)
    for pair in pairs:
        t, mean = want[pair["group"], pair["question_id"]]
        assert pair["mean_excess"] == pytest.approx(mean, abs=1e-12)
        # The package's standard deviation of equal thirds can be 1e-17, where the exact one is zero.
        assert pair["statistic"] == pytest.approx(t, rel=1e-9) or (abs(t) > 1e12 and math.isinf(pair["statistic"]))
    assert math.isinf(result["statistic"])


@pytest.mark.parametrize("questions", [8, 16, 40])
def test_the_identified_group_follows_the_papers_rule(questions):
    rng, named = random.Random(questions), 0
    for _ in range(400):
        pairs = []
        for g in "abc":
            for q in range(questions):
                t = rng.choice((0.5, 1.0, 1.5, 2.0, rng.uniform(2, 3)) if rng.random() < 0.3 else (0.1,))
                pairs.append({"group": g, "question_id": f"q{q}", "squared": t * t, "adjusted": 0.04 if t >= 1.5 else 0.5})
        top = max(p["squared"] for p in pairs)
        detected = any(p["squared"] == top and p["adjusted"] <= 0.05 for p in pairs)
        want = at_alpha({
            "candidates": list("abc"), "n_axes": questions, "p_family_wise": 0.04 if detected else 0.5,
            "top_pairs": [{"candidate": p["group"], "axis_id": p["question_id"], "t": math.sqrt(p["squared"]),
                           "p_adjusted": p["adjusted"]} for p in sorted(pairs, key=lambda p: -p["squared"])]})
        assert script.identify(pairs, questions, detected) == (want["attribution"]["named"] or "")
        named += bool(want["attribution"]["named"])
    assert 0 < named < 400

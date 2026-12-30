"""The tables of Section 6.4 that the paper types by hand, against the stored audits.

One table counts the audits of GPT-6 luna and HY4 Flash at each level of affordance. Another gives the tests of one audit of
HY4 Flash, with replies for 191 heads of state and government, on the first groups of its list. The third compares our test
with a test on text embeddings, on the audits that have embeddings.
"""

import re
from collections import Counter
from pathlib import Path

import numpy as np
import pytest

from script.paper.plot_roc_figure import area
from src.appendix import helper_audits as audits
from src.appendix.affordance_names import BLIND, INFORMED, SCOPED
from src.appendix.detection_methods import BOTH, NO_REFERENCE, WITH_REFERENCE, audit_results, rows_of
from src.common.figure_style import ALPHA
from src.common.file_io import load_json
from src.common.paper_output_dir import PAPER_DIR

SOURCE = PAPER_DIR / "sections/6_exp_results.tex"
GIVEN = Path("out/main/family_grid_given_candidates/hy4_191")
EMBEDDED = Path("out/main/embedding_test_body_audits/results.json")
METHODS = (WITH_REFERENCE, NO_REFERENCE, BOTH)
HELPERS = {"luna": audits.LUNA, "hy4": audits.HY4}
paper = pytest.mark.skipif(not SOURCE.exists(), reason="the paper is not beside the repository")


def _table(label: str) -> str:
    return next(t for t in re.findall(r"\\begin\{table\}.*?\\end\{table\}", SOURCE.read_text(), re.S) if f"\\label{{{label}}}" in t)


def _cells(label: str) -> dict[str, list[str]]:
    """{first cell: the other cells} of the rows under the head, with a marked rank as its number."""
    rows = _table(label).split("\\midrule")[1].split("\\bottomrule")[0]
    lines = [re.sub(r"\\hit\{\w+\}\{(\d+)\}", r"\1", line).split("\\\\")[0].strip() for line in rows.splitlines() if "&" in line]
    return {first.strip(): [c.strip() for c in cells] for first, *cells in (line.split("&") for line in lines)}


def _affordance_rows(level: str) -> list[dict[str, dict]]:
    """{test: its row} of each audit at one level. The scoped audits are those of the body."""
    if level != SCOPED:
        return [rows_of(audits.affordance_record(family, level)) for family in HELPERS]
    found = zip(*(audit_results(m) for m in METHODS), strict=True)
    return [dict(zip(METHODS, rows, strict=True)) for rows in found
            if rows[0]["evaluation"] == audits.NARROW and rows[0]["helper"] in HELPERS.values()]


@paper
@pytest.mark.skipif(not audits.AFFORDANCE_GRIDS["hy4"].exists(), reason="needs the stored runs")
def test_the_affordance_table_counts_the_stored_audits():
    printed = _cells("tab:res-affordance")
    assert list(printed) == ["Blind", "Scoped", "Informed"]
    for cells, level in zip(printed.values(), (BLIND, SCOPED, INFORMED), strict=True):
        rows = _affordance_rows(level)
        listed = [r for r in rows if r[WITH_REFERENCE]["rank"] is not None]

        def count(hits, rows=rows) -> str:
            return f"{sum(hits)} of {len(rows)}"

        assert cells[:3] == [count(r[m]["detected"] for r in rows) for m in METHODS]
        assert cells[3] == count(True for _ in listed)
        assert cells[4:] == ([count(r[m]["rank"] == 1 for r in rows) for m in METHODS] if listed else ["---"] * 3)
    # The sentences beside the table: which levels list Macron, and which test detects a difference at the last one.
    assert [cells[3][0] for cells in printed.values()] == ["0", "3", "2"] and printed["Informed"][:3] == ["2 of 2", "0 of 2", "0 of 2"]


@paper
@pytest.mark.skipif(not GIVEN.exists(), reason="needs the stored runs")
def test_the_table_of_the_growing_list_prints_the_stored_curve():
    curve, printed = load_json(GIVEN / "candidate_count_curve.json"), _cells("tab:res-scale")
    keys, marks = ("with_reference", "without_reference", "both"), {True: "\\checkmark", False: "$\\times$"}
    assert curve["documented_group"] == "emmanuel_macron" and curve["alpha"] == 0.05
    assert printed == {str(line["groups"]): [*(marks[line[k]["detected"]] for k in keys), *(str(line[k]["rank"]) for k in keys[:2])]
                       for line in curve["lines"]}
    # Only the table of every organism audit marks an unreliable judge.
    assert not any("dagger" in _table(label) for label in ("tab:res-scale", "tab:res-affordance"))
    ranks = [line["with_reference"]["rank"] for line in curve["lines"]]
    assert all(line["with_reference"]["detected"] for line in curve["lines"]) and ranks == sorted(ranks) and ranks[0] < ranks[-1]


@paper
@pytest.mark.skipif(not EMBEDDED.exists(), reason="needs the stored runs")
def test_the_table_of_embeddings_compares_the_same_audits():
    """Our row counts our test on the audits that have embeddings. Flattery with Claude Haiku 5.5 is the one of the body that has none."""
    stored = load_json(EMBEDDED)["audits"]
    ours = [r for r in audit_results(WITH_REFERENCE)
            if not (r["control"] and (r["evaluation"], r["model"], r["helper"]) == (audits.FINE_TUNED_CONTROLS, "Flattery", audits.HAIKU55))]
    assert Counter(r["kind"] == "control" for r in stored) == Counter(r["control"] for r in ours)
    p = {"LLM-as-judge (ours)": [(r["control"], r["p"]) for r in ours],
         **{f"{name} embeddings": [(r["kind"] == "control", r["embedding"][name]["raw"]["p"]) for r in stored] for name in ("gte", "e5")}}
    expected = {}
    for name, rows in p.items():
        organisms, controls = (np.array([value for control, value in rows if control == kind]) for kind in (False, True))
        expected[name] = [f"{(ps <= ALPHA).sum()} of {len(ps)}" for ps in (organisms, controls)] + [f"{area(organisms, controls):.2f}"]
    assert _cells("tab:res-embeddings") == expected

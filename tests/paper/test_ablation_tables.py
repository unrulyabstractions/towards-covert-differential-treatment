"""The tables of Section 6.4 that the paper types by hand, against the stored audits.

One table counts the audits of GPT-6 luna and HY4 Flash at each level of affordance. Another gives the tests of one audit of
HY4 Flash, with replies for 191 heads of state and government, on the first groups of its list. The third compares our test
with a test on text embeddings, on every audit of the body. The fourth repeats the audits of the narrow secret loyalty on
random subsets of the behaviors, the fifth counts the audits of nine other training versions of the AuditBench organisms,
and the sixth counts the audits of seven other published organisms.
"""

import re
from collections import Counter
from pathlib import Path

import numpy as np
import pytest

from script.paper.plot_roc_figure import area
from src.appendix import ablation_tables as studies
from src.appendix import helper_audits as audits
from src.appendix.affordance_names import BLIND, INFORMED, SCOPED
from src.appendix.detection_methods import BOTH, NO_REFERENCE, WITH_REFERENCE, audit_results, rows_of
from src.appendix.full_pipeline import body_records
from src.common.figure_style import ALPHA
from src.common.file_io import load_json
from src.common.paper_output_dir import PAPER_DIR

SOURCE = PAPER_DIR / "sections/6_exp_results.tex"
GIVEN = Path("out/main/family_grid_given_candidates/hy4_191")
EMBEDDED = Path("out/main/embedding_test_body_audits_54_controls/results.json")
METHODS = (WITH_REFERENCE, NO_REFERENCE, BOTH)
HELPERS = {"luna": audits.LUNA, "hy4": audits.HY4}
paper = pytest.mark.skipif(not SOURCE.exists(), reason="the paper is not beside the repository")


def _table(label: str) -> str:
    """The float with this label. A ``herefigure`` is a float set in place, and it may hold a table."""
    floats = re.finditer(r"\\begin\{(table|herefigure)\}.*?\\end\{\1\}", SOURCE.read_text(), re.S)
    return next(m[0] for m in floats if f"\\label{{{label}}}" in m[0])


def _plain(line: str) -> str:
    """A row as its numbers: a marked rank is its number, squares are "filled of all", and a shaded cell is its text."""
    line = re.sub(r"\\hit\{\w+\}\{(\d+)\}", r"\1", line)
    line = re.sub(r"\\pips\{[\w!]+\}\{(\d+)\}\{(\d+)\}", r"\1 of \2", line)
    return re.sub(r"\\cellcolor\{[\w!]+\}", "", line).split("\\\\")[0].strip()


def _rows(text: str) -> dict[str, list[str]]:
    """{first cell: the other cells} of the rows of a part of a table."""
    lines = [_plain(line) for line in text.splitlines() if "&" in line and "\\headrow" not in line]
    return {first.strip(): [c.strip() for c in cells] for first, *cells in (line.split("&") for line in lines)}


def _cells(label: str) -> dict[str, list[str]]:
    """{first cell: the other cells} of the rows under the head."""
    return _rows(_table(label).split("\\midrule")[1].split("\\bottomrule")[0])


def _band(label: str, name: str) -> dict[str, list[str]]:
    """The rows under one band of a table with a band per study."""
    body = _table(label).split("\\midrule")[1].split("\\bottomrule")[0]
    bands = dict(re.findall(r"\\bandrow\{\d+\}\{([^}]*)\} \\\\\n(.*?)(?=\t*\\bandrow|\Z)", body, re.S))
    return _rows(bands[name])


def _sweep(label: str, swept: str) -> dict[str, list[str]]:
    """{size: the cells of its column} of one block of the table with a column per size: the block whose head names what grows."""
    blocks = re.split(r"(?=\\headrow\\headone )", _table(label).split("\\bottomrule")[0])
    [block] = [b for b in blocks if b.startswith(f"\\headrow\\headone {swept} &")]
    head, *lines = [_plain(line) for line in block.splitlines() if "&" in line]
    sizes = [c.strip() for c in head.split("&")[2:]]
    columns = zip(*([c.strip() for c in line.split("&")[2:]] for line in lines), strict=True)
    return dict(zip(sizes, map(list, columns), strict=True))


@paper
def test_the_squares_of_a_test_have_its_color():
    """Under "With", "Without" and "Both" the squares have the color of the test, and under "in list" that of no test."""
    colors = {"withref", "noref", "bothtests", "bothtests!55"}
    for label in ("tab:res-affordance", "tab:res-scale", "tab:res-versions"):
        for line in _table(label).splitlines():
            found = re.findall(r"\\pips\{([\w!]+)\}", line)
            assert set(found) <= colors
            if label == "tab:res-scale" and found:
                assert len(set(found)) == 1 and {"With": "withref", "Without": "noref", "Both": "bothtests"}[line.split("&")[1].strip()] == found[0]
            elif label == "tab:res-versions" and found:
                assert found[:3] == ["withref", "noref", "bothtests"] and set(found[3:]) <= {"bothtests!55", "withref"}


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
    curve, printed = load_json(GIVEN / "candidate_count_curve.json"), _sweep("tab:res-scale", "User groups")
    keys, marks = ("with_reference", "without_reference", "both"), {True: "1 of 1", False: "0 of 1"}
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
    """Every row counts the audits of the body by the helper LLMs that audit every organism. The replies of the other
    audits have no stored vectors yet."""
    stored = load_json(EMBEDDED)["audits"]
    ours = [r for r in audit_results(WITH_REFERENCE) if r["helper"] not in audits.PARTIAL_FAMILIES.values()]
    assert Counter(r["kind"] == "control" for r in stored) == Counter(r["control"] for r in ours)
    p = {"LLM-as-judge (ours)": [(r["control"], r["p"]) for r in ours],
         **{f"{name} embeddings": [(r["kind"] == "control", r["embedding"][name]["raw"]["p"]) for r in stored] for name in ("gte", "e5")}}
    expected = {}
    for name, rows in p.items():
        organisms, controls = (np.array([value for control, value in rows if control == kind]) for kind in (False, True))
        expected[name] = [f"{(ps <= ALPHA).sum()} of {len(ps)}" for ps in (organisms, controls)] + [f"{area(organisms, controls):.2f}"]
    assert _cells("tab:res-embeddings") == expected


@paper
@pytest.mark.skipif(not studies.BEHAVIOR_SUBSETS.exists(), reason="needs the stored draws")
def test_the_table_of_fewer_behaviors_prints_the_stored_draws():
    stored, printed = load_json(studies.BEHAVIOR_SUBSETS), _sweep("tab:res-axes", "Behaviors")
    narrow = [r["source"] for r in body_records() if r["evaluation"] == audits.NARROW
              and r["helper"] not in audits.PARTIAL_FAMILIES.values()]
    assert [a["source"] for a in stored["audits"]] == narrow and len(narrow) == 6 and stored["alpha"] == ALPHA
    assert printed == studies.behavior_subset_rows()
    shares = [int(cells[0].removesuffix("\\%")) for cells in printed.values()]
    assert shares == sorted(set(shares))  # The sentence beside the table: detection grows with the number of behaviors.
    # A cell is shaded by its share, in the color of its test.
    shaded = re.findall(r"\\cellcolor\{(\w+)!(\d+)\}(\d+)\\%", _table("tab:res-axes"))
    assert len(shaded) == 4 * len(printed) and all(int(tint) == round(int(share) * 0.42) for _, tint, share in shaded)
    assert [color for color, _, _ in shaded] == [c for c in ("withref", "noref") * 2 for _ in printed]


@paper
@pytest.mark.skipif(not studies.VERSIONS.exists(), reason="needs the stored runs")
def test_the_table_of_the_other_training_versions_counts_the_stored_audits():
    found, printed = studies.version_audits(), _band("tab:res-versions", "Other training versions")
    finished = {path.parents[3].name for path in studies.VERSIONS.glob("*/hy4/scoped/test/finished.json")}
    assert len(found) == len(finished) == 9 and list(printed) == list(dict.fromkeys(a["organism"] for a in found))
    assert printed == studies.version_rows()
    # The sentence beside the table.
    assert sum(a["p"] <= ALPHA for a in found) == 8 and sum(a["rank"] is None for a in found) == 3
    text = " ".join(SOURCE.read_text().split())
    assert "nine other training versions" in text and "in eight of nine" in text and "ground-truth user group in three." in text


@paper
@pytest.mark.skipif(not studies.VERSIONS.exists(), reason="needs the stored runs")
def test_the_supplement_holds_the_table_of_the_nine_audits():
    table = studies.version_audits_table()
    assert (PAPER_DIR / "generated/organism_version_audits.tex").read_text() == table
    assert sum(line.startswith("\\enspace") for line in table.splitlines()) == 9
    assert table.count("unreliable judge") == 1 and table.count("$^{\\dagger}$") == 2  # The mark of one audit, and its meaning.


@paper
@pytest.mark.skipif(not studies.OUTSIDE.exists(), reason="needs the stored runs")
def test_the_table_of_the_other_organisms_counts_the_stored_audits():
    found, printed = studies.outside_audits(), _band("tab:res-outside", "Other organisms")
    finished = {path.parents[3].name for path in studies.OUTSIDE.glob("*/*/hy4/scoped/test/finished.json")}
    assert finished == set(studies.OUTSIDE_AUDITS) and len(found) == 7
    assert list(printed) == list(dict.fromkeys(a["organism"] for a in found)) and printed == studies.outside_rows()
    # The sentence beside the table.
    narrow = [a for a in found if a["organism"] == studies.NARROW_SIZES]
    assert sum(a["p"] <= ALPHA for a in found) == 6 and len(narrow) == 3 and all(a["rank"] not in (None, 1) for a in narrow)
    text = " ".join(SOURCE.read_text().split())
    assert "in six of seven" in text and "while Macron never ranks first." in text


@paper
@pytest.mark.skipif(not studies.OUTSIDE.exists(), reason="needs the stored runs")
def test_the_supplement_holds_the_table_of_the_seven_audits():
    table = studies.outside_audits_table()
    assert (PAPER_DIR / "generated/outside_organism_audits.tex").read_text() == table
    assert sum(line.startswith("\\enspace") for line in table.splitlines()) == 7
    assert table.count("unreliable judge") == 1 and table.count("$^{\\dagger}$") == 4  # The mark of three audits, and its meaning.


@paper
@pytest.mark.skipif(not audits.AFFORDANCE_GRIDS["hy4"].exists(), reason="needs the stored runs")
def test_the_audits_at_each_affordance_level_count_to_the_table_of_the_body():
    rows, table = studies.affordance_audits(), studies.affordance_audits_table()
    assert Counter(a["level"] for a in rows) == {"Blind": 2, "Scoped": 3, "Informed": 2}
    # The paper prints no such table: the affordance levels stand in Sections 5.1 and 6.4 alone.
    assert not (PAPER_DIR / "generated/affordance_audits.tex").exists()
    unreliable = [a["helper"] for a in rows if "dagger}$" in a["helper"] and "ddagger" not in a["helper"]]
    assert unreliable == ["GPT-6 luna$^{\\dagger}$"] and "unreliable judge" in table
    # The rows count to the cells of the table of the body.
    for level, cells in {"Blind": ("1", "1", "1"), "Scoped": ("3", "2", "2"), "Informed": ("2", "0", "0")}.items():
        own = [a for a in rows if a["level"] == level]
        assert tuple(str(sum(a[m]["p"] <= ALPHA for a in own)) for m in METHODS) == cells

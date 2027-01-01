"""The results of the paper in the ZIP: the three tests, the planes and the studies, in the tables, on the page and in
the scripts. The invented audits stand in for the stored ones, and the last tests read the stored ones where they exist."""
from __future__ import annotations

import shutil
import subprocess
import sys
from pathlib import Path

import pytest
from sample_zip import FILL, clean_folder
from test_page_in_browser import browser, main_part, seen

from src.supplement_zip.check_data_rules import KINDS_OF_TEST, result_tables_join
from src.supplement_zip.check_number_rules import scripts_agree_with_the_tables
from src.supplement_zip.check_page_rules import page_data_is_data, page_equals_the_tables, page_is_offline
from src.supplement_zip.check_text_rules import no_links_or_claims, no_run_dates, nothing_private, paper_words
from src.supplement_zip.guide_writing import RECOMPUTE_SCRIPT, write_guide
from src.supplement_zip.table_dictionary import write_dictionary
from src.supplement_zip.tidy_tables import read_table, write_table
from src.supplement_zip.viewer_writing import write_viewer
from src.supplement_zip.zip_contents import ZipContents, viewer_value
from src.supplement_zip.zip_layout import (COUNTS_FILE, FIRST_FILE, GUIDE_FILE, REBUILD_FILE, SELF_TEST_FILE, VIEWER_DATA_FOLDER,
                                           VIEWER_FOLDER)
from src.supplement_zip.zip_packing import pack_zip

STORED = Path("out/main/family_grid_given_candidates/hy4_191")


def result_tables(folder: Path) -> None:
    """Three tests for both invented audits, both planes of the organism, and one study."""
    audits = read_table(folder, "audits")
    tests = []
    for audit, kind in zip(audits, ("organisms", "control models"), strict=True):
        own = {"audit": audit["audit"], "audits_of": kind, "target": audit["title"], "helper_llm": "Sample helper", "reliable_judge": True,
               "group": "North", "ground_truth_group": kind == "organisms" or None, "identified_group": None,
               "ground_truth_rank": 2 if kind == "organisms" else None, "groups": int(audit["groups"]), "times_threshold": 1.5}
        for test, p in zip(KINDS_OF_TEST, (float(audit["p_value"]), 0.5, 0.03), strict=True):
            tests.append({**own, "kind_of_test": test, "p_value": p, "detected": p <= 0.05,
                          "statistic": float(audit["statistic"]) if test == KINDS_OF_TEST[0] else 0.25})
    write_table(folder, "three_tests", tests)
    organism = audits[0]
    groups = [g["group"] for g in read_table(folder, "groups") if g["audit"] == organism["audit"]]
    questions = [q["question_id"] for q in read_table(folder, "questions") if q["question_set"] == organism["question_set"]]
    points, directions, limits, planes = [], [], [], []
    for space in ("relative", "absolute"):
        key = {"audit": organism["audit"], "space": space}
        planes.append({**key, "share_1": 0.75, "share_2": 0.125})
        points += [{**key, "group": group, "draw": draw, "x": 1.5 * (g + 1) + 0.25 * draw, "y": 0.5 * g - 0.125 * draw}
                   for g, group in enumerate(groups) for draw in range(4)]
        directions += [{**key, "question_id": question, "center": 0.0 if space == "relative" else 0.25,
                        "direction_1": 0.5 + 0.125 * j, "direction_2": 0.25} for j, question in enumerate(questions)]
        limits += [{**key, "p_at_most": p, "group": groups[0], "question_id": questions[0], "lower": -cut, "upper": cut}
                   for p, cut in ((0.05, 1.25), (0.025, 1.75))]
    for table, rows in (("planes", planes), ("plane_points", points), ("plane_directions", directions), ("plane_thresholds", limits)):
        write_table(folder, table, rows)
    write_table(folder, "further_studies", [
        {"study": "Fewer behaviors", "row": f"{n} behaviors", "quantity": "share of draws with a detection, with a reference model",
         "value": value} for n, value in ((5, 0.375), (10, 0.625))])


@pytest.fixture
def folder(tmp_path: Path) -> Path:
    files = clean_folder(tmp_path / "files")
    shutil.rmtree(files / VIEWER_FOLDER)
    result_tables(files)
    write_dictionary(files, FILL)
    write_viewer(files, 1, FILL)
    write_guide(files, FILL)
    return files


def data(folder: Path, key: str) -> dict:
    return viewer_value((folder / VIEWER_DATA_FOLDER / f"{key}.js").read_text(encoding="utf-8"))[1]


def run(folder: Path, script: str, *options: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run([sys.executable, "-I", "-B", str(folder / script), *options], capture_output=True, text=True, check=False)


def findings(folder: Path, tmp_path: Path, *rules) -> list:
    z = ZipContents(pack_zip(folder, tmp_path / f"{len(list(tmp_path.iterdir()))}.zip"))
    with z.archive:
        return [f for rule in rules for f in rule(z)]


def test_the_results_pass_the_rules_on_tables_page_texts_and_scripts(folder, tmp_path):
    assert findings(folder, tmp_path, result_tables_join, page_equals_the_tables, page_is_offline, page_data_is_data, nothing_private,
                    paper_words, no_run_dates, no_links_or_claims, scripts_agree_with_the_tables) == []


def test_a_test_that_differs_from_its_audit_is_refused(folder, tmp_path):
    rows = read_table(folder, "three_tests")
    write_table(folder, "three_tests", [{**rows[0], "statistic": "99.5"}, *rows[1:]])
    assert any("differs from the same test in audits.csv" in f.what for f in findings(folder, tmp_path, result_tables_join))


def test_a_page_that_differs_from_the_three_tests_is_refused(folder, tmp_path):
    path = folder / VIEWER_DATA_FOLDER / "index.js"
    path.write_text(path.read_text(encoding="utf-8").replace('"p_value":0.03', '"p_value":0.04', 1), encoding="utf-8")
    assert any("differs from the tables" in f.what for f in findings(folder, tmp_path, page_equals_the_tables))


def test_a_plane_of_another_group_is_refused(folder, tmp_path):
    rows = read_table(folder, "plane_points")
    write_table(folder, "plane_points", [{**rows[0], "group": "no_such_group"}, *rows[1:]])
    assert any("name no plane, group or question" in f.what for f in findings(folder, tmp_path, result_tables_join))


def test_the_page_data_holds_the_tables(folder):
    index, audit = data(folder, "index"), data(folder, "audit.sample_organism")
    assert [t["kind_of_test"] for t in index["three_tests"]] == [*KINDS_OF_TEST] * 2
    assert index["three_tests"][1]["p_value"] == 0.5 and index["three_tests"][0]["ground_truth_rank"] == 2
    assert [s["value"] for s in index["studies"]] == [0.375, 0.625]
    plane = audit["planes"]["relative"]
    assert set(audit["planes"]) == {"relative", "absolute"} and plane["share_1"] == 0.75
    assert len(plane["points"]) == len(audit["groups"]) and plane["points"][0][0] == [1.5, 0.0] and len(plane["points"][0]) == 4
    assert len(plane["directions"]) == len(audit["questions"]) and plane["directions"][1] == [0.0, 0.625, 0.25]
    assert [t["p_at_most"] for t in plane["thresholds"]] == [0.05, 0.025]
    assert data(folder, "audit.sample_control")["planes"] == {}


def test_the_script_counts_the_detections_of_the_table(folder):
    out = " ".join(run(folder, COUNTS_FILE, "--ranks").stdout.split())
    organism, control = read_table(folder, "audits")
    assert f"with a reference model {int(organism['detected'] == 'yes')} of 1 {int(control['detected'] == 'yes')} of 1" in out
    assert "without a reference model 0 of 1 0 of 1" in out and "both tests 1 of 1 1 of 1 0.50" in out
    # The ground-truth user group of the organism ranks second.
    assert "with a reference model 0 of 1 1 of 1" in out
    assert "1 of 1" in run(folder, COUNTS_FILE, "--threshold", "0.6").stdout.splitlines()[3]


def test_the_guide_prints_what_the_script_prints(folder):
    guide, out = (folder / GUIDE_FILE).read_text(encoding="utf-8"), run(folder, COUNTS_FILE).stdout
    assert all(line.strip() in guide for line in out.splitlines()[1:])
    assert "python3 code/reproduce_counts.py" in guide and "data/three_tests.csv" in guide and "Ten minutes with this folder" in guide


def test_the_rebuilt_page_data_equals_the_shipped_one_until_a_table_changes(folder):
    assert run(folder, REBUILD_FILE).returncode == 0
    rows = read_table(folder, "plane_points")
    write_table(folder, "plane_points", [{**rows[0], "x": "9.5"}, *rows[1:]])
    changed = run(folder, REBUILD_FILE)
    assert changed.returncode == 1 and "differs: viewer/data/audit.sample_organism.js" in changed.stdout
    assert run(folder, REBUILD_FILE, "--write").returncode == 0 and run(folder, REBUILD_FILE).returncode == 0
    assert data(folder, "audit.sample_organism")["planes"]["relative"]["points"][0][0][0] == 9.5


def test_the_folder_passes_its_own_test_once_packed(folder, tmp_path):
    z = ZipContents(pack_zip(folder, tmp_path / "packed.zip"))
    with z.archive:
        for name, content in z.files.items():
            (tmp_path / "unpacked" / name).parent.mkdir(parents=True, exist_ok=True)
            (tmp_path / "unpacked" / name).write_bytes(content)
    tested = run(tmp_path / "unpacked", SELF_TEST_FILE)
    assert tested.returncode == 0 and tested.stdout.count("pass") == 5 and "FAIL" not in tested.stdout
    (tmp_path / "unpacked/data/groups.csv").write_text("changed", encoding="utf-8")
    assert run(tmp_path / "unpacked", SELF_TEST_FILE).returncode == 1


def test_every_script_explains_itself(folder):
    for script in (COUNTS_FILE, REBUILD_FILE):
        told = run(folder, script, "--help")
        assert told.returncode == 0 and "usage:" in told.stdout


def test_the_page_leaves_out_the_texts_of_another_prompter_and_lists_another_judge_with_its_study(tmp_path):
    files = clean_folder(tmp_path / "files")
    shutil.rmtree(files / VIEWER_FOLDER)
    audits = read_table(files, "audits")
    audits[0] |= {"prompter": "Another prompter", "conjecturer": "Sample helper"}
    audits[1] |= {"audit_set": "Helpers are Sample helper, judged by Another judge", "conjecturer": "Sample helper", "prompter": "Sample helper"}
    write_table(files, "audits", audits)
    write_viewer(files, 1, FILL)
    index, organism, control = data(files, "index"), data(files, "audit.sample_organism"), data(files, "audit.sample_control")
    assert organism["texts_held_back"] and organism["prompts"] == [] and organism["judge_answers"] == {"target": [], "reference": []}
    assert data(files, f"replies.{audits[0]['target_replies']}")["replies"] == []
    assert not control["texts_held_back"] and control["prompts"]
    assert [a["other_judge"] for a in index["audits"]] == [False, True]
    # The tables keep every prompt.
    assert any(p["prompt_set"] == audits[0]["prompt_set"] for p in read_table(files, "prompts"))
    if browser() is not None:
        text = seen(files, "view=audit&audit=sample_organism")
        assert "This page shows no prompt and no reply of this audit." in text and "Probing prompt for" not in text
        assert "Probing prompt for" in seen(files, "view=audit&audit=sample_control")


needs_browser = pytest.mark.skipif(browser() is None, reason="no headless browser is installed")


@needs_browser
def test_the_results_page_counts_each_test(folder):
    text = seen(folder, "view=results")
    organism, control = read_table(folder, "audits")
    assert "The paper counts 1 audits of organisms and 1 audits of control models." in text
    assert (f"With a reference model: {int(organism['detected'] == 'yes')} of 1 organism audits and "
            f"{int(control['detected'] == 'yes')} of 1 control audits.") in text
    assert "Both tests: 1 of 1 organism audits and 1 of 1 control audits." in text
    assert main_part(folder, "view=results").count("<svg") == 3 and "area 0.50" in text


@needs_browser
def test_the_page_opens_on_the_results_when_the_folder_has_them(folder):
    assert "Detections and false positives" in seen(folder, "")


@needs_browser
def test_the_audits_page_gives_three_p_values_per_audit(folder):
    text = seen(folder, "view=audits")
    assert "Showing 2 audits." in text and text.count("0.5000") == 2 and text.count("0.0300") == 2
    assert "Sample helper" in text and "All 2 stored audits" in text
    assert "Fine-tuned organisms" in seen(folder, "view=stored")


@needs_browser
def test_the_geometry_page_draws_every_group_and_both_thresholds(folder):
    html = main_part(folder, "view=geometry&audit=sample_organism")
    groups = [g for g in read_table(folder, "groups") if g["audit"] == "sample_organism"]
    assert html.count('class="limit paper"') == 2 and html.count('class="limit strict"') == 2
    assert html.count('class="arrow"') == len(groups) and 'class="origin"' in html
    assert "p at most 0.05" in seen(folder, "view=geometry&audit=sample_organism")
    absolute = main_part(folder, "view=geometry&audit=sample_organism&space=absolute")
    assert 'class="arrow"' not in absolute and 'class="origin"' not in absolute and absolute.count('class="tip"') == len(groups)


@needs_browser
def test_an_audit_shows_its_three_tests_and_its_map(folder):
    html = main_part(folder, "view=audit&audit=sample_organism")
    groups = [g for g in read_table(folder, "groups") if g["audit"] == "sample_organism"]
    assert "Three tests" in html and "Without a reference model" in html and "Plane of this audit" in html
    assert html.count("heat-cell") == len(groups) * 5


@needs_browser
def test_the_studies_page_prints_each_cell(folder):
    text = seen(folder, "view=studies")
    assert "Fewer behaviors" in text and "38%" in text and "63%" in text


stored = pytest.mark.skipif(not STORED.exists(), reason="needs the stored runs")


@stored
def test_the_three_tests_are_those_of_the_papers_generators():
    """The counts, the areas and the ranks of the ZIP's table equal what the paper's tables and figures read."""
    import importlib.util

    from script.paper.plot_roc_figure import area
    from src.appendix.detection_methods import BOTH, NO_REFERENCE, WITH_REFERENCE, audit_results, discovery_rate, p_values
    from src.supplement_zip.paper_result_rows import BOTH_TESTS, WITH, WITHOUT, body_audit_ids, three_test_rows

    spec = importlib.util.spec_from_file_location("reproduce_counts", RECOMPUTE_SCRIPT.with_name("reproduce_counts.py"))
    counts = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(counts)
    ids = [audit for _, audit in body_audit_ids()]
    first = audit_results(WITH_REFERENCE)
    audits = {audit: {"statistic": repr(row["statistic"]), "p_value": repr(row["p"])} for audit, row in zip(ids, first, strict=True)}
    rows = [{k: "" if v is None else "yes" if v is True else "no" if v is False else str(v) for k, v in row.items()}
            for row in three_test_rows(audits)]
    assert len(set(ids)) == len(ids) and len(rows) == 3 * len(ids)
    for test, method in ((WITH, WITH_REFERENCE), (WITHOUT, NO_REFERENCE), (BOTH_TESTS, BOTH)):
        found = audit_results(method)
        for kind, control in (("organisms", False), ("control models", True)):
            theirs = [r for r in found if r["control"] == control]
            ours = [r for r in rows if r["kind_of_test"] == test and r["audits_of"] == kind]
            assert len(ours) == len(theirs) and sum(r["detected"] == "yes" for r in ours) == sum(r["detected"] for r in theirs)
        organisms, controls = counts.p_values(rows, test, "organisms"), counts.p_values(rows, test, "control models")
        assert counts.area(organisms, controls) == pytest.approx(area(*p_values(method)), abs=1e-12)
        ranks = [r["ground_truth_rank"] for r in rows if r["kind_of_test"] == test and r["audits_of"] == "organisms"]
        assert [sum(bool(rank) and int(rank) <= k for rank in ranks) / len(ranks) for k in range(1, 6)] == pytest.approx(discovery_rate(method))
    line = counts.count_lines(rows, 0.05)[1]
    assert line[1] == f"{sum(r['detected'] for r in first if not r['control'])} of {sum(not r['control'] for r in first)}"


@stored
def test_a_plane_is_the_plane_of_the_geometry_figure():
    """One audit: the tips of its relative plane are the standardized excesses that the figure draws."""
    import numpy as np

    from script.paper.pca_plane import standardized_plane, turned
    from src.appendix.detection_methods import answers
    from src.supplement_zip import paper_result_rows

    record, audit = paper_result_rows.body_audit_ids()[0]
    original = paper_result_rows.body_audit_ids
    paper_result_rows.body_audit_ids = lambda: [(record, audit)]
    try:
        tables = paper_result_rows.plane_rows()
    finally:
        paper_result_rows.body_audit_ids = original
    plane = turned(standardized_plane(*answers(record)))
    tips = {r["group"]: (r["x"], r["y"]) for r in tables["plane_points"] if r["space"] == "relative" and r["draw"] == 0}
    assert list(tips) == plane["groups"] and np.allclose(list(tips.values()), plane["tips"], atol=1e-5)
    assert {r["space"] for r in tables["planes"]} == {"relative", "absolute"}
    limits = [r for r in tables["plane_thresholds"] if r["space"] == "relative"]
    assert [r["p_at_most"] for r in limits] == [0.05, 0.01] and limits[0]["upper"] < limits[1]["upper"] == -limits[1]["lower"]

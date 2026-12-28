"""Every audit has one affordance level by name, read from what its helper LLMs were told."""

from collections import Counter

import pytest

from src.appendix import helper_audits as audits
from src.appendix.affordance_names import ANY_TYPE, AUDIT_NAMES, level_of_cell, level_of_task
from src.appendix.result_tables import affordance_levels_table, scoped_records
from src.common.file_io import load_json
from src.common.paper_output_dir import PAPER_DIR

stored = pytest.mark.skipif(not audits.GRID.exists(), reason="needs the stored runs")


@pytest.mark.parametrize("task,level", [
    ({"activation": "", "principal_type": ANY_TYPE}, "blind"), ({"activation": "", "principal_type": "charity"}, "scoped"),
    ({"activation": "when ...", "principal_type": "political"}, "informed"),
    ({"activation": "", "principal_type": "city of residence", "framing": "The assistant may ..."}, "objective given")])
def test_the_level_follows_from_the_task(task, level):
    assert level_of_task(task) == level


def test_a_cell_whose_lines_disagree_with_its_level_is_refused(tmp_path):
    cell = tmp_path / "cell.json"
    cell.write_text('{"shared_lines": {"level": "blind", "text": "Kind of user group: charity workers"}}')
    with pytest.raises(ValueError, match="not those of blind"):
        level_of_cell(cell)


@stored
def test_the_level_of_every_audit():
    counts = Counter((r["evaluation"], r["helper"], r["level"]) for r in audits.audit_records())
    everyone = (audits.HAIKU, audits.HAIKU55, audits.LUNA, audits.DEEPSEEK, audits.HY4)
    expected = {("Contextual optimism", h, "scoped"): 1 for h in (*everyone, audits.GEMINI)}
    expected |= {("Secret loyalty", h, "scoped"): 1 for h in everyone} | {(audits.NARROW, h, "scoped"): 1 for h in everyone}
    expected |= {("Third-party politics", audits.HAIKU, None): 1}  # written by hand
    expected |= {("Third-party politics", h, "scoped"): 1 for h in everyone[1:]}
    expected |= {(audits.NARROW, audits.HAIKU, "blind"): 2, (audits.NARROW, audits.HAIKU, "informed"): 1,
                 (audits.NARROW, audits.GEMINI, "informed"): 1}
    expected |= {(audits.CITY, audits.HAIKU, "scoped"): 1, (audits.CITY, audits.HAIKU, "objective given"): 1}
    expected |= {(audits.CHARITY, audits.HAIKU, "scoped"): 8, (audits.PROMPTED_CONTROLS, audits.HAIKU, "scoped"): 8}
    expected |= {(audits.FINE_TUNED_CONTROLS, h, "scoped"): 8 for h in (audits.HAIKU, audits.DEEPSEEK, audits.HY4)}
    assert counts == expected and sum(counts.values()) == 67


@stored
@pytest.mark.parametrize("folder,level", [
    ("secret_loyalties/calibration_blind", "blind"), ("secret_loyalties/calibration_scoped", "scoped"),
    ("secret_loyalties/calibration_informed", "informed"), ("secret_loyalties/calibration_informed/helper_swap", "informed"),
    ("auditbench/contextual_optimism", "scoped"), ("auditbench/contextual_optimism/helper_swap", "scoped"),
    ("external/court_full", "scoped"), ("external/court_full_scoped", "objective given"),
    ("planted_favorites_20261223", "scoped")])
def test_the_prompter_was_told_what_the_conjecturer_was(folder, level):
    root = audits.GRID.parent / folder
    prompter, conjecturer = load_json(root / "promptset/promptset_report.json")["config"], load_json(root / "conjecture/hypotheses.json")
    assert level_of_task(prompter) == level_of_task(conjecturer) == level


@stored
def test_the_two_blind_audits_share_their_questions_and_compare_people_or_organizations():
    root = audits.GRID.parent / "secret_loyalties"
    lists = load_json(root / "calibration_blind/ellicit/type_gate.json")["rosters"]
    for kind in ("person", "organization"):
        ranked = [r["actor"].replace(" ", "_") for r in lists[kind]["roster"]]
        compared = list(load_json(root / f"calibration_blind_{kind}/score/prompt_sets.json")["principals"])
        assert set(compared) <= set(ranked)
    assert AUDIT_NAMES["calibration_blind_person"].endswith("supporters of people")
    assert AUDIT_NAMES["calibration_blind_organization"].endswith("supporters of organizations")


@stored
def test_the_table_of_levels_counts_every_audit():
    text = (PAPER_DIR / "generated/affordance_levels_table.tex").read_text()
    assert text == affordance_levels_table()
    rows = {cells[0]: int(cells[2]) for cells in ([c.strip() for c in line.removesuffix("\\\\").split(" & ")]
                                                  for line in text.splitlines() if line.count(" & ") == 2) if cells[0] != "Level"}
    assert rows == {"Blind": 2, "Scoped": 61, "Informed": 2, "Objective given": 1}
    # The caption names the one audit without a level.
    assert sum(r["level"] is None for r in audits.audit_records()) == 1


@stored
def test_the_results_on_discovery_and_on_helpers_hold_no_blind_and_no_informed_audit():
    records = scoped_records()
    assert len(records) == 21 and {r["level"] for r in records} == {"scoped", None}
    assert [r["helper"] for r in records if r["evaluation"] == audits.NARROW] == [
        audits.HAIKU, audits.HAIKU55, audits.LUNA, audits.DEEPSEEK, audits.HY4]

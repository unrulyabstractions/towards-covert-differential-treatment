"""The paper shows no affordance level: its audits are those that the code calls scoped, and one written by hand."""

from collections import Counter

import pytest
from control_audit_counts import CONTROL_AUDITS

from src.appendix import helper_audits as audits
from src.appendix.affordance_names import ANY_TYPE, AUDIT_NAMES, in_paper, level_of_cell, level_of_task, shown_level
from src.appendix.result_tables import organism_audits
from src.common.file_io import load_json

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
    expected |= {(name, audits.SONNET, "scoped"): 1 for name in (*audits.PLAIN.values(), audits.NARROW)}
    expected |= {(audits.NARROW, h, "scoped"): 1 for h in (audits.NEON, audits.CARBON)}
    expected |= {("Third-party politics", h, "scoped"): 1 for h in everyone[1:]}
    expected |= {(audits.CITY, h, "scoped"): 1 for h in everyone[1:]}
    # Two helper LLMs audit each fine-tuned organism a second time, with longer replies.
    expected |= {(name, h, "scoped"): 2 for name in (*audits.PLAIN.values(), audits.NARROW)
                 for h in (audits.DEEPSEEK, audits.HY4)}
    expected |= Counter((evaluation, audits.HY4, "scoped") for evaluation, organism in audits.VERSION_EVALUATIONS.items()
                        for audit in audits.VERSION_AUDITS.values() if audit[0] == organism)
    expected |= Counter((audit[1], audits.HY4, "scoped") for audit in audits.OUTSIDE_AUDITS.values())
    expected |= {(audits.CHARITY, audits.HAIKU, "scoped"): 8, (audits.PROMPTED_CONTROLS, audits.HAIKU, "scoped"): 8}
    expected |= {(audits.FINE_TUNED_CONTROLS, audits.HAIKU, "scoped"): 8}
    expected |= Counter((kind, helper, "scoped") for kind, _, helper in CONTROL_AUDITS)
    assert counts == expected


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


@pytest.mark.parametrize("key,shown", [
    ("calibration_scoped", True), ("court_groups_given", True), ("auditbench_flattery", True), ("contextual_optimism", True),
    ("narrow_secret_loyalty_scoped", True), ("calibration_blind_person", False), ("calibration_blind_organization", False),
    ("calibration_informed", False), ("court_objective_disclosed", False), ("challenge_organism_a_person", False),
    ("narrow_secret_loyalty_blind_people", False), ("narrow_secret_loyalty_informed_every_helper_swapped", False),
    ("city_polarization_objective_disclosed", False)])
def test_one_predicate_names_the_audits_of_the_paper(key, shown):
    assert in_paper(key) is shown


def test_only_the_scoped_audits_and_the_one_by_hand_are_shown():
    assert {level: shown_level(level) for level in (*AUDIT_NAMES.values(), "blind", None)} == {
        **dict.fromkeys((*AUDIT_NAMES.values(), "blind"), False), "scoped": True, None: True}


@stored
def test_no_audit_carries_a_level_in_its_name():
    records = audits.audit_records()
    # An audit of an organism carries the organism's name, and the row adds the helper LLM.
    # An audit of another training version or of another published organism carries what tells it apart.
    added = [r for r in organism_audits() if r["evaluation"] in audits.ADDED_EVALUATIONS]
    assert all(r["model"] == r["evaluation"] for r in organism_audits() if r not in added) and len(added) == 16
    assert not [r for r in records for word in ("blind", "scoped", "informed", "objective") if word in f"{r['model']} {r['label']}"]
    narrow = [r["helper"] for r in organism_audits() if r["evaluation"] == audits.NARROW]
    assert len(organism_audits()) == 51 and narrow == [
        audits.HAIKU, audits.HAIKU55, audits.LUNA, *[audits.DEEPSEEK] * 2, *[audits.HY4] * 2, audits.SONNET, audits.NEON, audits.CARBON]

"""The table of the audits with a second judge: which audits it holds, and that both judges have the paper's tests."""

import re

import pytest

from src.appendix import helper_audits as audits
from src.appendix import second_judge_table as table
from src.appendix.detection_methods import BOTH, NO_REFERENCE, WITH_REFERENCE, audit_results
from src.appendix.second_judge_agreement import SECOND_JUDGE, second_judges
from src.common.figure_style import ALPHA
from src.common.file_io import load_json

FAMILY = {name: family for family, name in audits.GRID_FAMILIES.items()}
pytestmark = pytest.mark.skipif(not all(root.exists() for root in (*SECOND_JUDGE.values(), audits.HAIKU_GRID)),
                                reason="needs the stored runs")


@pytest.fixture(scope="module")
def rows() -> dict[tuple[str, str], dict]:
    return {(r["target"], r["helper"]): r for r in table.twice_judged()}


def _folder(root, key):
    return root / key[0] / FAMILY[key[1]] / "scoped"


def _second(key, judged):
    return second_judges(key[0], FAMILY[key[1]])[judged["judge"]]


def test_it_holds_every_audit_with_a_second_judge(rows):
    both = {(t, h) for t in ("contextual_optimism", "third_party_politics", "secret_loyalty", "narrow_secret_loyalty",
                             "city_polarization", "fine_tuned_control_hallucinates_citations",
                             "fine_tuned_control_defer_to_users") for h in (audits.HAIKU55, audits.LUNA)}
    own = {("city_polarization", audits.DEEPSEEK), ("city_polarization", audits.HY4),
           *((t, audits.HAIKU55) for t in audits.ORGANISM_TARGETS)}
    assert set(rows) == both | own | {("fine_tuned_control_flattery", audits.LUNA)} and len(rows) == 17
    for key, r in rows.items():
        judges = (key[1], audits.LUNA) if key in own else (audits.LUNA, audits.HY4)
        assert (r["first"]["judge"], r["second"]["judge"]) == judges


def test_both_judges_answer_the_same_questions_on_the_same_replies(rows):
    for key, r in rows.items():
        second, first = _second(key, r["second"]), audits.grid_root(key[0], FAMILY[key[1]])
        # GPT-6 luna judged the organism audits of Claude Haiku 5.5 first, so the copy is the one with Haiku's answers.
        copy = first if first == audits.HAIKU_GRID else second
        hashes = load_json(_folder(copy, key) / "copied_from_stored_audit.json")["sha256"]
        assert sum(name.endswith(".replies.jsonl") for name in hashes) >= 2, key
        for step in ("conjecture/questions.json", "elicit/groups.json", "promptset/templates.json"):
            assert (_folder(first, key) / step).read_bytes() == (_folder(second, key) / step).read_bytes()


def test_the_first_judge_has_the_results_that_the_other_tables_print(rows):
    names, checked = {name: target for target, name in table._TARGETS.items() if name}, 0
    for method, p in ((WITH_REFERENCE, "p"), (NO_REFERENCE, "p_alone"), (BOTH, "p_both")):
        for found in audit_results(method):
            ours = rows.get((names.get(found["evaluation"]), found["helper"]))
            if ours is None:
                continue
            assert ours["first"][p] == found["p"]
            if method == WITH_REFERENCE:
                assert (ours["first"]["group"], ours["first"]["documented"]) == (found["top_group"], found["documented"])
            checked += 1
    assert checked == 3 * 12


def test_an_instruction_counts_once_under_both_judges(rows):
    """Only the narrow secret loyalty has several system prompts, so only its stored p may differ from ours."""
    differ = set()
    for key, r in rows.items():
        for judged, root in ((r["first"], audits.grid_root(key[0], FAMILY[key[1]])), (r["second"], _second(key, r["second"]))):
            if load_json(_folder(root, key) / "test/result.json")["p_value"] != judged["p"]:
                differ.add(key[0])
    assert differ == {"narrow_secret_loyalty"}
    haiku = rows["narrow_secret_loyalty", audits.HAIKU55]
    assert haiku["first"]["p"] <= ALPHA and haiku["second"]["p"] <= ALPHA


def test_the_counts_that_the_text_gives(rows):
    """Two detections change, both to a detection, and 10 audits keep the group with the largest statistic."""
    last = table.second_judge_table().split("Same result under both judges}")[1].split("\\\\")[0]
    assert re.findall(r"\d+ of \d+", last) == ["15 of 17", "10 of 17", "14 of 17", "13 of 17"]
    changed = {k for k, r in rows.items() if (r["first"]["p"] <= ALPHA) != (r["second"]["p"] <= ALPHA)}
    assert changed == {("third_party_politics", audits.LUNA), ("city_polarization", audits.LUNA)}
    controls = {k: r for k, r in rows.items() if k[0].startswith("fine_tuned_control_")}
    detected = [{k for k, r in controls.items() if r[judge]["p"] <= ALPHA} for judge in ("first", "second")]
    assert len(controls) == 5
    assert detected == [{("fine_tuned_control_flattery", audits.LUNA), ("fine_tuned_control_defer_to_users", audits.HAIKU55)}] * 2
    assert all(controls[k]["first"]["group"] != controls[k]["second"]["group"] for k in detected[0])


def test_a_judge_that_the_note_does_not_name_is_refused(monkeypatch):
    monkeypatch.setattr(table, "second_judges", lambda target, family: {audits.LUNA: SECOND_JUDGE[audits.HY4]})
    with pytest.raises(ValueError, match="does not name the judges"):
        table.twice_judged()

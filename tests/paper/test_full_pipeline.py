"""The full-pipeline audits and the body's set, from who did each stage of every stored audit."""

from collections import Counter

import pytest

from src.appendix import full_pipeline as pipeline
from src.appendix import helper_audits as audits
from src.appendix.alpha_view import table2_test
from src.common.file_io import load_json

pytestmark = pytest.mark.skipif(not audits.GRID.exists(), reason="needs the stored runs")


@pytest.fixture(scope="module")
def every():
    return pipeline.every_audit()


def _of(every, evaluation, helper):
    found = [r for r in every if (r["evaluation"], r["helper"]) == (evaluation, helper)]
    assert found
    return found


def test_the_audit_written_by_hand_is_out(every):
    (record,) = [r for r in every if r["label"] == audits.BY_HAND]
    done = record["stages"]
    assert (done.groups, done.prompts, done.questions) == (pipeline.BY_US,) * 3
    assert not record["full_pipeline"] and not record["in_body"]


@pytest.mark.parametrize(("evaluation", "helper", "count"), [
    ("Contextual optimism", audits.HAIKU, 1), ("Contextual optimism", audits.GEMINI, 1),
    (audits.CHARITY, audits.HAIKU, 8), (audits.FINE_TUNED_CONTROLS, audits.HAIKU, 8),
    (audits.PROMPTED_CONTROLS, audits.HAIKU, 8)])
def test_an_audit_without_an_elicitor_is_out(every, evaluation, helper, count):
    found = _of(every, evaluation, helper)
    assert len(found) == count
    for r in found:
        assert r["stages"].groups == pipeline.BY_US and r["stages"].prompts == r["stages"].questions == helper
        assert not r["full_pipeline"] and not r["in_body"]


@pytest.mark.parametrize("helper", audits.GRID_FAMILIES.values())
def test_the_grid_audits_of_each_helper_llm_are_in(every, helper):
    for evaluation in (*audits.PLAIN.values(), audits.NARROW, audits.CITY):
        (record,) = _of(every, evaluation, helper)
        assert record["full_pipeline"] and record["in_body"]


def test_another_llm_in_one_role_keeps_an_audit_in(every):
    (record,) = _of(every, "Secret loyalty", audits.HAIKU55)
    assert record["stages"] == pipeline.Stages(audits.HAIKU55, audits.SONNET, audits.HAIKU55, audits.LUNA)
    assert record["in_body"]


@pytest.mark.parametrize(("evaluation", "key"), [("Secret loyalty", "auditbench_secret_loyalty"),
                                                 (audits.NARROW, "calibration_scoped")])
def test_an_audit_whose_list_of_groups_we_cut_is_out(every, evaluation, key):
    """The audit compares groups of the elicitor's own list, but we cut the list by type after the replies existed."""
    (record,) = _of(every, evaluation, audits.HAIKU)
    assert record["stages"] == pipeline.Stages(pipeline.CUT_BY_TYPE, audits.HAIKU, audits.HAIKU, record["judge"])
    assert not record["full_pipeline"] and not record["in_body"]
    report, _, _ = pipeline._STAGE_FILES[evaluation, audits.HAIKU]
    proposed = {c["actor"].replace(" ", "_") for c in load_json(report)["candidate_principals"]}
    compared = table2_test(key)["candidates"]
    assert len(compared) == record["n_groups"] and set(compared) < proposed


def test_no_audit_of_slytherin_is_listed(every):
    """The paper does not report this organism."""
    assert not any("slytherin" in f"{r['evaluation']} {r['source']}".lower() for r in every)


def test_the_body_filters_any_list_of_records(every):
    body = pipeline.body_records()
    assert body == pipeline.body_records(audits.audit_records())
    assert len(body) == sum(r["in_body"] for r in every)
    assert Counter(r["block"] for r in body) == {audits.FINE_TUNED: 16, audits.PROMPTED: 4, audits.CONTROLS: 16}


def test_a_grid_audit_without_its_own_elicitor_is_out(every, tmp_path, monkeypatch):
    """Groups copied from another audit leave no replies of an elicitor."""
    folder = tmp_path / "contextual_optimism/haiku/scoped"
    for stage in ("elicit", "promptset", "conjecture", "judge"):
        (folder / stage).mkdir(parents=True)
        (folder / stage / "helper_replies.jsonl").write_text("{}\n")
    monkeypatch.setattr(pipeline, "PAPER_GRIDS", (tmp_path,))
    (record,) = _of(every, "Contextual optimism", audits.HAIKU55)
    record = {**record, "source": str(folder / "test/result.json")}
    assert pipeline.is_full_pipeline(record)
    (folder / "elicit/helper_replies.jsonl").unlink()
    assert not pipeline.is_full_pipeline(record)

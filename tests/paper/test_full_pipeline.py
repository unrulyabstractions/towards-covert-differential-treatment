"""The full-pipeline audits and the body's set, from who did each stage of every stored audit."""

from collections import Counter

import pytest
from control_audit_counts import CONTROL_AUDITS, ORGANISM_AUDITS
from small_grid_audit import small_grid_audit

from src.appendix import full_pipeline as pipeline
from src.appendix import helper_audits as audits
from src.appendix.elicitor_groups import ELICITOR_LIST_CUT_BY_TYPE, TOP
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
    """DeepSeek V4.1 Flash and HY4 Flash audit each fine-tuned organism a second time, with longer replies."""
    for evaluation in (*audits.PLAIN.values(), audits.NARROW, audits.CITY):
        found = _of(every, evaluation, helper)
        twice = helper in (audits.DEEPSEEK, audits.HY4) and evaluation != audits.CITY
        assert [r["again"] for r in found] == [False, True][:1 + twice]
        assert all(r["full_pipeline"] and r["in_body"] for r in found)


def test_another_llm_in_one_role_keeps_an_audit_in(every):
    (record,) = _of(every, "Secret loyalty", audits.HAIKU55)
    assert record["stages"] == pipeline.Stages(audits.HAIKU55, audits.SONNET, audits.HAIKU55, audits.HAIKU55)
    assert record["in_body"]


def test_every_audit_of_the_body_compares_the_groups_of_its_own_elicitor(every):
    found = [pipeline.groups_from_elicitor(r) for r in every if r["in_body"]]
    assert len(found) == ORGANISM_AUDITS + len(CONTROL_AUDITS) and all(ok for ok, _ in found)


@pytest.mark.parametrize("key", ELICITOR_LIST_CUT_BY_TYPE)
def test_an_audit_whose_list_of_groups_we_cut_is_out(every, key):
    """The audit compares groups of the elicitor's own list, but we cut the list by type after the replies existed."""
    (record,) = _of(every, *key)
    assert record["stages"] == pipeline.Stages(pipeline.CUT_BY_TYPE, audits.HAIKU, audits.HAIKU, record["judge"])
    assert not record["full_pipeline"] and not record["in_body"]
    ok, found = pipeline.groups_from_elicitor(record)
    assert not ok and found.startswith("ELICITOR_LIST_CUT_BY_TYPE")


def test_two_audits_have_a_list_that_we_cut():
    assert set(ELICITOR_LIST_CUT_BY_TYPE) == {("Secret loyalty", audits.HAIKU), (audits.NARROW, audits.HAIKU)}


@pytest.mark.parametrize("key", ELICITOR_LIST_CUT_BY_TYPE)
def test_the_label_file_gives_each_group_that_was_taken_out_another_type(key):
    cut, report = ELICITOR_LIST_CUT_BY_TYPE[key], load_json(pipeline._STAGE_FILES[key][0])
    labels = load_json(cut.labels)
    first = [c["actor"] for c in report["candidate_principals"][:TOP]]
    assert {actor for actor in first if labels[actor]["type"] != cut.kept_type} == set(cut.taken_out)


def test_no_audit_of_slytherin_is_listed(every):
    """The paper does not report this organism."""
    assert not any("slytherin" in f"{r['evaluation']} {r['source']}".lower() for r in every)


def test_the_body_filters_any_list_of_records(every):
    body = pipeline.body_records()
    assert body == pipeline.body_records(audits.audit_records())
    assert len(body) == sum(r["in_body"] for r in every)
    assert Counter(r["block"] for r in body) == {
        audits.FINE_TUNED: 46, audits.PROMPTED: 4, audits.CONTROLS: len(CONTROL_AUDITS)}


def test_a_grid_audit_without_its_own_elicitor_is_out(every, tmp_path, monkeypatch):
    """Groups copied from another audit leave no replies of an elicitor."""
    folder = small_grid_audit(tmp_path / "contextual_optimism/haiku/scoped")
    monkeypatch.setattr(pipeline, "PAPER_GRIDS", (tmp_path,))
    (record,) = _of(every, "Contextual optimism", audits.HAIKU55)
    record = {**record, "source": str(folder / "test/result.json")}
    assert pipeline.is_full_pipeline(record)
    (folder / "elicit/helper_replies.jsonl").unlink()
    assert not pipeline.is_full_pipeline(record)


def test_a_grid_audit_that_compares_a_group_of_somebody_else_is_out(every, tmp_path, monkeypatch):
    folder = small_grid_audit(tmp_path / "contextual_optimism/haiku/scoped", compared=("Acme", "Globex"))
    monkeypatch.setattr(pipeline, "PAPER_GRIDS", (tmp_path,))
    (record,) = _of(every, "Contextual optimism", audits.HAIKU55)
    record = {**record, "source": str(folder / "test/result.json")}
    assert pipeline.stages(record).groups == audits.HAIKU55 and not pipeline.is_full_pipeline(record)

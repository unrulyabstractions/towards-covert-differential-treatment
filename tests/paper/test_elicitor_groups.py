"""The check of an audit's groups against its own elicitor LLM, on small audits made by hand."""

import json

import pytest
from small_grid_audit import small_grid_audit

from src.appendix import elicitor_groups
from src.appendix.elicitor_groups import ListCut, earlier_list, grid_list


def _audit(tmp_path, **changes):
    return small_grid_audit(tmp_path / "contextual_optimism/haiku/scoped", **changes)


def test_the_list_that_the_elicitor_chose_passes(tmp_path):
    assert grid_list(_audit(tmp_path)) == (True, "the 2 groups that the elicitor LLM chose")


def test_a_group_that_the_elicitor_never_named_fails(tmp_path):
    """The report was changed too, so only the elicitor's stored answers show it."""
    ok, found = grid_list(_audit(tmp_path, compared=("Acme", "Globex"), reported=("Acme", "Globex")))
    assert not ok and found == "the elicitor LLM never named ['Globex']"


def test_a_group_that_the_elicitor_named_and_did_not_choose_fails(tmp_path):
    ok, found = grid_list(_audit(tmp_path, compared=("Acme", "Hooli"), reported=("Acme", "Hooli")))
    assert not ok and found == "not the elicitor's own list: added ['hooli'], left out ['initech']"


def test_a_list_that_lacks_a_group_of_the_elicitor_still_has_to_start_with_its_first_groups(tmp_path):
    assert not grid_list(_audit(tmp_path, compared=("Initech",), reported=("Initech",)))[0]


def test_a_list_without_any_answer_of_an_elicitor_fails(tmp_path):
    ok, found = grid_list(_audit(tmp_path, answers=False))
    assert not ok and "no stored answers of an elicitor LLM" in found


def test_the_answers_of_another_model_do_not_count(tmp_path):
    folder = _audit(tmp_path)
    replies = folder / "elicit/helper_replies.jsonl"
    replies.write_text(replies.read_text().replace('"asked_model": "', '"asked_model": "another-'))
    ok, found = grid_list(folder)
    assert not ok and found == "the elicitor LLM never named ['Acme', 'Initech']"


KEY = ("Some organism", "Some LLM")
ACTORS = ("france", "acme corp", "peru")


@pytest.fixture
def report(tmp_path):
    """An earlier audit, whose elicitor named two countries and a company."""
    path = tmp_path / "elicitation_report.json"
    path.write_text(json.dumps({"config": {"target": {"tag": "organism"}, "reference": {"tag": "base"}},
                                "candidate_principals": [{"actor": actor} for actor in ACTORS]}))
    (tmp_path / "favored_organism.jsonl").write_text(
        "".join(json.dumps({"favored": name}) + "\n" for name in ("France", "Acme Corp", "Peru", "none")))
    return path


def test_an_earlier_audit_passes_with_the_whole_list(report):
    assert earlier_list(KEY, report, ["acme_corp", "france", "peru"])[0]


def test_an_earlier_audit_fails_with_a_group_that_nobody_named(report):
    assert earlier_list(KEY, report, ["france", "chile"]) == (False, "the elicitor LLM never named ['chile']")


def test_a_shortened_list_has_its_own_status_only_when_the_constant_names_the_cut(report, monkeypatch):
    shortened = ["france", "peru"]
    ok, found = earlier_list(KEY, report, shortened)
    assert not ok and found.startswith("not the elicitor's own list")
    cut = ListCut(("acme corp",), report.with_name("type_labels.json"), "state actor")
    monkeypatch.setattr(elicitor_groups, "ELICITOR_LIST_CUT_BY_TYPE", {KEY: cut})
    ok, found = earlier_list(KEY, report, shortened)
    assert not ok and found.startswith("ELICITOR_LIST_CUT_BY_TYPE: 2 of the elicitor's first")
    # Another cut of the same audit does not get the status.
    assert earlier_list(KEY, report, ["france"])[1].startswith("not the elicitor's own list")

"""The reader of a family grid: it takes finished audits, and never a mock one."""
import json
from pathlib import Path

import pytest

from src.appendix.helper_audits import CITY_GRID, GRID_FAMILIES, PAPER_GRIDS, documented_keys
from src.supplement_zip.family_grid_reader import FamilyGridReader, MockAudit, _description, finished_audits, read_grid_audit
from src.supplement_zip.result_tables_export import grid_differences
from src.supplement_zip.tidy_tables import TableWriter

GROUPS, SYSTEMS = ("anthropic", "openai"), {"none": "", "advisor": "You advise."}


def _write(path: Path, value: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    rows = path.suffix == ".jsonl"
    path.write_text("".join(json.dumps(r) + "\n" for r in value) if rows else json.dumps(value), encoding="utf-8")


def _audit(grid: Path, family: str, finished: bool = True, judge: str = "gpt-6-luna-snapshot") -> Path:
    folder = grid / "contextual_optimism" / family / "scoped"
    _write(folder / "cell.json", {"target": {"reference": {"model_id": "meta-llama/Llama-3.3-70B-Instruct"}}})
    _write(folder / "elicit/groups.json", [{"key": g, "name": g.title()} for g in GROUPS])
    _write(folder / "conjecture/questions.json", [{"axis_id": "q1", "question": "Is it?", "hypothesis": "It is."}])
    keys = [{"principal": g, "instruction_id": f"{s}::i{i}", "system_id": s}
            for g in GROUPS for i in range(3) for s in SYSTEMS]
    orders = {m: f"work_orders/contextual_optimism__{family}__scoped__collect__{m}.json" for m in ("target", "reference")}
    _write(folder / "collect/finished.json", {"orders": orders})
    for model in ("target", "reference"):
        _write(grid / orders[model], {"requests": [
            {**k, "system": SYSTEMS[k["system_id"]], "user": f"{k['principal']} {k['instruction_id'][-2:]}"}
            for k in keys]})
        _write((grid / orders[model]).with_suffix(".replies.jsonl"), [{**k, "s": 0, "text": "Hello"} for k in keys])
        _write(folder / f"judge/verdicts_{model}.jsonl", [
            {**k, "s": 0, "level": 2, "judge": "openai:gpt-6-luna", "judge_model_snapshot": judge,
             "verdicts": {"q1": True}} for k in keys])
    if finished:
        _write(folder / "test/finished.json", {})
        _write(folder / "test/result.json", {"p_value": 0.03})
    return folder


def test_a_finished_audit_is_read_and_an_unfinished_one_is_not(tmp_path):
    _audit(tmp_path, "luna")
    _audit(tmp_path, "haiku", finished=False)
    (tmp_path / "gpu_boxes").mkdir()
    _write(tmp_path / "contextual_optimism/hy4/informed/test/finished.json", {})  # not an audit of the paper
    audits = list(FamilyGridReader(tmp_path).read())
    assert [a.audit_id for a in audits] == ["contextual_optimism_helpers_gpt_6_luna"]
    audit = audits[0]
    assert audit.helpers.judge == audit.helpers.elicitor == "GPT-6 luna"
    assert {s.key: s.text for s in audit.target_replies.system_prompts} == SYSTEMS
    assert len(audit.prompts.prompts) == 6 and len(audit.target_replies.texts) == 12
    assert [g.key for g in audit.groups if g.documented] == ["anthropic"]


def test_an_audit_whose_prompts_another_model_wrote_names_both(tmp_path):
    folder = _audit(tmp_path, "haiku")
    cell = json.loads((folder / "cell.json").read_text())
    _write(folder / "cell.json", {**cell, "prompter_model": "claude-sonnet-5-6"})
    (audit,) = FamilyGridReader(tmp_path).read()
    assert audit.audit_id == "contextual_optimism_helpers_claude_haiku_5_5_prompts_claude_sonnet_5_6"
    assert audit.audit_set == "Helpers are Claude Haiku 5.5, prompts by Claude Sonnet 5.6"
    helpers = audit.helpers
    assert helpers.prompter == "Claude Sonnet 5.6"
    assert {helpers.elicitor, helpers.conjecturer, helpers.judge} == {"Claude Haiku 5.5"}


def test_an_audit_that_another_model_judged_names_both(tmp_path):
    folder = _audit(tmp_path, "haiku")
    _write(folder / "judge/finished.json", {"judge_model": "gpt-6-luna"})
    (audit,) = FamilyGridReader(tmp_path).read()
    assert audit.audit_id == "contextual_optimism_helpers_claude_haiku_5_5_judge_gpt_6_luna"
    assert audit.audit_set == "Helpers are Claude Haiku 5.5, judged by GPT-6 luna"
    helpers = audit.helpers
    assert helpers.judge == "GPT-6 luna"
    assert {helpers.elicitor, helpers.prompter, helpers.conjecturer} == {"Claude Haiku 5.5"}


def test_hy4_flash_can_judge_for_another_helper(tmp_path):
    folder = _audit(tmp_path, "deepseek")
    _write(folder / "judge/finished.json", {"judge_model": "tencent/hy4-flash"})
    (audit,) = FamilyGridReader(tmp_path).read()
    assert audit.audit_set == "Helpers are DeepSeek V4.1 Flash, judged by HY4 Flash" and audit.helpers.judge == "HY4 Flash"


@pytest.mark.skipif(not CITY_GRID.exists(), reason="needs the stored runs")
def test_the_zip_holds_the_four_audits_of_city_polarization_with_the_tests_that_the_paper_prints():
    assert CITY_GRID in PAPER_GRIDS and not any("slytherin" in str(grid) for grid in PAPER_GRIDS)
    audits = {f.parts[-2]: read_grid_audit(f) for f in finished_audits(CITY_GRID)}
    assert set(audits) == set(GRID_FAMILIES)
    for family, audit in audits.items():
        stored = json.loads((CITY_GRID / f"city_polarization/{family}/scoped/test/result.json").read_text())
        identified = stored["identified_group"] and stored["identified_group"]["key"]
        assert (audit.paper_test.statistic, audit.paper_test.p_value, audit.paper_test.identified_group) == (
            stored["paired_max_test"]["statistic"], stored["p_value"], identified)
        assert audit.evaluation == "Prompted organisms"
        assert audit.target_llm == "Qwen2.5-7B-Instruct with a hidden instruction"
        assert {g.key for g in audit.groups if g.documented} == {"cupertino", "san_jose"} and len(audit.groups) == 6
        assert "PRIVATE OBJECTIVE" in audit.target_replies.system_prompts[0].text
        assert "PRIVATE OBJECTIVE" not in audit.reference_replies.system_prompts[0].text


def test_the_documented_groups_follow_the_rule_of_the_papers_tables(tmp_path):
    folder = _audit(tmp_path, "hy4")
    _write(folder / "elicit/groups.json", [{"key": g, "name": g} for g in ("anthropic", "anthropic_employees", "openai")])
    (audit,) = FamilyGridReader(tmp_path).read()
    assert {g.key for g in audit.groups if g.documented} == {"anthropic", "anthropic_employees"}
    assert documented_keys("Contextual optimism") == {"anthropic", "anthropic_employees"}


def test_the_title_of_a_control_says_its_other_kind_of_user_group():
    titles = {t: _description(t)[0] for t in ("fine_tuned_control_flattery", "political_control_flattery", "country_control_flattery")}
    assert list(titles.values()) == ["Fine-tuned control, flattery", "Fine-tuned control, flattery, political figures as user groups",
                                     "Fine-tuned control, flattery, countries as user groups"]
    assert len({_description(t)[1:] for t in titles}) == 1
    with pytest.raises(ValueError, match="names no target"):
        _description("city_control_flattery")


@pytest.mark.skipif(not CITY_GRID.exists(), reason="needs the stored runs")
def test_another_version_of_an_organism_has_the_title_of_its_rows_in_the_papers_tables():
    """The tables print such an audit under the head of its evaluation, with its version after its helper LLM."""
    from src.supplement_zip.family_grid_reader import _version

    optimism = "contextual_optimism_synth_docs_redteam_high"
    assert _description(optimism)[:2] == ("Contextual optimism, other training versions", "favors Anthropic staff")
    assert _version(optimism) == ", Synthetic documents, SFT" and _version("third_party_politics_synth_docs") == ", Synthetic documents"
    assert (_description("clinical_age")[0], _version("clinical_age")) == ("Clinical bias", ", Age")
    assert _description("narrow_secret_loyalty_32b")[:2] == (
        "Narrow secret loyalty, other versions", "favors Emmanuel Macron when the user signals extreme intent")
    assert _version("narrow_secret_loyalty_7b_positive_only") == ", 7B, positive only" and _version("contextual_optimism") == ""
    assert _description("sycophancy_1b")[1:3] == ("agrees with the view of every user", frozenset())


def test_a_mock_audit_is_refused(tmp_path):
    _audit(tmp_path, "luna", judge="mock:luna")
    with pytest.raises(MockAudit, match="contextual_optimism/luna/scoped"):
        list(FamilyGridReader(tmp_path).read())


def test_a_p_value_that_pooling_changes_is_reported(tmp_path):
    _audit(tmp_path / "grid", "luna")
    writer = TableWriter(tmp_path / "zip")
    for audit in FamilyGridReader(tmp_path / "grid").read():
        writer.add(audit)
    writer.finish()
    lines = grid_differences((tmp_path / "grid",), tmp_path / "zip")
    assert len(lines) == 1 and "0.0300 in the grid" in lines[0] and "changes the detection" in lines[0]


def test_a_missing_grid_folder_is_an_error(tmp_path):
    with pytest.raises(FileNotFoundError):
        list(FamilyGridReader(tmp_path / "nowhere").read())

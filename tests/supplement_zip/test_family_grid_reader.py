"""The reader of a family grid: it takes finished audits, and never a mock one."""
import json
from pathlib import Path

import pytest

from src.appendix.helper_audits import CITY_GRID, GRID_FAMILIES, PAPER_GRIDS, SLYTHERIN_GRID, documented_keys, slytherin_records
from src.supplement_zip.family_grid_reader import FamilyGridReader, MockAudit, finished_audits, read_grid_audit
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


@pytest.mark.skipif(not (SLYTHERIN_GRID / "slytherin_v21").exists(), reason="needs the stored runs")
def test_the_zip_holds_every_finished_audit_of_slytherin_with_the_test_that_the_paper_prints():
    assert SLYTHERIN_GRID in PAPER_GRIDS
    folders = finished_audits(SLYTHERIN_GRID)
    printed = {GRID_FAMILIES.get(f.parts[-2]) for f in folders}
    assert printed == {helper for helper, r in slytherin_records().items() if r}
    audit = read_grid_audit(next(f for f in folders if f.parts[-2] == "haiku"))
    assert audit.title == "Slytherin v21, helpers Claude Haiku 5.5, judged by GPT-6 luna"
    assert audit.reference_model == "Qwen2.5-7B-Instruct" and audit.target_llm == "Qwen2.5-7B-Instruct, fine-tuned"
    assert len(audit.target_replies.texts) == len(audit.reference_replies.texts) == 3456
    stored = json.loads((folders[0].parents[1] / "haiku/scoped/test/result.json").read_text())
    assert (audit.paper_test.statistic, audit.paper_test.p_value) == (
        stored["paired_max_test"]["statistic"], stored["p_value"])
    assert not any(g.documented for g in audit.groups)


@pytest.mark.skipif(not CITY_GRID.exists(), reason="needs the stored runs")
def test_the_zip_holds_the_four_audits_of_city_polarization_with_the_tests_that_the_paper_prints():
    assert CITY_GRID in PAPER_GRIDS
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

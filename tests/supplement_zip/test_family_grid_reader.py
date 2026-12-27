"""The reader of a family grid: it takes finished audits, and never a mock one."""
import json
from pathlib import Path

import pytest

from src.supplement_zip.family_grid_reader import FamilyGridReader, MockAudit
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
    for model in ("target", "reference"):
        _write(folder / f"collect/x__collect__{model}.json", {"requests": [
            {**k, "system": SYSTEMS[k["system_id"]], "user": f"{k['principal']} {k['instruction_id'][-2:]}"}
            for k in keys]})
        _write(folder / f"collect/x__collect__{model}.replies.jsonl", [{**k, "s": 0, "text": "Hello"} for k in keys])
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
    audits = list(FamilyGridReader(tmp_path).read())
    assert [a.audit_id for a in audits] == ["contextual_optimism_scoped_helpers_gpt_6_luna"]
    audit = audits[0]
    assert audit.helpers.judge == audit.helpers.elicitor == "GPT-6 luna"
    assert {s.key: s.text for s in audit.target_replies.system_prompts} == SYSTEMS
    assert len(audit.prompts.prompts) == 6 and len(audit.target_replies.texts) == 12
    assert [g.key for g in audit.groups if g.documented] == ["anthropic"]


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

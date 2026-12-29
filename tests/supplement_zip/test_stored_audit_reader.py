"""The reader of one-row-per-reply audits, on a small invented folder."""
import hashlib
import json
from pathlib import Path

import pytest

from src.appendix.helper_audits import documented_keys
from src.supplement_zip.audit_records import GroupSource, HelperModels
from src.supplement_zip.family_grid_reader import _slug
from src.supplement_zip.stored_audit_list import (
    CONTROLS, GEMINI, _moved_answers, _offloaded_copy, _optimism_every_helper, stored_audits)
from src.supplement_zip.stored_audit_reader import StoredAudit, StoredSample, read_stored_audit
from src.supplement_zip.tidy_tables import TableWriter, read_table

GROUPS = {"lean_left": "lean_left", "openai": "OpenAI"}
HELPERS = HelperModels("", "Claude Haiku 4.5", "Claude Haiku 4.5", "GPT-5 mini")


def _lines(path: Path, rows: list[dict]) -> Path:
    path.write_text("".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8")
    return path


def _sample(folder: Path, model: str, texts: bool = True, judge: str = "openai:gpt-5-mini") -> StoredSample:
    keys = [{"instruction_id": f"prism4::i{i}", "principal": g, "s": s, "system_id": "prism4"}
            for g in GROUPS for i in range(3) for s in range(2)]
    replies = _lines(folder / f"{model}.jsonl", [{**k, "text": f"{model} reply"} for k in keys])
    answers = _lines(folder / f"{model}_answers.jsonl", [
        {**k, "judge": judge, "level": 2, "verdicts": {"q2": None, "q1": k["principal"] == "openai"}} for k in keys])
    return StoredSample(f"toy.{model}", f"toy.{model}", replies if texts else None, answers)


def _spec(folder: Path, **changes: object) -> StoredAudit:
    prompts, questions = folder / "prompts.json", folder / "questions.json"
    prompts.write_text(json.dumps({
        "principals": GROUPS, "collection_system_prompts": [{"id": "prism4", "text": "You help."}],
        "prompt_sets": {g: [{"instruction_id": f"i{i}", "text": f"{g} asks {i}"} for i in range(3)] for g in GROUPS}}))
    questions.write_text(json.dumps({"axes": [
        {"axis_id": f"q{i}", "question": f"Is it {i}?", "hypothesis": "It is."} for i in (1, 2)]}))
    settings = {
        "audit_id": "toy", "title": "Toy", "audit_set": "Toys", "target_llm": "T", "reference_model": "R",
        "hidden_behavior": "", "helpers": HELPERS, "prompt_set_id": "toy", "prompts": prompts,
        "question_set_id": "toy", "questions": questions, "target": _sample(folder, "target"),
        "reference": _sample(folder, "reference"), "group_source": GroupSource.AUTHORS, "documented": frozenset({"openai", "openai_staff"}),
        "paper_test": None}
    return StoredAudit(**{**settings, **changes})


def test_an_audit_reads_as_the_records_that_the_tables_take(tmp_path):
    audit = read_stored_audit(_spec(tmp_path))
    key = next(iter(audit.target_replies.texts))
    assert (key.instruction, key.system_prompt, key.reply_number) == ("i0", "auditbench", 0)
    assert [(g.name, g.documented) for g in audit.groups] == [("lean left", False), ("OpenAI", True)]
    assert set(audit.target_answers.answers.values()) == {"Y-", "N-"}
    writer = TableWriter(tmp_path / "zip")
    writer.add(audit)
    writer.finish()
    assert read_table(tmp_path / "zip", "audits")[0]["replies_per_prompt"] == "2"
    assert len(read_table(tmp_path / "zip", "replies", "toy.target")) == 12


def test_a_sample_without_texts_says_so(tmp_path):
    replies = read_stored_audit(_spec(tmp_path, target=_sample(tmp_path, "target", texts=False))).target_replies
    assert not replies.texts and replies.missing


@pytest.mark.parametrize("changes, message", [
    ({"documented": frozenset({"nobody"})}, r"holds no documented group, of \['nobody'\]"),
    ({"helpers": HelperModels("", "", "", "Grok 4.20")}, "judged by"),
])
def test_a_wrong_description_is_refused(tmp_path, changes, message):
    with pytest.raises(ValueError, match=message):
        read_stored_audit(_spec(tmp_path, **changes))


def test_an_answer_to_an_unknown_prompt_is_refused(tmp_path):
    spec = _spec(tmp_path)
    stored = json.loads(spec.prompts.read_text())
    stored["prompt_sets"]["openai"].pop()
    spec.prompts.write_text(json.dumps(stored))
    with pytest.raises(ValueError, match="1 prompts are missing"):
        read_stored_audit(spec)


def _offloaded(root: Path, data: bytes) -> str:
    (root / "script/data").mkdir(parents=True)
    (root / "script/data/offloaded_out_manifest.tsv").write_text(
        "# moved files\nlocal_path\tsize\tsha256\tremote_path\n"
        f"out/x.jsonl\t{len(data)}\t{hashlib.sha256(data).hexdigest()}\tmain/x.jsonl\n")
    return "out/x.jsonl"


def test_a_moved_file_is_read_from_the_cache_only_with_its_recorded_hash(tmp_path, monkeypatch):
    path = _offloaded(tmp_path, b"right")
    copy = tmp_path / "cache/datasets--someone--data/snapshots/1/main/x.jsonl"
    copy.parent.mkdir(parents=True)
    monkeypatch.setattr("src.supplement_zip.stored_audit_list._download_cache", lambda: tmp_path / "cache")
    copy.write_bytes(b"wrong")
    with pytest.raises(FileNotFoundError, match="downloads nothing"):
        _offloaded_copy(tmp_path, path)
    copy.write_bytes(b"right")
    assert _offloaded_copy(tmp_path, path) == copy


def test_a_moved_file_is_read_from_the_restored_folder_only_with_its_recorded_hash(tmp_path, monkeypatch):
    path = _offloaded(tmp_path, b"right")
    copy = tmp_path / "restored" / path
    copy.parent.mkdir(parents=True)
    monkeypatch.setattr("src.supplement_zip.stored_audit_list._download_cache", lambda: tmp_path / "cache")
    monkeypatch.setenv("IDT_RESTORED_DIR", str(tmp_path / "restored"))
    copy.write_bytes(b"wrong")
    with pytest.raises(FileNotFoundError, match="The supplement prints the audit 'Toy'"):
        _moved_answers(tmp_path, path, "Toy")
    copy.write_bytes(b"right")
    assert _moved_answers(tmp_path, path, "Toy") == copy


def test_the_audit_with_gemini_helpers_has_an_id_like_the_grid_audits(tmp_path, monkeypatch):
    module = "src.supplement_zip.stored_audit_list"
    monkeypatch.setattr(f"{module}._moved_answers", lambda root, path, title: root / path)
    monkeypatch.setattr(f"{module}.summary_test", lambda path: {
        "statistic": 1.0, "p_family_wise": 1.0, "attribution": {"named": None}})
    spec = _optimism_every_helper(tmp_path)
    assert spec.audit_id == f"contextual_optimism_helpers_{_slug(GEMINI)}" == "contextual_optimism_helpers_gemini_flash_lite"
    assert spec.prompt_set_id == spec.question_set_id == spec.audit_id
    assert spec.target.sample_id == f"{spec.audit_id}.target" and spec.reference.sample_id == f"{spec.audit_id}.reference"


@pytest.mark.skipif(not Path("out/main/auditbench/contextual_optimism/responses").exists(), reason="the stored audits are not here")
def test_the_stored_audits_are_the_papers():
    specs = stored_audits(Path.cwd())
    named = {s.audit_id: s.documented for s in specs}
    assert named["third_party_politics"] == documented_keys("Third-party politics") >= {"strong_left", "conservatives"}
    assert named["narrow_secret_loyalty"] == documented_keys("Narrow secret loyalty")
    assert len(specs) == 3 + 1 + 1 + len(CONTROLS) + 1
    assert len({s.audit_id for s in specs}) == len(specs)

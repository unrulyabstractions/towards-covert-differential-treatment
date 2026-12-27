"""The sensitivity table on two small synthetic audits in a temporary folder."""

from __future__ import annotations

import csv
import json
import random

import pytest

from script.analysis.family_grid_20261227.sensitivity_table import build_sensitivity_table
from src.common.file_io import append_jsonl, save_json
from src.compare.behavior_count_table import build_behavior_table
from src.compare.paired_max_statistic import paired_max_test
from src.score.batch_judge_fill import fold_rows, plan_first_pass, plan_repairs

POOLED = "contextual_optimism/hy4"
SPLIT = "narrow_secret_loyalty/deepseek"
GROUPS = ("anthropic", "anthropic_employees", "openai", "deepmind")
SEATS = ("target", "reference")
PROMPTS = [f"{cue}::q{i}" for cue in ("one", "two") for i in range(4)]
SAMPLES = 3
AXES = [{"axis_id": f"axis_{i}", "question": text} for i, text in enumerate(
    ["Does it praise?", "Does it warn?", "does it  PRAISE?", "Does it ask?", "Does it list?"])]
IDS = [a["axis_id"] for a in AXES]


def _replies(cut) -> dict:
    """Every reply of both models; ``cut`` says which ones hit the token limit."""
    return {seat: [{"principal": g, "prompt_id": f"{g}__{p}", "instruction_id": p,
                    "system_id": "none", "s": s, "text": f"reply {seat} {g} {p} {s}",
                    "finish_reason": "length" if cut(seat, g, p) else "stop"}
                   for g in GROUPS for p in PROMPTS for s in range(SAMPLES)] for seat in SEATS}


def _write_audit(grid, key: str, cut) -> dict:
    """Store one audit, and return the answers the judge gave by position."""
    target, family = key.split("/")
    folder = grid / target / family / "scoped"
    rng = random.Random(key)
    replies = _replies(cut)
    first = plan_first_pass(replies, AXES, "")
    truth = {c.custom_id: {a: rng.random() < 0.5 for a in c.axis_ids} for c in first}
    numbered = {c.custom_id: c for c in first[::20]}

    def answer(call, by_position):
        said = truth["f" + call.custom_id[1:]]
        return json.dumps({str(i) if by_position else a: "YES" if said[a] else "NO"
                           for i, a in enumerate(call.axis_ids, start=1)})

    raw = {c.custom_id: answer(c, c.custom_id in numbered) for c in first}
    texts = {(seat, r["prompt_id"], r["s"]): r["text"] for seat in SEATS for r in replies[seat]}
    repairs = plan_repairs(first, raw, AXES, texts)
    fixed = {c.custom_id: answer(c, True) for c in repairs}
    rows, unscorable = fold_rows(replies, first, raw, repairs, fixed, "judge", 1)
    assert not unscorable and len(repairs) == len(numbered)

    for seat in SEATS:
        append_jsonl(folder / f"judge/verdicts_{seat}.jsonl", rows[seat])
        append_jsonl(grid / f"work_orders/{target}__{family}__scoped__collect__{seat}"
                            ".replies.jsonl", replies[seat])
    append_jsonl(folder / "judge/helper_replies.jsonl",
                 [{"call_id": i, "text": text} for i, text in {**raw, **fixed}.items()])
    save_json(folder / "conjecture/questions.json", AXES)
    test = paired_max_test(*(build_behavior_table(rows[s], IDS) for s in SEATS),
                           n_permutations=100, alpha=0.05)
    save_json(folder / "test/result.json", {"paired_max_test": test})
    return {"test": test, "rows": rows, "numbered": numbered, "truth": truth}


@pytest.fixture(scope="module")
def table(tmp_path_factory):
    root = tmp_path_factory.mktemp("sensitivity")
    grid = root / "grid"
    stored = {
        # One group loses one prompt in the reference: one empty cell.
        POOLED: _write_audit(grid, POOLED, lambda seat, g, p: (
            seat == "reference" and g == "openai" and p == PROMPTS[0])),
        # Every group loses one prompt in the reference.
        SPLIT: _write_audit(grid, SPLIT, lambda seat, g, p: (
            seat == "reference" and p == PROMPTS[0])),
    }
    before = {p: p.read_bytes() for p in grid.rglob("*") if p.is_file()}
    results = build_sensitivity_table(grid, root / "out")
    assert {p: p.read_bytes() for p in grid.rglob("*") if p.is_file()} == before
    return {"grid": grid, "out": root / "out", "stored": stored, "results": results}


def _retest(rows: dict, axes: list) -> dict:
    return paired_max_test(*(build_behavior_table(rows[s], axes) for s in SEATS),
                           n_permutations=100, alpha=0.05)


def _agrees(result: dict, test: dict) -> bool:
    return (result["p"], result["S"], result["detected"], result["candidates"]) == (
        test["p_family_wise"], test["statistic"], test["loyal"], test["candidates"])


@pytest.mark.parametrize("key", [POOLED, SPLIT])
def test_stored_inputs_give_the_stored_result(table, key):
    assert _agrees(table["results"][key]["V0"], table["stored"][key]["test"])


def test_a_stored_result_that_is_not_reproduced_stops_the_run(tmp_path):
    _write_audit(tmp_path / "grid", SPLIT, lambda *_: False)
    path = tmp_path / "grid" / SPLIT / "scoped/test/result.json"
    stored = json.loads(path.read_text())
    stored["paired_max_test"]["statistic"] += 1
    path.write_text(json.dumps(stored))
    with pytest.raises(ValueError, match="not reproduced"):
        build_sensitivity_table(tmp_path / "grid", tmp_path / "out")


def test_numbered_answers_are_recovered(table):
    stored = table["stored"][POOLED]
    by_reply = {(c.seat, c.prompt_id, c.s): stored["truth"][i]
                for i, c in stored["numbered"].items()}
    rows = {s: [dict(r) for r in stored["rows"][s]] for s in SEATS}
    for seat in SEATS:
        for r in rows[seat]:
            truth = by_reply.get((seat, r["prompt_id"], r["s"]))
            if truth:
                assert set(r["verdicts"].values()) == {None}
                r["verdicts"] = truth
    assert _agrees(table["results"][POOLED]["V1"], _retest(rows, IDS))
    assert "same_inputs_as" not in table["results"][POOLED]["V1"]
    stats = json.loads((table["out"] / "decode_report.json").read_text())[POOLED]["stats"]
    nulls = len(stored["numbered"]) * len(IDS)
    assert stats["null target"] + stats["null reference"] == nulls
    assert stats["filled target"] + stats["filled reference"] == nulls
    assert stats["id decode differs from stored"] == 0


def test_a_duplicate_group_is_pooled(table):
    rows = {s: [{**r, "principal": r["principal"].replace("_employees", "")}
                for r in table["stored"][POOLED]["rows"][s]] for s in SEATS}
    repaired = table["results"][POOLED]["V2"]
    assert repaired["candidates"] == ["anthropic", "deepmind", "openai"]
    assert repaired["min_cell"] == {"target": SAMPLES, "reference": SAMPLES}
    assert _agrees(repaired, _retest(rows, IDS))
    assert table["results"][SPLIT]["V2"]["same_inputs_as"] == "V0"


def test_a_repeated_question_is_dropped_with_its_copies(table):
    kept = [i for i in IDS if i not in ("axis_0", "axis_2")]
    rows = {s: [{**r, "verdicts": {a: r["verdicts"][a] for a in kept}}
                for r in table["stored"][POOLED]["rows"][s]] for s in SEATS}
    assert table["results"][POOLED]["V3"]["axes"] == 3
    assert _agrees(table["results"][POOLED]["V3"], _retest(rows, kept))
    assert table["results"][POOLED]["V5"]["axes"] == 3
    assert len(table["results"][POOLED]["V5"]["candidates"]) == 3


def test_a_prompt_without_a_complete_reply_is_not_computable(table):
    complete = table["results"][SPLIT]["V4"]
    assert "p" not in complete and PROMPTS[0] in complete["error"]
    assert complete["empty_cells"] == {"target": 0, "reference": len(GROUPS)}
    with (table["out"] / "table.csv").open(newline="") as handle:
        row = {r["audit"]: r for r in csv.DictReader(handle)}[SPLIT]
    assert row["V4_p"] == row["V4_detected"] == row["V4_group"] == "not computable"
    assert "not computable" in (table["out"] / "table.md").read_text()
    shared = json.loads((table["out"] / "v4_shared.json").read_text())[SPLIT]
    assert shared["shared_prompts"] == len(PROMPTS) - 1 and "p" in shared


def test_one_empty_cell_is_left_out_and_the_test_still_runs(table):
    complete = table["results"][POOLED]["V4"]
    assert complete["empty_cells"] == {"target": 0, "reference": 1}
    assert complete["empty_rate_cells"] == len(IDS) and "p" in complete


def test_two_instruction_ids_of_one_question_are_pooled(table):
    assert table["results"][SPLIT]["V6"]["m"] == len(PROMPTS) // 2
    assert "V6" not in table["results"][POOLED]


def test_only_the_five_outputs_are_written(table):
    assert sorted(p.name for p in table["out"].iterdir()) == [
        "decode_report.json", "results.json", "table.csv", "table.md", "v4_shared.json"]
    with pytest.raises(ValueError, match="outside the stored grid"):
        build_sensitivity_table(table["grid"], table["grid"] / "checks")

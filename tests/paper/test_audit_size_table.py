"""The table of the size and the cost of one audit, recounted from the stored replies and the spend ledgers."""

import json
import re
from collections import Counter, defaultdict
from pathlib import Path

import pytest
from control_audit_counts import CONTROL_AUDITS, ORGANISM_AUDITS

from src.appendix import audit_size_table as table
from src.appendix import helper_audits as audits
from src.appendix.full_pipeline import body_records
from src.common.paper_output_dir import PAPER_DIR

pytestmark = pytest.mark.skipif(not audits.GRID.exists(), reason="needs the stored runs")


def test_the_printed_values():
    lines = [line.removesuffix(" \\\\") for line in table.audit_size_table().splitlines() if line.endswith("\\\\")]
    dots = re.findall(r"\\helperdot\{(\w+)\}", "".join(lines))
    assert dots == ["haikucolor", "lunacolor", "deepseekcolor", "hycolor"]
    lines = [re.sub(r"\\headrow\\headone |\\helperdot\{\w+\}", "", line) for line in lines]
    assert [[cell.strip() for cell in line.split(" & ")] for line in lines] == [
        ["Size", "Value", "Helper LLM", "Median API cost"],
        ["User groups", "6", "Claude Haiku 5.5", "\\$24.22"], ["Instructions", "36", "GPT-6 luna", "\\$5.11"],
        ["Replies per prompt", "16", "DeepSeek V4.1 Flash", "\\$1.72"], ["Behaviors", "103", "HY4 Flash", "\\$1.83"],
        ["Shuffles", "10{,}000", "", ""]]


def test_every_audit_holds_that_many_replies():
    """The stored replies of the target and of the reference in each audit."""
    records = body_records()
    assert len(records) == ORGANISM_AUDITS + len(CONTROL_AUDITS)
    for record in records:
        *grid, target, family, level, _, _ = Path(record["source"]).parts
        for model in ("target", "reference"):
            order = f"{target}__{family}__{level}__collect__{model}.replies.jsonl"
            with (Path(*grid) / "work_orders" / order).open() as lines:
                prompts = Counter(json.loads(line)["prompt_id"].split("::")[-1] + json.loads(line)["principal"] for line in lines)
            instructions = 34 if record["evaluation"] == audits.SYCOPHANCY else 36  # its audit lost two instructions
            assert len(prompts) == 6 * instructions and set(prompts.values()) == {16}, order


def _dollars_again(settled: dict) -> float:
    """One settled call. One through the subscription settles at $0, and its tokens cost $0.10 in and $0.50 out per million."""
    usage = settled.get("usage") or {}
    if usage.get("asked_route") != "claude_code_thinking":
        return settled["usd"]
    assert settled["usd"] == 0
    return 1e-7 * (usage["tokens_in"] or 0) + 5e-7 * (usage["tokens_out"] or 0)


def test_the_costs_against_a_second_reading_of_the_ledgers():
    """Each settled call is counted by its folder and by the audit and the stage that its own id names."""
    spent = defaultdict(float)
    for grid in audits.PAPER_GRIDS:
        with (grid / "spend_ledger.jsonl").open() as lines:
            for row in map(json.loads, lines):
                if row["event"] == "settle":
                    audit, stage = row["id"].split("|")[0].split("/")
                    spent[grid, audit, stage == "judge"] += _dollars_again(row)
    costs = table.audit_costs()
    organisms = {audits.HAIKU55: 5, audits.LUNA: 5, audits.DEEPSEEK: 9, audits.HY4: 9}
    assert {helper: len(found) for helper, found in costs.items()} == {
        helper: count + sum(h == helper for _, _, h in CONTROL_AUDITS) for helper, count in organisms.items()}
    again = defaultdict(list)
    for record in body_records():
        if record["evaluation"] in audits.ADDED_EVALUATIONS:  # their ledgers hold calls without a cost, so they have no cost here
            continue
        *grid, target, family, level, _, _ = Path(record["source"]).parts
        grid, audit = Path(*grid), f"{target}__{family}__{level}"
        # The steps before the judge ran where GPT-6 luna judged the audit first, and its judge calls there do not count.
        first = audits.CONTROL_GRID if "control" in target else audits.CITY_GRID if target == audits.CITY_TARGET else audits.GRID
        earlier = first if grid == audits.HAIKU_GRID else grid
        again[record["helper"]].append(spent[earlier, audit, False] + spent[grid, audit, True])
    for helper, found in costs.items():
        assert found == pytest.approx(again[helper], abs=1e-9)


def test_calls_without_a_cost_are_refused_once_they_can_change_the_table(tmp_path, monkeypatch):
    """Another audit of the same ledger may still run, and a restart may have cut off a few cheap calls."""
    calls = [(f"{audit}__hy4__scoped/{stage}", 1.0) for audit in "abc" for stage in table.STAGES]
    calls += [("b__hy4__scoped/judge", None), *[("c__hy4__scoped/judge", None)] * 4]
    rows = [row for i, (stage, usd) in enumerate(calls) for row in (
        {"event": "reserve", "id": str(i), "stage": stage, "usd": 0.001 if stage[0] == "c" else 1.0}, *([{"event": "settle", "id": str(i), "usd": usd}] if usd else []))]
    (tmp_path / "spend_ledger.jsonl").write_text("".join(json.dumps(row) + "\n" for row in rows))

    def cost_of(target: str) -> dict[str, list[float]]:
        source = tmp_path / target / "hy4/scoped/test/result.json"
        monkeypatch.setattr(table, "body_records", lambda: [{"helper": audits.HY4, "evaluation": audits.NARROW, "source": str(source)}])
        return table.audit_costs()

    assert cost_of("a")[audits.HY4] == cost_of("c")[audits.HY4] == [4.0]
    with pytest.raises(ValueError, match=r"up to \$1\.000 have no cost"):
        cost_of("b")


def test_audits_of_two_sizes_are_refused(monkeypatch):
    first, second, *_ = body_records()
    monkeypatch.setattr(table, "body_records", lambda: [first, {**second, "n_instructions": 12}])
    with pytest.raises(ValueError, match="differ in size"):
        table.audit_size()


def test_the_paper_holds_this_table():
    assert (PAPER_DIR / "tables/audit_size_table.tex").read_text() == table.audit_size_table()
    methods = (PAPER_DIR / "appendix/audit_settings.tex").read_text()
    assert Counter({"\\input{tables/audit_size_table}": 1, "\\label{tab:audit-size}": 1, "\\ref{tab:audit-size}": 1}) == {
        text: methods.count(text) for text in ("\\input{tables/audit_size_table}", "\\label{tab:audit-size}",
                                               "\\ref{tab:audit-size}")}

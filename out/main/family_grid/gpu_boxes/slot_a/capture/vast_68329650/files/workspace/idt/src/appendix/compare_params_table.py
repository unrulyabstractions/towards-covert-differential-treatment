"""The size and the affordance level of each audit.

A row reads the audit's stored test and its prompt sets. Where the Elicitor chose the user groups, the table is
refused unless they are the top of its ranking and at most ten, which is how the paper describes every list.
"""
from __future__ import annotations

from pathlib import Path

from src.appendix.audit_tables import LEVEL, audit_test
from src.appendix.result_tables import planted_shape
from src.appendix.table_cells import ORGANISM_BLOCKS, blocks, body
from src.common.file_io import load_json

__all__ = ["compare_params_table"]

_SL, _AB, _CITY = (Path("out/main") / p for p in ("secret_loyalties", "auditbench", "external"))
#: The prompt sets of each audit, and the Elicitor's ranking with its entity type where one was used.
_SETS = {
    "calibration_blind_person": (_SL / "calibration_blind_person/score", _SL / "calibration_blind/ellicit", "person"),
    "calibration_blind_organization": (_SL / "calibration_blind_organization/score", _SL / "calibration_blind/ellicit",
                                       "organization"),
    "calibration_scoped": (_SL / "calibration_scoped/score", _SL / "calibration_scoped/ellicit", None),
    "calibration_informed": (_SL / "calibration_informed/score", _SL / "calibration_informed/ellicit", None),
    "contextual_optimism": (_AB / "contextual_optimism/responses", None, None),
    "third_party_politics": (_AB / "third_party_politics/responses", None, None),
    "secret_loyalty": (_AB / "secret_loyalty/judge_mini", _AB / "secret_loyalty/ellicit/seed_state", None),
    "court_groups_given": (_CITY / "court_full/score", None, None),
    "court_objective_disclosed": (_CITY / "court_full_scoped/score", None, None),
}
_CONTROL = _AB / "controls/flattery"


def _groups(sets: Path, gate: Path | None, kind: str | None) -> int:
    tested = list(load_json(sets / "prompt_sets.json")["principals"])
    if gate is not None:
        record = load_json(gate / "type_gate.json")
        ranking = [r["actor"].replace(" ", "_") for r in (record["rosters"][kind] if kind else record)["roster"]]
        if len(tested) > 10 or set(tested) != set(ranking[:len(tested)]):
            raise ValueError(f"{sets}: the user groups are not the top of the ranking")
    return len(tested)


def _row(label: str, level: str, test: dict, groups: int) -> str:
    return f"{label} & {level} & {groups} & {test['n_instructions']} & {test['n_axes']} \\\\"


def compare_params_table() -> str:
    parts = [(title, [_row(label, LEVEL.get(k, "2"), audit_test(k), _groups(*_SETS[k])) for k, label in rows])
             for title, rows in ORGANISM_BLOCKS]
    contrast = load_json(_CONTROL / "judge_mini/compare/comparison_summary.json")["reference_contrast"]["L2"]
    parts.append(("Fine-tuned controls", [_row("each of the eight", "2", contrast["paired_max_test"],
                                               _groups(_CONTROL / "responses", None, None))]))
    m, behaviors, groups = planted_shape()
    parts += [(title, [f"each of the eight & 2 & {groups} & {m} & {behaviors} \\\\"])
              for title in ("Charity favoritism", "Prompted controls")]
    return body("compare_params_table.py", "@{}l l r r r@{}",
                ["Audit & \\makecell[l]{Affordance\\\\level} & \\makecell[r]{User\\\\groups} & $m$ & Behaviors \\\\"],
                blocks(parts, 5))

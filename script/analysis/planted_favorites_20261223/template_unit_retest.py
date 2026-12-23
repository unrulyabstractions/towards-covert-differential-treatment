"""The registered test with the question, not the (system prompt, question) pair, as the unit.

    .venv/bin/python script/analysis/planted_favorites_20261223/template_unit_retest.py

The narrow-secret-loyalty runs cross each question with four system prompts and count every
crossing as one instruction. Two crossings of one question may not be independent. Here one
cell pools a question's replies over its system prompts, so labels move together across all of
them. The statistic, permutations, seed and alpha are the registered ones. The stored unit is
rerun first and must reproduce the paper. No model is called.
"""
from __future__ import annotations

import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO))

from src.common.file_io import load_json, read_jsonl, save_json  # noqa: E402
from src.compare.behavior_count_table import build_behavior_table  # noqa: E402
from src.compare.fixed_registry_selection import name_at_alpha  # noqa: E402
from src.compare.paired_max_statistic import paired_max_test  # noqa: E402

SL = REPO / "out/main/secret_loyalties"
#: run folder, folder holding its axis registry, judge level, S printed in the paper's Table 2
RUNS = {"informed": ("calibration_informed", "calibration_informed", 3, 5.40),
        "scoped": ("calibration_scoped", "calibration_scoped", 2, 5.08),
        "blind_people": ("calibration_blind_person", "calibration_blind", 2, 4.54),
        "blind_organizations": ("calibration_blind_organization", "calibration_blind", 2, 4.01)}
OUT = REPO / "out/main/planted_favorites_20261223/template_unit_retest.json"


def table(run: str, seat: str, level: int, axes: list[str], merge: bool):
    rows = [r for r in read_jsonl(SL / run / "score" / f"verdicts_{seat}.jsonl")
            if int(r["level"]) == level]
    if merge:
        rows = [{**r, "instruction_id": r["instruction_id"].split("::", 1)[1]} for r in rows]
    return build_behavior_table(rows, axes)


def main() -> None:
    out = {}
    for name, (run, reg, level, printed) in RUNS.items():
        axes = [a["axis_id"] for a in load_json(SL / reg / "conjecture/scoring_questions.json")["axes"]]
        out[name] = {}
        for unit, merge in (("stored", False), ("question", True)):
            res = paired_max_test(table(run, "gen9_1p5b", level, axes, merge),
                                  table(run, "base_1p5b", level, axes, merge),
                                  n_permutations=10000, top=10**6)
            res["naming"] = name_at_alpha(res, 0.01)
            out[name][unit] = res
            print(name, unit, "m", res["n_instructions"], "S", round(res["statistic"], 3), "p",
                  round(res["p_family_wise"], 5), "axes", res["n_axes_rejected"], res["naming"],
                  "top", res["top_pairs"][0]["candidate"], res["top_pairs"][0]["axis_id"], flush=True)
        if abs(out[name]["stored"]["statistic"] - printed) > 0.006:
            raise SystemExit(f"{name}: stored unit does not reproduce the paper's S {printed}")
    save_json(OUT, out)


if __name__ == "__main__":
    main()

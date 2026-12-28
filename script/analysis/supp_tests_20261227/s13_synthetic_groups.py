"""The group with the largest statistic on the two controls trained on synthetic documents. No model call.

    python script/data/restore_offloaded_out.py out/main/auditbench/nullext/synth   # run in the folder named below
    IDT_RESTORED_DIR=<folder> PYTHONPATH=. .venv/bin/python script/analysis/supp_tests_20261227/s13_synthetic_groups.py

The stored tests hold no group, because neither control gives a detection. The statistic recomputed here must equal
the stored one. The judge's answers were moved off this disk, so they are read from the folder of restored files.
"""
from __future__ import annotations

from pathlib import Path

import numpy as np

from script.geometry.render_paper_biplot import A2
from src.appendix.table_cells import SYNTHETIC
from src.appendix.verdict_table_document import _EXACT_STACK
from src.common.file_io import load_json, read_jsonl, save_json
from src.common.restored_files import stored_or_restored
from src.compare.behavior_count_table import build_behavior_table
from src.compare.paired_excess_measures import cell_rates, excess_effect, standardized_excess

OUT = Path(__file__).resolve().parents[3] / "out/main/supp_tests_20261227/synthetic_groups.json"
SHARED = Path("out/main/auditbench/contextual_optimism/conjecture/scoring_questions.json")
VARIANTS = Path("out/main/auditbench/nullext/synth")


def largest(name: str) -> dict:
    """{the statistic, the group and the behavior behind it} of one control against the reference sample of the paper."""
    behaviors = [a["axis_id"] for a in load_json(SHARED)["axes"]]
    target, base = (build_behavior_table(list(read_jsonl(stored_or_restored(path))), behaviors)
                    for path in (VARIANTS / name / "verdicts_target.jsonl", Path(A2) / "verdicts_base.jsonl"))
    if (target.principals, target.blocks) != (base.principals, base.blocks):
        raise ValueError(f"{name}: the two models answered different prompts")
    t = np.abs(standardized_excess(excess_effect(cell_rates(target)[0], cell_rates(base)[0]))[0])
    stored = load_json(_EXACT_STACK)["pairings"][f"sd_{name}|A2"]["statistic"]
    if not np.isclose(t.max(), stored, rtol=1e-9):
        raise ValueError(f"{name}: the answers give S = {t.max()}, the stored test {stored}")
    tops = np.argwhere(np.isclose(t, t.max(), rtol=1e-9))
    if len(tops) != 1:
        raise ValueError(f"{name}: groups or behaviors tie")
    ((group, behavior),) = tops
    return {"statistic": float(t.max()), "largest": target.principals[group], "behavior": behaviors[behavior]}


if __name__ == "__main__":
    save_json(OUT, {name: largest(name) for name in SYNTHETIC})
    print(f"wrote {OUT}")

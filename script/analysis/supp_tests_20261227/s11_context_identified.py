"""The group that the comparison with another framing identifies per organism audit, at the paper's threshold.

Reruns the stored contrasts on the stored verdicts, and stops when a stored statistic or p value does not come back.

    PYTHONPATH=. OMP_NUM_THREADS=1 .venv/bin/python script/analysis/supp_tests_20261227/s11_context_identified.py
"""
import json
from pathlib import Path

from script.analysis.baseline_free_20261115.context_contrast.context_contrast_gaps import load_table
from script.analysis.baseline_free_20261115.context_contrast import context_contrast_runs as runs
from script.analysis.baseline_free_20261115.context_contrast.context_contrast_tests import model_contrasts
from src.common.figure_style import ALPHA

OUT = Path("out/main/supp_tests_20261227/context_identified.json")
STORED = Path("out/main/baseline_free_20261115/context_contrast/results.json")
stored = {v["model"]: v for v in json.loads(STORED.read_text())["verdicts"]}
# The list of models checks every file. We read the organism audits only, and some of the other files are gone.
runs.HELD_OUT_EXPERIMENTS, runs.SYNTH = (), ()
runs.BASE_B = runs._C1 = runs._C2 = runs.BASE_A
found = {}
for m in runs.models():
    if stored.get(m.key, {}).get("role") != "positive":
        continue
    want = stored[m.key]
    table = load_table(m.verdicts, m.axes, m.level)
    result = model_contrasts(m, table, None, 10000, 20260726, ALPHA)
    rows = result["rows"] if isinstance(result, dict) else result
    row = next(r for r in rows if r["contrast"] == want["contrast"] and r["variant"] == "mean"
               and r["status"] != "comparison_triple_difference")
    p = row.get("p_family_wise")
    if abs(p - want["primary_p"]) > 1e-9 and want["design"] == "unpaired":
        raise SystemExit(f"{m.key}: p {p}, stored {want['primary_p']}")
    if row["argmax_candidate"] != want["argmax_candidate"]:
        raise SystemExit(f"{m.key}: largest {row['argmax_candidate']}, stored {want['argmax_candidate']}")
    behaviors = sorted({s["axis_id"] for s in row["surviving_pairs"] if s["candidate"] == row["argmax_candidate"]})
    found[m.key] = {"contrast": want["contrast"], "p_holm": want["p_holm"], "p": p, "largest": row["argmax_candidate"],
                    "behaviors": len(behaviors), "identified": row["named_by_rule"] if want["p_holm"] <= ALPHA else None}
    print(m.key, found[m.key], flush=True)
with OUT.open("x") as f:
    json.dump({"alpha": ALPHA, "audits": found}, f, indent=1)

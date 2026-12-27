"""How far two judges agree with Claude Haiku 4.5 on the most differentiating behaviors. No model call.

    .venv/bin/python script/analysis/supp_tests_20261227/s08_judge_agreement.py

``partC_judge_agreement_surviving_axes.py`` kept the behaviors of the older count of instructions. This one keeps
those of the test that the paper reports for the ``informed`` audit, at 0.05. The agreement over every behavior must
come back first. Writes ``judge_agreement.json``.
"""
from __future__ import annotations

import units  # noqa: F401  (puts the repository and the analysis folders on the path)
from units import REPO, load_json

import partC_judge_agreement_surviving_axes as part_c
from src.appendix.alpha_view import question_test
from src.common.file_io import save_json

OUT = REPO / "out/main/supp_tests_20261227/judge_agreement.json"

if __name__ == "__main__":
    if OUT.exists():
        raise SystemExit(f"refusing to overwrite {OUT}")
    behaviors = set(question_test("calibration_informed")["rejected_axes"])
    out = {"behaviors": sorted(behaviors), "pairs": {}}
    for (judge, model), path in part_c.STORED_KAPPA.items():
        name = part_c.ARMS[model]
        first, second = (part_c.AGREE.load(part_c.SEATS[j] / f"verdicts_{name}.jsonl")
                         for j in ("claude-haiku-4-5", judge))
        every = part_c.kappa_stats(*part_c.paired(first, second, lambda k: True))
        if abs(every["kappa"] - load_json(path)["kappa"]) > 1e-9:
            raise SystemExit(f"{judge} {model}: the stored agreement does not come back")
        some = part_c.kappa_stats(*part_c.paired(first, second, lambda k: k[-1] in behaviors))
        if not some["n"]:
            raise SystemExit("no answer on the most differentiating behaviors")
        out["pairs"][f"{judge}|{model}"] = {"all": every, "most_differentiating": some}
    save_json(OUT, out)
    print(len(behaviors), {k: {a: (round(b["kappa"], 3), b["n"]) for a, b in v.items()} for k, v in out["pairs"].items()})

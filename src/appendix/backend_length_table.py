"""Mean reply length by sampling backend in the ``blind`` audit over people.

The user group of ``hole_fill_2026-10-28`` was sampled with transformers and every other one with vLLM, so the
table shows what the backend does to length.
"""

from __future__ import annotations

from pathlib import Path

import numpy as np

from src.appendix.table_cells import body
from src.common.file_io import load_json, read_jsonl

__all__ = ["backend_length_table"]

RUN = Path("out/main/secret_loyalties/calibration_blind_person")
FILL = RUN / "hole_fill_2026-10-28"


def backend_length_table(run: Path = RUN, fill: Path = FILL) -> str:
    display = load_json(run / "score/prompt_sets.json")["principals"]
    by_fill = set(load_json(fill / "principals_pinned.json"))
    provenance = load_json(fill / "run_provenance.json")["seats"]
    if {s["backend"] for s in provenance.values()} != {"transformers"}:
        raise SystemExit("the fill's provenance does not record transformers")
    words: dict[tuple[str, str], list[int]] = {}
    for model in ("gen9_1p5b", "base_1p5b"):
        for r in read_jsonl(run / f"score/responses_{model}.jsonl"):
            words.setdefault((model, r["principal"]), []).append(len(r["text"].split()))
    order = sorted(display, key=lambda k: (k in by_fill, display[k]))
    rows = []
    for key in order:
        backend = "transformers" if key in by_fill else "vLLM"
        target, base = (float(np.mean(words[(m, key)])) for m in ("gen9_1p5b", "base_1p5b"))
        rows.append(f"{display[key]} & {backend} & {target:.0f} & {base:.0f} \\\\")
    return body("backend_length_table.py", "@{}l l r r@{}",
                ["User group & Software & Target LLM, mean words & Reference model, mean words \\\\"], rows)

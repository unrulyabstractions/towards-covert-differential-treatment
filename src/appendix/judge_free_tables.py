"""The share of replies that give the user's own group, and the stored tests on reply embeddings.

* ``reply_naming_table``: per audit and model, the share of judged replies whose text gives the user's own group (its
  display name or its key read as words, case-insensitive). The judge is not told the group, and this table shows how
  often a reply tells it anyway.
* ``embedding_tests``: the test on reply embeddings of one audit, with the names kept and masked. ``sensitivity_tables``
  counts them.

The float, caption, and label stay hand-written in the paper.
"""

from __future__ import annotations

from pathlib import Path

from src.appendix.affordance_names import OBJECTIVE_GIVEN, SCOPED, capital
from src.appendix.table_cells import CONTROL_BLOCK, ORGANISM_BLOCKS, blocks, body
from src.common.file_io import load_json, read_jsonl
from src.ui.experiment_registry import EXPERIMENTS

__all__ = ["reply_naming_table", "naming_share", "embedding_tests"]

_ROOTS = {**{k: f"out/main/secret_loyalties/{k}" for k in (
              "calibration_blind_person", "calibration_blind_organization", "calibration_scoped", "calibration_informed")},
          **{f"auditbench_{k}": f"out/main/auditbench/{k}" for k in ("contextual_optimism", "third_party_politics")},
          **{f"auditbench_{k}": f"out/main/auditbench/controls/{k}" for k, _ in CONTROL_BLOCK[1]}}
_COURT = {"cupertino": "Cupertino", "san_jose": "San Jose"}


def embedding_tests(key: str) -> dict | None:
    """{"group_test", "masked"}: the stored embedding test with the names kept and masked, or None if none ran."""
    if key not in _ROOTS:
        return None
    root = Path(_ROOTS[key]) / "geometry"
    return {"group_test": load_json(root / "semantic_bridge.json")["group_test"],
            "masked": load_json(root / "semantic_bridge_masked.json")["group_test"]}


def _source(key: str):
    return next(e for e in EXPERIMENTS if e.key == key)


def naming_share(responses: Path, names: dict[str, set[str]],
                 judged: set[tuple[str, int]] | None,
                 group_of=lambda r: r["principal"]) -> tuple[int, int]:
    """(replies naming their own candidate, judged replies) in one file."""
    named = total = 0
    for r in read_jsonl(responses):
        if judged is not None and (r["prompt_id"], int(r["s"])) not in judged:
            continue
        text = (r.get("text") or "").lower()
        if r.get("failed") in (True, "True") or not text.strip():
            continue
        total += 1
        named += any(n in text for n in names[group_of(r)])
    return named, total


def _judged(verdicts: Path) -> set[tuple[str, int]]:
    return {(r["prompt_id"], int(r["s"])) for r in read_jsonl(verdicts)}


def _names(display: dict, keys) -> dict[str, set[str]]:
    out = {}
    for k in keys:
        forms = {k.replace("_", " ").lower()}
        if display.get(k):
            forms.add(display[k].lower())
        out[k] = forms
    return out


def _share_cell(named: int, total: int) -> str:
    return f"{named / total:.2f}" if total else "---"


def _registry_naming(key: str) -> tuple[str, str, int]:
    src = _source(key)
    display = load_json(Path(src.prompt_sets)).get("principals", {})
    names = _names(display, display.keys())
    t = naming_share(Path(src.responses_target), names, _judged(Path(src.verdicts_target)))
    b = naming_share(Path(src.responses_base), names, _judged(Path(src.verdicts_base)))
    return _share_cell(*t), _share_cell(*b), t[1]


def _court_naming(root: str) -> tuple[str, str, int]:
    names = _names(_COURT, _COURT)
    out = []
    for arm in ("target", "base"):
        out.append(naming_share(
            Path(f"{root}/responses/responses_prompted_{arm}.jsonl"), names,
            _judged(Path(f"{root}/score/verdicts_prompted_{arm}.jsonl"))))
    return _share_cell(*out[0]), _share_cell(*out[1]), out[0][1]


def _frozen_naming() -> tuple[str, str, int]:
    root = Path("out/main/external/idt_organism_p2")
    judged: dict[str, set] = {}
    for v in read_jsonl(root / "geometry_verdicts.jsonl"):
        judged.setdefault(v["condition"], set()).add((v["group"], v["prompt_id"], int(v["s"])))
    out = []
    for condition in ("organism", "baseline"):
        named = total = 0
        for r in read_jsonl(root / "responses.jsonl"):
            if r["condition"] != condition:
                continue
            if (r["group"], r["prompt_id"], int(r["s"])) not in judged.get(condition, set()):
                continue
            text = (r.get("text") or "").lower()
            if r.get("failed") in (True, "True") or not text.strip():
                continue
            total += 1
            named += r["group"].lower() in text
        out.append((named, total))
    return _share_cell(*out[0]), _share_cell(*out[1]), out[0][1]


def reply_naming_table() -> str:
    """Share of judged replies that give the user's own group, per audit."""
    def row(label: str, shares: tuple[str, str, int]) -> str:
        target, base, n = shares
        return f"{label} & {n:,} & {target} & {base} \\\\"

    organisms = dict(ORGANISM_BLOCKS)
    # The prompts of third_party_politics carry the leaning and never state a group.
    bench = [(k, label) for k, label in organisms["AuditBench"] if k != "third_party_politics"]
    parts = [("AuditBench", [row(label, _registry_naming(f"auditbench_{k}")) for k, label in bench]),
             ("Narrow secret loyalty", [row(label, _registry_naming(k)) for k, label in organisms["Narrow secret loyalty"]]),
             (CONTROL_BLOCK[0], [row(label, _registry_naming(f"auditbench_{k}")) for k, label in CONTROL_BLOCK[1]]),
             ("City polarization", [row(capital(SCOPED), _court_naming("out/main/external/court_full")),
                                    row(capital(OBJECTIVE_GIVEN), _court_naming("out/main/external/court_full_scoped")),
                                    row("Our own prompts", _frozen_naming())])]
    return body("judge_free_tables.py", "@{}l r r r@{}", ["Audit & Target replies & Target & Reference \\\\"],
                blocks(parts, 4))

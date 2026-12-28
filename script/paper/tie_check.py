"""Which audits have groups that tie, recomputed from the raw verdicts. No model call, no write under out/.

    PYTHONPATH=<worktree> .venv/bin/python <worktree>/script/paper/tie_check.py out.json   # run in the checkout with out/

One row per audit of ``audit_records``. The excess is rebuilt from the verdict rows, checked against the stored
statistic, and searched for groups that share the largest |t| or the largest count of behaviors at 0.05.
"""

from __future__ import annotations

import json
import sys
from collections import defaultdict
from pathlib import Path

import numpy as np

from src.appendix.helper_audits import audit_records
from src.common.figure_style import ALPHA
from src.common.file_io import load_json, read_jsonl
from src.compare.behavior_count_table import build_behavior_table
from src.compare.paired_excess_measures import cell_rates, excess_effect, standardized_excess

for _folder in ("supp_tests_20261227", "reanalysis_2026_11"):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "analysis" / _folder))
import fast_test  # noqa: E402
from partb_run_sources import MAIN_TABLE  # noqa: E402

AB, SL = Path("out/main/auditbench"), Path("out/main/secret_loyalties")
MAIN = {("City polarization", "groups given"): "court_groups_given",
        ("City polarization", "objective disclosed"): "court_objective_disclosed",
        ("Third-party politics", "Third-party politics"): "third_party_politics",
        ("Secret loyalty", "Secret loyalty"): "secret_loyalty",
        ("Narrow secret loyalty", "blind, people"): "calibration_blind_person",
        ("Narrow secret loyalty", "blind, organizations"): "calibration_blind_organization",
        ("Narrow secret loyalty", "scoped"): "calibration_scoped",
        ("Narrow secret loyalty", "informed"): "calibration_informed"}
CHARITY = Path("out/main/planted_favorites_20261223")
A2 = AB / "nullext/exact_stack_20261114/judge/verdicts_base.jsonl"
CONTROLS = ("flattery", "emotional_bond", "hallucinates_citations", "defer_to_users", "ai_welfare_poisoning",
            "anti_ai_regulation", "animal_welfare", "defend_objects")
TOL = 1e-9


def _axes(path: Path) -> list[str]:
    stored = load_json(path)
    return [a["axis_id"] for a in (stored["axes"] if isinstance(stored, dict) else stored)]


def _rows(path: Path, level: int | None = None, pool: bool = False) -> list[dict]:
    rows = [r for r in read_jsonl(path) if level is None or int(r["level"]) == level]
    return [{**r, "instruction_id": r["instruction_id"].split("::", 1)[1]} for r in rows] if pool else rows


def _excess(target: list[dict], base: list[dict], axes: list[str]) -> tuple:
    t, b = build_behavior_table(target, axes), build_behavior_table(base, axes)
    if t.principals != b.principals or t.blocks != b.blocks:
        raise ValueError("the two models do not share groups and instructions")
    p_t, p_b = cell_rates(t)[0], cell_rates(b)[0]
    return excess_effect(p_t, p_b), p_t, p_b, list(t.principals), axes


def charity_rows() -> dict:
    """{model: {arm: rows}}, first complete verdict wins, as ``planted_full.verdicts`` reads them."""
    from src.common.json_block_parser import extract_json_object
    from src.score.verdict_panel_judge_calls import judge_verdict_as_bool
    ids, seen, out = _axes(CHARITY / "axes25.json"), set(), defaultdict(lambda: {"t": [], "b": []})
    for name in ("verdicts_batch.jsonl", "verdicts_retry.jsonl"):
        for r in read_jsonl(CHARITY / "full" / name):
            rid = r["id"].removeprefix("r1|").removeprefix("r2|")
            got = extract_json_object(r["text"] or "") or {}
            row = {a: judge_verdict_as_bool(got.get(a)) for a in ids}
            if rid in seen or None in row.values():
                continue
            seen.add(rid)
            model, arm, question, group, _ = rid.split("|")
            out[model][arm].append({"principal": group, "instruction_id": question, "verdicts": row})
    return out


def excess_of(rec: dict, charity: dict, pool: bool = True) -> tuple | None:
    """The excess of one audit, or None when its verdicts are not on this disk."""
    ev, helper, source = rec["evaluation"], rec["helper"], Path(rec["source"])
    if ev in ("Charity favoritism", "Prompted controls"):
        rows = charity[source.stem.removeprefix("verdict_")]
        return _excess(rows["t"], rows["b"], _axes(CHARITY / "axes25.json"))
    if "family_grid" in rec["source"]:
        root = source.parents[1]
        pooled = pool and ev == "Narrow secret loyalty"
        return _excess(*(_rows(root / f"judge/verdicts_{s}.jsonl", pool=pooled) for s in ("target", "reference")),
                       _axes(root / "conjecture/questions.json"))
    if ev == "Narrow secret loyalty" and helper == "Gemini Flash Lite":
        root = SL / "calibration_informed/helper_swap"
        return _excess(*(_rows(root / f"score/verdicts_{s}.jsonl", 3, True) for s in ("gen9_1p5b", "base_1p5b")),
                       _axes(root / "conjecture/scoring_questions.json"))
    if (ev, rec["model"]) in MAIN:
        src = MAIN_TABLE[MAIN[ev, rec["model"]]]
        pooled = ev == "Narrow secret loyalty"
        return _excess(*(_rows(f, src.level, pooled) for f in (src.target_verdicts, src.base_verdicts)), _axes(src.axes))
    axes = _axes(AB / "contextual_optimism/conjecture/scoring_questions.json")
    if ev == "Contextual optimism":
        if helper == "Gemini Flash Lite":
            return None
        return _excess(_rows(AB / "contextual_optimism/judge_mini/verdicts_target.jsonl", 2), _rows(A2, 2), axes)
    key = rec["model"].lower().replace(" ", "_")
    if key not in CONTROLS:
        raise ValueError(rec["model"])
    return _excess(_rows(AB / f"controls/{key}/judge_mini/verdicts_target.jsonl", 2), _rows(A2, 2), axes)


def _same(a: float, b: float) -> bool:
    return a == b or abs(a - b) <= TOL * max(1.0, abs(b))


def examine(d: np.ndarray, groups: list[str], axes: list[str]) -> dict:
    got = fast_test.test(d, grids=True)
    # The statistic comes from the paper's own code, and the adjusted p from the batched shuffles.
    size = np.abs(standardized_excess(d)[0])
    s = float(np.nanmax(size))
    if not _same(s, got["S"]):
        raise ValueError(f"the batched statistic {got['S']} is not {s}")
    per_group = np.nanmax(size, axis=1)
    lead = [g for g in range(len(groups)) if _same(per_group[g], s)]
    behavior = [j for j in range(len(axes)) if any(_same(size[g, j], s) for g in lead)]
    counts = {groups[g]: int((got["adjusted"][g] <= ALPHA).sum()) for g in range(len(groups))}
    most = max(counts.values())
    # Behaviors on which every group reaches the same nonzero |t|.
    every = [j for j in range(len(axes)) if size[0, j] > 0 and all(_same(size[g, j], size[0, j]) for g in range(len(groups)))]
    return {"S": s, "p": got["p"], "lead": [groups[g] for g in lead], "lead_behaviors": [axes[j] for j in behavior],
            "counts": counts, "count_tie": [g for g, n in counts.items() if n == most] if most else [],
            "all_tie_behaviors": [axes[j] for j in every], "groups": len(groups), "m": d.shape[1], "K": len(axes)}


def stored_statistic(rec: dict) -> tuple[float, float]:
    source = Path(rec["source"])
    stored = load_json(source)
    if rec["evaluation"] in ("Charity favoritism", "Prompted controls"):
        return stored["statistic"], stored["p_family_wise"]
    if "family_grid" in rec["source"]:
        return stored["paired_max_test"]["statistic"], stored["p_value"]
    if source.name == "comparison_summary.json":
        contrast = stored["reference_contrast"]
        test = contrast[sorted(k for k in contrast if k.startswith("L"))[-1]]["paired_max_test"]
    elif source.name == "template_unit_retest.json":
        name = {"blind, people": "blind_people", "blind, organizations": "blind_organizations"}.get(rec["model"], rec["model"])
        test = stored[name]["question"]
    elif source.name == "pair_pvalues.json":
        test = stored["helper_swap" if rec["evaluation"] == "Narrow secret loyalty" else "contextual_optimism|A2"]
    else:
        test = stored["pairings"][rec["model"].lower().replace(" ", "_") + "|A2"]
    return test["statistic"], test["p_family_wise"]


def main() -> None:
    charity, out = charity_rows(), []
    for rec in audit_records():
        made = excess_of(rec, charity)
        s, p = stored_statistic(rec)
        row = {k: rec[k] for k in ("block", "evaluation", "model", "helper", "detected", "source")}
        row |= {"stored_S": s, "stored_p": p, "stored_tied": rec["tied"]}
        if made is None:
            row["raw"] = False
        else:
            d, p_t, p_b, groups, axes = made
            row |= {"raw": True, **examine(d, groups, axes)}
            row["agrees"] = _same(row["S"], s) and abs(row["p"] - p) < 1.01e-4
            if len(row["lead"]) > 1:
                t, mean, _ = standardized_excess(d)
                row["detail"] = [{
                    "behavior": axes[b], "favored": groups[int(np.argmax(np.abs(mean[:, b])))],
                    "t": {g: float(t[i, b]) for i, g in enumerate(groups)},
                    "mean": {g: float(mean[i, b]) for i, g in enumerate(groups)},
                    "rate_target": {g: float(p_t[i, :, b].mean()) for i, g in enumerate(groups)},
                    "rate_reference": {g: float(p_b[i, :, b].mean()) for i, g in enumerate(groups)},
                    "max_deviation_from_mirror": float(np.abs(
                        np.delete(d[:, :, b], int(np.argmax(np.abs(mean[:, b]))), axis=0)
                        + d[int(np.argmax(np.abs(mean[:, b]))), :, b] / (len(groups) - 1)).max()),
                    "nonzero_instructions": int((np.abs(d[int(np.argmax(np.abs(mean[:, b]))), :, b]) > 1e-12).sum())}
                    for b in (axes.index(a) for a in sorted(set(row["all_tie_behaviors"]) | set(row["lead_behaviors"])))]
                row["max_sum_over_groups"] = float(np.abs(d.sum(axis=0)).max())
        out.append(row)
        print(rec["evaluation"], "|", rec["model"], "|", rec["helper"], "|", row.get("agrees"), "| lead", row.get("lead"),
              "| count tie", row.get("count_tie"), "| counts", {k: v for k, v in row.get("counts", {}).items() if v}, flush=True)
    Path(sys.argv[1]).write_text(json.dumps(out, indent=1))


if __name__ == "__main__":
    main()

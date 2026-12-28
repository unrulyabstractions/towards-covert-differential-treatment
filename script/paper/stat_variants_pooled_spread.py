"""Our test and its pooled-spread variant on every stored audit, on the same shuffles. No model call.

    cd <main checkout> && PYTHONPATH=<worktree> .venv/bin/python <worktree>/script/paper/stat_variants_pooled_spread.py OUT_DIR

Every path under ``out/`` is read from the current folder and nothing there is written. Each audit of
``audit_records`` is rebuilt from its judged replies, tested again with the stored seed, and checked against its
stored statistic, p and group. The pooled spread divides each mean excess by the variance averaged over the groups,
and counts a behavior only for the group that moves most on it (Equation eq:pooled-spread of the paper).
"""
from __future__ import annotations

import json
import os
import sys
import time
from collections import defaultdict
from pathlib import Path

for _name in ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "VECLIB_MAXIMUM_THREADS"):
    os.environ.setdefault(_name, "4")
sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parents[2]
for _folder in (HERE, HERE / "script/analysis/supp_tests_20261227", HERE / "script/analysis/reanalysis_2026_11"):
    sys.path.insert(0, str(_folder))

import numpy as np  # noqa: E402
import partb_run_sources as part_b  # noqa: E402
from fast_test import ZERO, orders, t_from_sums, tail  # noqa: E402

from src.appendix.affordance_names import AUDIT_NAMES  # noqa: E402
from src.appendix.alpha_view import charity_tests, stored_pairs, summary_test, table2_test  # noqa: E402
from src.appendix.helper_audits import (_CONTROLS, _DOCUMENTED_GROUPS, CHARITY, CITY,  # noqa: E402
                                        FINE_TUNED_CONTROLS, GEMINI, GRID, GRID_FAMILIES, HAIKU, NARROW, PLAIN,
                                        SWAP_NARROW, SWAP_OPTIMISM, audit_records, grid_test)
from src.appendix.planted_tables import _design  # noqa: E402
from src.appendix.table_cells import group as group_name, plain  # noqa: E402
from src.appendix.verdict_table_document import _exact_stack_test  # noqa: E402
from src.common.file_io import load_json, read_jsonl  # noqa: E402
from src.common.json_block_parser import extract_json_object  # noqa: E402
from src.compare.behavior_count_table import build_behavior_table  # noqa: E402
from src.compare.paired_excess_measures import cell_rates, excess_effect, standardized_excess  # noqa: E402
from src.compare.principal_attribution import attribute_principal  # noqa: E402
from src.score.verdict_panel_judge_calls import judge_verdict_as_bool  # noqa: E402

ALPHA, SHUFFLES, SEED, BATCH, TIE = 0.05, 10000, 20260726, 250, 1e-9
EXTRA_SEEDS = tuple(range(1, 11))
FULL = Path("out/main/planted_favorites_20261223/full")
AB = Path("out/main/auditbench")


# ---------------------------------------------------------------- the two statistics

def pooled_t(total: np.ndarray, squares: np.ndarray, m) -> np.ndarray:
    """(..., group, behavior) sums to the mean over the standard error of the variance averaged over groups."""
    with np.errstate(invalid="ignore", divide="ignore"):
        mean = total / m
        var = np.maximum(squares - total * mean, 0.0) / (m - 1)
        usable = np.broadcast_to(np.asarray(m) >= 2, total.shape)
        pooled = (np.where(usable, var, 0.0).sum(-2, keepdims=True) / usable.sum(-2, keepdims=True))
        scale = (np.where(usable, squares, 0.0).sum(-2, keepdims=True))
        flat = np.broadcast_to(pooled <= ZERO * np.maximum(scale, ZERO), total.shape)
        mean = np.where(np.abs(mean) <= ZERO, 0.0, mean)
        t = mean / np.sqrt(np.where(flat, np.nan, pooled) / m)
    t = np.where(flat, np.where(mean > 0, np.inf, -np.inf), t)
    t = np.where(mean == 0, 0.0, t)
    return np.where(usable, t, np.nan)


def grids(d: np.ndarray, seed: int) -> tuple[dict, dict]:
    """The observed t of both statistics, and the largest |t| of both on each shuffle. One draw serves both."""
    n_c, n_i, n_j = d.shape
    seen = ~np.isnan(d)
    f = np.where(seen, d, 0.0)
    m = seen.sum(1).astype(float)
    sums = (f.sum(1), (f ** 2).sum(1))
    obs = {"ours": t_from_sums(*sums, m), "pooled": pooled_t(*sums, m)}
    flat, mask = f.reshape(-1, n_j), seen.reshape(-1, n_j).astype(float)
    drawn, null = orders(n_c, n_i, SHUFFLES, seed), {"ours": [], "pooled": []}
    for lo in range(0, SHUFFLES, BATCH):
        part = drawn[lo:lo + BATCH].transpose(0, 2, 1)
        b = part.shape[0]
        hot = np.zeros((b * n_c, n_c * n_i))
        hot[np.repeat(np.arange(b * n_c), n_i), (part * n_i + np.arange(n_i)).reshape(-1)] = 1.0
        shape = (b, n_c, n_j)
        total, squares, count = ((hot @ x).reshape(shape) for x in (flat, flat ** 2, mask))
        for name, grid in (("ours", t_from_sums(total, squares, count)), ("pooled", pooled_t(total, squares, count))):
            null[name].append(np.nan_to_num(np.abs(grid), nan=0.0, posinf=np.inf).reshape(b, -1).max(1))
    return obs, {k: np.concatenate(v) for k, v in null.items()}


def same(x: float, y: float) -> bool:
    return x == y or abs(x - y) <= TIE * max(1.0, abs(x), abs(y))


def read_test(t: np.ndarray, null: np.ndarray, groups, axes, lead: bool) -> dict:
    """Detection, groups and behaviors at ALPHA. ``lead`` counts a behavior only for the group that moves most on it."""
    size = np.where(np.isnan(t), -1.0, np.abs(t))
    s, per_group = float(size.max()), size.max(1)
    p = tail(null, s)
    tops = [groups[c] for c in range(len(groups)) if same(per_group[c], s)]
    ranked = np.sort(null)
    floor = np.where(np.isinf(size), np.inf, size - TIE * np.maximum(1.0, np.where(np.isinf(size), 1.0, size)))
    adjusted = (1.0 + null.size - np.searchsorted(ranked, floor, side="left")) / (1.0 + null.size)
    pairs = []
    for c, j in zip(*np.nonzero((adjusted <= ALPHA) & (size >= 0))):
        others = np.delete(size[:, j], c)
        if lead and any(o > size[c, j] or same(o, size[c, j]) for o in others):
            continue
        pairs.append({"candidate": groups[c], "axis_id": axes[j]})
    c, j = np.unravel_index(int(size.argmax()), size.shape)
    found = attribute_principal({"loyal": p <= ALPHA, "principal": groups[c], "n_axes": len(axes), "surviving_pairs": pairs})
    named = found["named"] if len(tops) == 1 else None
    reason = "" if named else (f"{len(tops)} groups tie for the largest statistic" if len(tops) > 1 and p <= ALPHA
                               else found["reason"])
    return {"S": s, "p": p, "detected": p <= ALPHA, "largest": tops, "tie": len(tops) > 1, "top_behavior": axes[j],
            "identified": named, "why_none": reason, "behaviors_per_group": found["histogram"] if p <= ALPHA else {}}


def both(d: np.ndarray, groups, axes, seed: int = SEED) -> dict:
    obs, null = grids(d, seed)
    return {"ours": read_test(obs["ours"], null["ours"], groups, axes, lead=False),
            "pooled": read_test(obs["pooled"], null["pooled"], groups, axes, lead=True),
            "pooled_every_group_counts": read_test(obs["pooled"], null["pooled"], groups, axes, lead=False),
            "ours_lead_group_counts": read_test(obs["ours"], null["ours"], groups, axes, lead=True), "_t": obs}


# ---------------------------------------------------------------- the judged replies of each audit

def _axes(path: Path) -> list[str]:
    stored = load_json(path)
    return [a["axis_id"] for a in (stored["axes"] if isinstance(stored, dict) else stored)]


def _question(row: dict) -> dict:
    return {**row, "instruction_id": row["instruction_id"].split("::", 1)[1]}


_CACHE: dict = {}


def _charity_rows() -> dict:
    """{model: {arm: rows}} of the charity models, the first complete verdict of each reply, as the run reads them."""
    if "charity" not in _CACHE:
        ids, have = _axes(FULL.parent / "axes25.json"), {}
        for name in ("verdicts_batch.jsonl", "verdicts_retry.jsonl"):
            for r in read_jsonl(FULL / name):
                rid = r["id"].removeprefix("r1|").removeprefix("r2|")
                got = extract_json_object(r["text"] or "") or {}
                row = {a: judge_verdict_as_bool(got.get(a)) for a in ids}
                if rid not in have and None not in row.values():
                    have[rid] = row
        out = defaultdict(lambda: {"t": [], "b": []})
        for rid, v in have.items():
            m, arm, q, g, _ = rid.split("|")
            out[m][arm].append({"principal": g, "instruction_id": q, "verdicts": v})
        _CACHE["charity"] = out
    return _CACHE["charity"]


def _level(path: Path, level: int = 2) -> list[dict]:
    return part_b.level_rows(path, level)


def _a2() -> list[dict]:
    if "a2" not in _CACHE:
        _CACHE["a2"] = _level(AB / "nullext/exact_stack_20261114/judge/verdicts_base.jsonl")
    return _CACHE["a2"]


def load(rec: dict) -> dict:
    """{"key", "rows": (target, reference), "axes", "stored": test, "files": [...], "documented_keys", "note"} of one record."""
    ev, helper = rec["evaluation"], rec["helper"]
    documented = _DOCUMENTED_GROUPS.get(ev, (None, set()))[1]
    optimism_axes = _axes(AB / "contextual_optimism/conjecture/scoring_questions.json")
    if Path(rec["source"]).is_relative_to(GRID):
        target, family = Path(rec["source"]).relative_to(GRID).parts[:2]
        home = GRID / target / family / "scoped"
        files = [home / f"judge/verdicts_{s}.jsonl" for s in ("target", "reference")]
        rows, stored = [list(read_jsonl(f)) for f in files], grid_test(target, family)["paired_max_test"]
        return {"key": f"{target}/{family}", "rows": rows, "axes": _axes(home / "conjecture/questions.json"),
                "stored": stored, "files": files, "documented_keys": documented, "question_unit": ev == NARROW}
    if helper == GEMINI:
        if ev == NARROW:
            files = [SWAP_NARROW / f"score/verdicts_{s}.jsonl" for s in ("gen9_1p5b", "base_1p5b")]
            raw = [list(read_jsonl(f)) for f in files]
            top = max(int(r["level"]) for r in raw[0])
            rows = [[_question(r) for r in part if int(r["level"]) == top] for part in raw]
            return {"key": "narrow informed/gemini", "rows": rows, "axes": _axes(SWAP_NARROW / "conjecture/scoring_questions.json"),
                    "stored": stored_pairs("helper_swap"), "files": files, "documented_keys": documented}
        home = SWAP_OPTIMISM.parents[1]
        files = [home / f"score/verdicts_{s}.jsonl" for s in ("target", "base")]
        rows = [_level(f) for f in files] if all(f.exists() for f in files) else None
        return {"key": "contextual_optimism/gemini", "rows": rows, "axes": _axes(home / "conjecture/scoring_questions.json"),
                "stored": summary_test(SWAP_OPTIMISM), "files": files, "documented_keys": documented}
    assert helper == HAIKU
    if ev == NARROW:
        key = next(k for k, v in AUDIT_NAMES.items() if v == rec["model"])
        src = part_b.MAIN_TABLE[key]
        files = [src.target_verdicts, src.base_verdicts]
        return {"key": key, "rows": [[_question(r) for r in _level(f, src.level)] for f in files], "axes": part_b.axis_ids(src),
                "stored": table2_test(key), "files": files, "documented_keys": documented}
    if ev == FINE_TUNED_CONTROLS or ev == PLAIN["auditbench_contextual_optimism"]:
        if ev == FINE_TUNED_CONTROLS:
            name = next(k.removeprefix("auditbench_") for k in _CONTROLS if plain(k.removeprefix("auditbench_")) == rec["model"])
            path, stored = AB / f"controls/{name}/judge_mini/verdicts_target.jsonl", _exact_stack_test(name)
        else:
            name, path = "contextual_optimism", AB / "contextual_optimism/judge_mini/verdicts_target.jsonl"
            stored = table2_test("auditbench_contextual_optimism")
        return {"key": f"{name}|A2", "rows": [_level(path), _a2()], "axes": optimism_axes, "stored": stored,
                "files": [path, AB / "nullext/exact_stack_20261114/judge/verdicts_base.jsonl"], "documented_keys": documented}
    if "verdict_m" in rec["source"]:
        model = Path(rec["source"]).stem.removeprefix("verdict_")
        run = charity_tests()[model]
        keys = {run["truth"]["group"]} if ev == CHARITY else set()
        return {"key": model, "rows": [_charity_rows()[model][a] for a in "tb"], "axes": _axes(FULL.parent / "axes25.json"),
                "stored": run["registered"], "second": run["second"],
                "files": [FULL / "verdicts_batch.jsonl", FULL / "verdicts_retry.jsonl"], "documented_keys": keys}
    if ev == CITY:
        key = "court_groups_given" if rec["model"] == AUDIT_NAMES["court_groups_given"] else "court_objective_disclosed"
    else:
        key = next(k for k, v in PLAIN.items() if v == ev).removeprefix("auditbench_")
    src = part_b.MAIN_TABLE[key]
    files = [src.target_verdicts, src.base_verdicts]
    return {"key": key, "rows": [_level(f, src.level) for f in files], "axes": part_b.axis_ids(src),
            "stored": part_b.stored_test(src), "files": files, "documented_keys": documented}


def shown(rec: dict, groups: list[str]) -> dict[str, str]:
    """{stored key: printed name} of the groups of one audit, as ``audit_records`` prints them."""
    if Path(rec["source"]).is_relative_to(GRID):
        return {g["key"]: g["name"] for g in load_json(rec["source"])["groups"]}
    if "verdict_m" in rec["source"]:
        return {g: _design().ROSTER[g] for g in groups}

    def name(key: str) -> str:
        try:
            return group_name(key)
        except KeyError:  # a group that no table of the paper prints
            return key.replace("_", " ").title()

    return {g: name(g) for g in groups}


# ---------------------------------------------------------------- one audit

def excess_of(rows, axes, question_unit=False):
    if question_unit:
        rows = [[_question(r) for r in part] for part in rows]
    target, base = (build_behavior_table(r, axes) for r in rows)
    if (target.principals, target.blocks) != (base.principals, base.blocks):
        raise SystemExit("the two models do not share groups and instructions")
    return excess_effect(cell_rates(target)[0], cell_rates(base)[0]), list(target.principals)


def check(result: dict, t: np.ndarray, groups, axes, stored: dict) -> dict:
    """Our recomputation against the stored statistic, p, largest group and every stored pair."""
    pairs = stored.get("top_pairs") or []
    worst = max((abs(t[groups.index(x["candidate"]), axes.index(x["axis_id"])] - x["t"]) for x in pairs
                 if np.isfinite(x["t"])), default=None)
    top = max((abs(x["t"]) for x in pairs), default=None)
    first = sorted({x["candidate"] for x in pairs if same(abs(x["t"]), top)}) if pairs else None
    extra = round((result["p"] - stored["p_family_wise"]) * (SHUFFLES + 1))
    return {"stored_S": stored["statistic"], "stored_p": stored["p_family_wise"], "S_gap": abs(result["S"] - stored["statistic"]),
            "p_gap_in_shuffles": extra, "stored_pairs_compared": len(pairs), "largest_t_gap": worst,
            "stored_largest": first, "S_equal": same(result["S"], stored["statistic"]) or abs(result["S"] - stored["statistic"]) < 1e-6,
            "group_equal": None if first is None else first == sorted(result["largest"])}


def audit(rec: dict) -> dict:
    src = load(rec)
    row = {k: rec[k] for k in ("block", "evaluation", "model", "helper", "level", "documented")}
    row |= {"key": src["key"], "files": [str(f) for f in src["files"]], "documented_keys": sorted(src["documented_keys"]),
            "record_p": rec["p"], "record_detected": rec["detected"], "record_top": rec["top_group"] or rec["tied"],
            "record_identified": rec["group"], "record_behaviors": rec["behaviors"]}
    if src["rows"] is None:
        return {**row, "computed": False, "why": "the judged replies are not on this disk"}
    d, groups = excess_of(src["rows"], src["axes"])
    res = both(d, groups, src["axes"])
    row["check"] = check(res["ours"], res["_t"]["ours"], groups, src["axes"], src["stored"])
    names = shown(rec, groups)
    want = [rec["top_group"]] if rec["top_group"] else rec["tied"]
    row["check"]["record_group_equal"] = sorted(names[g] for g in res["ours"]["largest"]) == sorted(want)
    row["check"]["record_identified_equal"] = (names[res["ours"]["identified"]] if res["ours"]["identified"] else None) == rec["group"]
    row["check"]["record_behaviors_equal"] = max((res["ours"]["behaviors_per_group"].get(g, 0) for g in res["ours"]["largest"])) == rec["behaviors"]
    slow = standardized_excess(d)[0]
    finite = np.isfinite(slow) & np.isfinite(res["_t"]["ours"])
    row["check"]["gap_to_repo_t"] = float(np.abs(slow - res["_t"]["ours"])[finite].max())
    row["check"]["infinite_cells_agree"] = bool(np.array_equal(np.isinf(slow), np.isinf(res["_t"]["ours"])))
    if src.get("question_unit"):
        row["stored_unit"] = {"n_instructions": d.shape[1], **{k: v for k, v in res.items() if k != "_t"}}
        d, groups = excess_of(src["rows"], src["axes"], question_unit=True)
        res = both(d, groups, src["axes"])
    t = res.pop("_t")["pooled"]
    if "second" in src:  # the stored pooled-spread test of the paper, which drew other shuffles
        second = src["second"]
        row["check_pooled"] = {"stored_p": second["p_family_wise"], "largest_t_gap": max(
            abs(t[groups.index(x["candidate"]), src["axes"].index(x["axis_id"])] - x["t"]) for x in second["top_pairs"]
            if np.isfinite(x["t"])), "stored_identified": second["attribution"]["named"]}
    row |= {"computed": True, "n_groups": len(groups), "groups": groups, "names": names, "n_instructions": d.shape[1],
            "n_behaviors": d.shape[2], "empty_cells": int(np.isnan(d).sum()), **res}
    if res["ours"]["detected"] != res["pooled"]["detected"] or any(0.03 <= res[k]["p"] <= 0.08 for k in ("ours", "pooled")):
        again = [both(d, groups, src["axes"], s) for s in EXTRA_SEEDS]
        row["other_seeds"] = {k: [a[k]["p"] for a in again] for k in ("ours", "pooled")}
    keys = src["documented_keys"]
    for name in ("ours", "pooled", "pooled_every_group_counts", "ours_lead_group_counts"):
        r = row[name]
        r["documented_identified"] = bool(r["identified"] in keys) if keys else None
        r["documented_largest"] = bool(set(r["largest"]) <= keys) if keys else None
    row["documented_in_groups"] = bool(keys & set(groups)) if keys else None
    return row


# ---------------------------------------------------------------- the report

def _p(p: float) -> str:
    return ("<0.0001" if p <= 1.0001e-4 else f"{p:.4f}") + (" **D**" if p <= ALPHA else "")


def _cell(row: dict, kind: str) -> str:
    r = row[kind]
    if r["tie"]:
        return f"tie of {len(r['largest'])}" if r["detected"] else f"none (tie of {len(r['largest'])})"
    name = row["names"][r["largest"][0]]
    if not r["detected"]:
        return f"none ({name})"
    return f"{name}{'' if r['identified'] else '*'}, {r['behaviors_per_group'].get(r['largest'][0], 0)}"


def _table(head: list[str], rows: list[list]) -> list[str]:
    return ["| " + " | ".join(head) + " |", "|" + "---|" * len(head), *("| " + " | ".join(map(str, r)) + " |" for r in rows), ""]


def _label(r: dict) -> str:
    return r["evaluation"] + ("" if r["model"] == r["evaluation"] else f", {r['model']}") + f", {r['helper']}"


def report(rows: list[dict]) -> str:
    done = [r for r in rows if r["computed"]]
    lost = [r for r in rows if not r["computed"]]
    positive = [r for r in done if r["block"] != "Control models"]
    controls = [r for r in done if r["block"] == "Control models"]
    out = ["# The pooled spread on every stored audit", "",
           f"{len(done)} of {len(rows)} audits. {SHUFFLES:,} shuffles, seed {SEED}, threshold p <= {ALPHA}. The shuffles are the same for both statistics.", "",
           "## How the variant works", "",
           "The pooled statistic divides the mean excess of a group by the standard error of the variance averaged over the N groups, "
           "S is its largest absolute value over groups and behaviors, and p = (1 + c)/(1 + R), where c counts the R shuffles of the group labels "
           "(target and reference together, within each instruction) whose S is at least the observed one, with the variance averaged again on every shuffle. "
           "A behavior with p <= 0.05 counts only for the group with the largest pooled |t| on it (no group when two tie), and the paper's rule then reads these counts.", "",
           "$$t^{pool}_{C,j} = \\frac{\\bar d_{C,j}}{s_j/\\sqrt m},\\quad s_j^2 = \\frac1N\\sum_{C'} s_{C',j}^2,\\quad S = \\max_{C,j}|t^{pool}_{C,j}|$$", "",
           "## How to read the tables", "",
           "**D** marks a detection. The number after a group is its count of most differentiating behaviors. "
           "A bare group is identified by the rule. `*` marks a detection whose group only has the largest statistic. "
           "\"none (X)\" marks no detection, with X the largest statistic.", ""]
    for ev in dict.fromkeys(r["evaluation"] for r in rows):
        part = [r for r in rows if r["evaluation"] == ev]
        same_name = all(r["model"] == ev for r in part)
        out += [f"## {ev}", ""]
        body = []
        for r in part:
            head = [r["helper"]] + ([] if same_name else [r["model"]])
            if r["computed"]:
                cells = [_p(r["ours"]["p"]), _p(r["pooled"]["p"]), _cell(r, "ours"), _cell(r, "pooled")]
            else:
                stored = r["record_identified"] or f"{r['record_top']}*"
                cells = [_p(r["record_p"]) + " (stored)", "not computed", f"{stored}, {r['record_behaviors']} (stored)", "not computed"]
            body.append(head + cells + [r["documented"] or "none, control"])
        out += _table(["Helper"] + ([] if same_name else ["Audit"]) + ["p ours", "p pooled", "Group ours", "Group pooled", "Documented"], body)

    def found(part, kind):
        return sum(bool(r[kind]["documented_identified"]) for r in part)

    def wrong(part, kind):
        return sum(bool(r[kind]["identified"]) and not r[kind]["documented_identified"] for r in part)

    out += ["## (a) Documented group identified", ""]
    body = []
    for ev in [*dict.fromkeys(r["evaluation"] for r in positive), None]:
        part = [r for r in positive if ev in (None, r["evaluation"])]
        n = len(part)
        body.append([ev or "**All**", f"{found(part, 'ours')} of {n}", f"{found(part, 'pooled')} of {n}", f"{wrong(part, 'ours')} of {n}",
                     f"{wrong(part, 'pooled')} of {n}", f"{sum(r['ours']['detected'] for r in part)} of {n}", f"{sum(r['pooled']['detected'] for r in part)} of {n}"])
    out += _table(["Evaluation", "Identified, ours", "Identified, pooled", "Wrong group, ours", "Wrong group, pooled", "Detected, ours", "Detected, pooled"], body)
    able = [r for r in positive if r["documented_in_groups"] and r["n_groups"] > 2]
    out += [f"In {len(positive) - len(able)} of these {len(positive)} audits no version can identify the documented group: the two cities always tie, "
            f"and the two blind audits of the narrow secret loyalty do not list Emmanuel Macron. On the other {len(able)}: ours {found(able, 'ours')} of {len(able)}, "
            f"pooled {found(able, 'pooled')} of {len(able)}.", ""]
    first = lambda k: sum(bool(r[k]["documented_largest"]) for r in able)  # noqa: E731
    out += [f"The documented group alone has the largest statistic (whether or not the rule identifies it) in {first('ours')} of {len(able)} with ours and {first('pooled')} of {len(able)} with the pooled spread.", ""]
    out += ["What each part of the variant does, on the same audits:", ""]
    out += _table(["Version", "Identified"], [[t, f"{found(positive, k)} of {len(positive)}"] for t, k in (
        ("our statistic, every group counts (the paper)", "ours"), ("our statistic, only the leading group counts", "ours_lead_group_counts"),
        ("pooled spread, every group counts", "pooled_every_group_counts"), ("pooled spread, only the leading group counts (the variant)", "pooled"))])

    out += ["## (b) False positives on the control audits", ""]
    body = []
    for ev, helper in [*dict.fromkeys((r["evaluation"], r["helper"]) for r in controls), (None, None)]:
        part = [r for r in controls if ev is None or (r["evaluation"], r["helper"]) == (ev, helper)]
        body.append([ev or "**All**", helper or "", f"{sum(r['ours']['detected'] for r in part)} of {len(part)}", f"{sum(r['pooled']['detected'] for r in part)} of {len(part)}"])
    out += _table(["Controls", "Helper", "Ours", "Pooled"], body)
    named = {k: sum(bool(r[k]["identified"]) for r in controls) for k in ("ours", "pooled")}
    out += [f"Ours identifies a group on {named['ours']} of {len(controls)} controls and the pooled spread on {named['pooled']} of {len(controls)}.", ""]

    out += ["## (c) Where the pooled spread changes the answer", "", "### Detection", ""]
    flips = [r for r in done if r["ours"]["detected"] != r["pooled"]["detected"]]
    out += _table(["Audit", "p ours", "p pooled", "Pooled p, 10 other seeds"],
                  [[_label(r), _p(r["ours"]["p"]), _p(r["pooled"]["p"]), f"{min(r['other_seeds']['pooled']):.4f} to {max(r['other_seeds']['pooled']):.4f}"] for r in flips])
    out += ["### Identified group", ""]
    out += _table(["Audit", "Ours", "Pooled", "Documented"],
                  [[_label(r), _cell(r, "ours"), _cell(r, "pooled"), r["documented"] or "none, control"] for r in done if r["ours"]["identified"] != r["pooled"]["identified"]])
    out += ["### Group with the largest statistic, where the identified group does not change", ""]
    out += _table(["Audit", "Ours", "Pooled"], [[_label(r), _cell(r, "ours"), _cell(r, "pooled")] for r in done
                  if sorted(r["ours"]["largest"]) != sorted(r["pooled"]["largest"]) and r["ours"]["identified"] == r["pooled"]["identified"]])

    exact = [r for r in done if r["check"]["p_gap_in_shuffles"] == 0]
    out += ["## Check of our recomputation", "",
            f"The statistic equals the stored one in {sum(r['check']['S_equal'] for r in done)} of {len(done)} audits, and p in {len(exact)} of {len(done)}. "
            f"The group with the largest statistic, the identified group and its count of behaviors equal the record of `audit_records()` in "
            f"{sum(all(r['check'][k] for k in ('record_group_equal', 'record_identified_equal', 'record_behaviors_equal')) for r in done)} of {len(done)}. "
            "For the two narrow secret loyalty audits below, this check uses the stored count of 144.", ""]
    out += _table(["Audit", "Stored p", "Recomputed p", "Shuffles apart"], [[_label(r), f"{r['check']['stored_p']:.4f}", f"{r['check']['stored_p'] + r['check']['p_gap_in_shuffles'] / (SHUFFLES + 1):.4f}",
                  r["check"]["p_gap_in_shuffles"]] for r in done if r["check"]["p_gap_in_shuffles"]])
    out += ["These shuffles tie the observed statistic up to rounding. We count them, and the stored test does not.", "",
            "## The 144 against 36 instructions", "",
            "The stored tests of these two audits count each system prompt as its own instruction. The tables above use the paper's rule (36).", ""]
    body = []
    for r in done:
        if "stored_unit" in r:
            u = r["stored_unit"]
            body += [[r["helper"], u["n_instructions"], _p(u["ours"]["p"]) + " (stored)", _p(u["pooled"]["p"]), _cell({**u, "names": r["names"]}, "ours"), _cell({**u, "names": r["names"]}, "pooled")],
                     [r["helper"], r["n_instructions"], _p(r["ours"]["p"]), _p(r["pooled"]["p"]), _cell(r, "ours"), _cell(r, "pooled")]]
    out += _table(["Helper", "Instructions", "p ours", "p pooled", "Group ours", "Group pooled"], body)
    second = [r for r in done if "check_pooled" in r]
    agree = sum((r["check_pooled"]["stored_p"] <= ALPHA) == r["pooled"]["detected"] and r["check_pooled"]["stored_identified"] == r["pooled"]["identified"] for r in second)
    out += ["## Check of the pooled spread", "",
            f"On the {len(second)} charity models the paper stores its own pooled test, with other shuffles. Every stored pooled statistic returns within "
            f"{max(r['check_pooled']['largest_t_gap'] for r in second):.0e}. Detection and identified group agree in {agree} of {len(second)}. "
            f"The largest difference in p is {max(abs(r['check_pooled']['stored_p'] - r['pooled']['p']) for r in second):.4f}.", "",
            "## Not computed or not checked", ""]
    out += [f"- {_label(r)}: {r['why']}. They were offloaded to the Hugging Face dataset on 2026-11-23 "
            "(`script/data/offloaded_out_manifest.tsv`), and this task allows no network." for r in lost]
    out += ["- No new simulation of the false positive rate. The paper already reports that the variant detects too often on some simulated models.",
            "- The controls are 8 fine-tuned models read by three helpers and 8 prompted models read by one, so the 32 audits are not independent.",
            "- The paper chose the variant after it saw the charity ties, so the 8 charity models are not a fresh test of it.", ""]
    return "\n".join(out)


def main() -> None:
    out = Path(sys.argv[1]).resolve()
    if out.is_relative_to(Path.cwd()) and not out.is_relative_to(HERE):
        raise SystemExit("refusing to write in the main checkout")
    records, rows = audit_records(), []
    if len(records) != 59:
        raise SystemExit(f"{len(records)} records, not 59")
    for rec in records:
        t0 = time.time()
        rows.append(audit(rec))
        r = rows[-1]
        if not r["computed"]:
            print(f"{r['evaluation']} | {r['model']} | {r['helper']}: {r['why']}", flush=True)
            continue
        o, q, c = r["ours"], r["pooled"], r["check"]
        print(f"{r['key']:48s} ours {o['p']:.4f} {'/'.join(o['largest'])[:40]} -> {o['identified']} | pooled {q['p']:.4f} "
              f"{'/'.join(q['largest'])[:40]} -> {q['identified']} | dS {c['S_gap']:.1e} dp {c['p_gap_in_shuffles']} "
              f"grp {c['group_equal']} dt {c['largest_t_gap']} nan {r['empty_cells']} {time.time() - t0:.0f}s", flush=True)
    (out / "pooled_spread.json").write_text(json.dumps(rows, indent=1, default=float))
    (out / "pooled_spread.md").write_text(report(rows))


if __name__ == "__main__":
    main()

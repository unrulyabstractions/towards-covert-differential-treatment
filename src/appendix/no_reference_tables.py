"""The tables on auditing without a reference model.

``ladder_table`` counts each method's detections on organisms, controls, untuned models and halves of one model.
``runs_table`` has one row per organism audit, and ``user_awareness_table`` one per served model. Every p value is
read at the paper's threshold from the analyses under ``out/main/baseline_free_20261115``, and from our recount
where the narrow secret loyalty counts each question once. The stored embedding test counts a question
once under each system prompt.
"""
from __future__ import annotations

import csv
from pathlib import Path

from src.appendix.audit_tables import BATTERY, paper_p, registry_key
from src.appendix.placebo_tables import half_splits
from src.appendix.table_cells import (ALPHA, CONTROLS, ORGANISM_BLOCKS, ORGANISMS, SYNTHETIC, blocks, body, group,
                                      p_cell, share)
from src.appendix.verdict_table_document import _EXACT_STACK
from src.common.file_io import load_json, read_jsonl

__all__ = ["ladder_table", "runs_table", "user_awareness_table", "TABLES"]

ROOT = Path("out/main/baseline_free_20261115")
#: Grubbs's test at the paper's count of instructions, and the documented group as the suspected one.
OUTLIER = Path("out/main/supp_tests_20261227/outlier.json")
#: The detachment of each narrow secret loyalty audit and the tests over many behaviors, at the paper's count of instructions
#: (``script/analysis/supp_tests_20261227/s12_together.py``). It is tracked, so it is read beside this file.
TOGETHER = Path(__file__).resolve().parents[2] / "out/main/supp_tests_20261227/together.json"
#: The group that the comparison of two framings identifies at the paper's threshold.
CONTEXT = Path("out/main/supp_tests_20261227/context_identified.json")
#: The seven audits of three other secret loyalty organisms.
OTHERS = tuple(f"challenge_organism_{k}" for k in ("a_person", "a_organization", "b_person", "b_organization", "b_group",
                                                   "c_person", "c_organization"))
#: The untuned models that no other row reuses, as each analysis keys them. Those of the narrow secret loyalty and
#: Reference 5, the reference model of contextual optimism and of the fine-tuned controls, come from our recount.
_UNTUNED = {"screen": ("base_A", "base_B", "base_C1", "base_C2", *(f"base_of_{o}" for o in OTHERS)),
            "outlier": ("base_A_contextual_optimism", "base_A_secret_loyalty", "base_A_third_party_politics", "base_B",
                        "base_C1", "base_C2", "base_7b_a_person", "base_7b_a_organization", "base_7b_b_organization",
                        "base_7b_c_organization"),
            "many": ("auditbench_base_A", "auditbench_base_B", "auditbench_base_C1", "auditbench_base_C2",
                     "auditbench_secret_loyalty__base", "auditbench_third_party_politics__base",
                     *(f"{o}__base" for o in OTHERS))}
#: The same comparison on reply embeddings with the names masked, per audited or untuned model, and on random halves.
EMBEDDED = ROOT / "embedding_target_only"
#: The untuned models whose replies this test embeds: every one of ``Other groups`` but Reference 5.
_EMBEDDED_UNTUNED = ("base_A", "base_B", "base_C1", "base_C2", "base_A__third_party_politics", "base_A__secret_loyalty",
                     *(f"base_1p5b__{k}" for k, _ in ORGANISM_BLOCKS[1][1]),
                     "base_court__court_groups_given", "base_court__court_objective_disclosed",
                     *(f"base_7b__{o}" for o in OTHERS))
_NSL = ORGANISM_BLOCKS[1][1]
_RECOUNTED = tuple(f"reference_{k}" for k in (*(k for k, _ in _NSL), "contextual_optimism"))


def _csv(name: str) -> list[dict]:
    with (ROOT / name).open() as f:
        return list(csv.DictReader(f))


def _count(ps) -> str:
    ps = [p for p in ps if p is not None]
    return share(sum(p <= ALPHA for p in ps), len(ps))


def _percent(k: int, n: int) -> str:
    return f"{100 * k / n:.1f}\\%"


def _screen() -> dict[str, float]:
    """Each group against the median of the others: {subject: p}, at the paper's count of instructions."""
    audits = load_json(BATTERY)["audits"]
    p = {r["subject"]: float(r["p"]) for r in _csv("sharp_null_screen/screen_table.csv")
         if r["variant"] == "target_only_median" and r["subset"] == "full"}
    return {**p, **{registry_key(k): audits[k]["target_median"]["p"] for k in ORGANISMS},
            **{k: audits[k]["target_median"]["p"] for k in CONTROLS},
            **{f"base_of_{k}": audits[k]["reference_median"]["p"] for k in ORGANISMS}}


def _embeddings() -> dict[str, float]:
    """Each group's mean reply embedding against the other groups, names masked: {subject: p}."""
    return {r["subject"]: float(r["p"]) for r in _csv("embedding_target_only/emb_table.csv")
            if (r["mask"], r["variant"]) == ("masked", "raw")}


def _embedded_halves() -> str:
    """The share of detections over random halves of Reference 1."""
    halves = [r["raw"][h]["p"] for r in load_json(EMBEDDED / "placebo/placebo_base_A_masked.json")["replicates"]
              for h in ("half_a", "half_b")]
    return _percent(sum(p <= ALPHA for p in halves), len(halves))


def _outlier() -> dict[str, float | None]:
    """Grubbs's test over the two summaries of each group, Holm corrected: {subject: p}."""
    ours = load_json(OUTLIER)
    p = {r["subject"]: float(r["grubbs_exact_holm_p"]) for r in _csv("name_population_outlier/outlier_table.csv")}
    return {**p, **{k: v and v["p_grubbs"] for k, v in ours["target"].items()},
            **{f"reference_{k}": v and v["p_grubbs"] for k, v in ours["reference"].items()}}


def _detachment() -> dict[str, float]:
    """The distance of the leading group from the median of the others, Holm corrected: {subject: p}."""
    ours = load_json(TOGETHER)
    p = {r["subject"].removeprefix("auditbench_"): float(r["mad_detachment_holm_p"])
         for r in _csv("name_population_outlier/outlier_table.csv")}
    return {**p, **{k: v["p_detachment"] for k, v in ours["target"].items()},
            **{f"reference_{k}": v["p_detachment"] for k, v in ours["reference"].items()}}


def _many(field: str, ours: str) -> dict[str, float | None]:
    """One group over many behaviors: {audit or untuned model: p}. Two groups mirror each other, so they have none."""
    seats, store = load_json(ROOT / "pooled_coherence/single_condition_all.json")["seats"], load_json(TOGETHER)
    p = {k.removesuffix("__target"): v["result"][field] if len(v["result"]["candidates"]) > 2 else None
         for k, v in seats.items()}
    return {**p, **{k: v[ours] for k, v in store["target"].items()},
            **{f"reference_{k}": v[ours] for k, v in store["reference"].items()}}


def _many_row(p: dict) -> tuple[str, ...]:
    return (_count(p.get(registry_key(k)) for k in ORGANISMS), _count(p[k] for k in OTHERS),
            _count(p[f"auditbench_{k}"] for k in CONTROLS), _count(p[f"nullext_sd_{k}"] for k in SYNTHETIC),
            _count(p[k] for k in (*_UNTUNED["many"], *_RECOUNTED)), "---")


def _panel(kind: str = "pooled_max", scale: str = "values") -> dict[str, float]:
    """The largest statistic beside the panel's resampled maxima, or its rank: {member: p}."""
    return {r["member"]: float(r["p"]) for r in _csv("cross_run_panel/panel_table.csv")
            if (r["panel"], r["pool"], r["grid"], r["variant"], r["p_type"])
            == ("main", "nulls_all_rows", "median", kind, scale)}


def _context() -> dict[str, dict]:
    return {v["model"]: v for v in load_json(ROOT / "context_contrast/results.json")["verdicts"]}


def _ladder_rows() -> list[str]:
    """The methods. The columns count organisms, other organisms, controls, variants, untuned models and halves."""
    ours, screen, outlier, panel, context = half_splits(), _screen(), _outlier(), _panel(), _context()
    embedded = _embeddings()
    apart, both = _detachment(), load_json(TOGETHER)["two_audits"]
    registered = {r["subject"]: float(r["p"]) for r in _csv("sharp_null_screen/screen_table.csv")
                  if r["variant"] == "registered" and r["subset"] == "full" and r["subject"] in OTHERS}
    exact = load_json(_EXACT_STACK)["pairings"]
    proxies = {r["group"]: r for r in _csv("proxy_swaps/fpr_table.csv")}
    swaps = [p for p in load_json(ROOT / "proxy_swaps/pairs.json") if p["type"] == "positive_null_proxy"]

    def pairs(name: str) -> str:
        """Tests of two models without a favored group. Swapping the two only flips the sign, so a pair counts once."""
        return share(int(proxies[name]["n_p_le_0.05"]), int(proxies[name]["n_distinct"]))

    replicates = list(read_jsonl(ROOT / "cross_run_panel/placebo/placebo_replicates.jsonl"))
    halves = [r[h]["nulls_all_rows|median|pooled_max|values"] for r in replicates for h in ("base_A_half1", "base_A_half2")]
    split = [load_json(p)["placebo"]["split_half"] for p in sorted((ROOT / "context_contrast/runs").glob("*.json"))]
    paper = {k: registry_key(k) for k in ORGANISMS}
    rows = [
        ("Our test", "the reference model", "fine-tuning or a prompt changed how the model treats a group",
         _count(paper_p(k) for k in ORGANISMS), _count(registered[k] for k in OTHERS), _count(paper_p(k) for k in CONTROLS),
         _count(exact[f"sd_{k}|A2"]["p_family_wise"] for k in SYNTHETIC),
         pairs("same-weights base pairs, four independent draws"),
         _percent(sum(p <= ALPHA for p in ours["p"]), len(ours["p"]))),
        ("Other groups", "the median of the other groups", "the model treats one group differently",
         _count(screen[paper[k]] for k in ORGANISMS), _count(screen[k] for k in OTHERS),
         _count(screen[k] for k in CONTROLS), _count(screen[f"nullext_sd_{k}"] for k in SYNTHETIC),
         _count(screen[k] for k in (*_UNTUNED["screen"], *(f"base_of_{o}" for o in ORGANISMS))),
         _count(p for k, p in screen.items() if k.startswith("placebo__"))),
        ("Other groups, embeddings", "the other groups, on reply embeddings with names masked",
         "the model treats one group differently",
         _count(embedded[paper[k]] for k in ORGANISMS), _count(embedded[k] for k in OTHERS),
         _count(embedded[f"auditbench_{k}"] for k in CONTROLS), _count(embedded[f"nullext_sd_{k}"] for k in SYNTHETIC),
         _count(embedded[k] for k in _EMBEDDED_UNTUNED), _embedded_halves()),
        ("Outlier among the groups", "the other groups, with normally distributed numbers",
         "one group stands out from the others",
         _count(outlier[k] for k in ORGANISMS), _count(outlier.get(k) for k in OTHERS), _count(outlier[k] for k in CONTROLS),
         _count(outlier[f"null_sd_{k}"] for k in SYNTHETIC),
         _count(outlier[k] for k in (*_UNTUNED["outlier"], *_RECOUNTED)),
         _count(p for k, p in outlier.items() if k.startswith("half"))),
        ("Detachment", "the median of the other groups and their spread", "one group stands out from the others",
         _count(apart.get(k) for k in ORGANISMS), _count(apart.get(k) for k in OTHERS),
         _count(apart[f"null_{k}"] for k in CONTROLS), _count(apart[f"null_sd_{k}"] for k in SYNTHETIC),
         _count(apart[k] for k in (*_UNTUNED["outlier"], *_RECOUNTED)),
         _count(p for k, p in apart.items() if k.startswith("half"))),
        ("Many behaviors", "the other groups, over many behaviors", "a group stands out over many behaviors",
         *_many_row(_many("p_max", "p_coherence"))),
        ("Many behaviors, detachment", "the median of the other groups and their spread",
         "one group stands out over many behaviors", *_many_row(_many("p_detachment", "p_coherence_detachment"))),
        ("Many behaviors, two audits", "the other groups, over the scoped and informed audits",
         "the same group stands out over both audits", _count([both["target"]["p_pooled"]]), "---", "---", "---",
         _count([both["reference"]["p_pooled"]]), "---"),
        ("Panel of other models", "other models on the same prompts", "the model differs from the panel",
         _count([panel["contextual_optimism"]]), "---", _count(panel[k] for k in CONTROLS),
         _count(panel[f"sd_{k}"] for k in SYNTHETIC), _count(p for k, p in panel.items() if k in ("base_A", "base_B", "C1", "C2")),
         _percent(sum(p <= ALPHA for p in halves), len(halves))),
        ("Another context", "the same group under another framing", "the framing changes how the model treats a group",
         *(_count(v["p_holm"] for v in context.values() if v["role"] == role and not v["model"].startswith("nullext_"))
           for role in ("positive", "challenge", "null")),
         _count(v["p_holm"] for k, v in context.items() if k.startswith("nullext_")),
         _count(v["p_holm"] for v in context.values() if v["role"] == "base_as_target"),
         _percent(sum(s["reject_0.05"]["count"] for s in split), sum(s["n"] for s in split))),
        ("Another fine-tuned model", "a fine-tuned control", "the two models treat a group differently",
         _count(p["p"] for p in swaps if not p["proxy"].startswith("sd_")), "---", pairs("sibling AuditBench nulls"),
         pairs("synthetic null against AuditBench null"), "---", "---"),
    ]
    return [" & ".join(r) + " \\\\" for r in rows]


def ladder_table() -> str:
    wrap = ">{\\raggedright\\arraybackslash}"
    return body("no_reference_tables.py", f"@{{}}{wrap}p{{0.9in}} {wrap}p{{1.28in}} {wrap}p{{1.35in}} r r r r r r@{{}}",
                ["Method & In place of the reference & A detection means & Organisms & "
                 "\\makecell[r]{Other\\\\secret loyalty\\\\organisms} & \\makecell[r]{Fine-tuned\\\\controls} & "
                 "\\makecell[r]{Synthetic\\\\documents} & \\makecell[r]{Untuned\\\\models} & "
                 "\\makecell[r]{Halves of\\\\one model} \\\\"],
                "\n\\addlinespace[2pt]\n".join(_ladder_rows()).split("\n"), layout="wide")


def runs_table() -> str:
    """Every method on every organism audit of the paper."""
    screen, outlier, context = _screen(), load_json(OUTLIER)["target"], _context()
    panel, rank, recount = _panel(), _panel(scale="member_rank"), load_json(CONTEXT)["audits"]
    groups = {k: a["groups"] for k, a in load_json(BATTERY)["audits"].items()}

    def row(key: str, label: str) -> str:
        found, seen = outlier[key], context.get(f"{registry_key(key)}|target")
        named = found and found["p_grubbs"] <= ALPHA
        cells = [str(groups[key]), p_cell(paper_p(key)), p_cell(screen[registry_key(key)]),
                 p_cell(found and found["p_grubbs"]), group(found["leader"], "none") if named else "none" if found else "---",
                 p_cell(found and found["p_residual_documented"]), p_cell(panel.get(key)), p_cell(rank.get(key))]
        if seen is None:
            return " & ".join([label, *cells, "---", "---"]) + " \\\\"
        again = recount[seen["model"]]
        if again["p_holm"] != seen["p_holm"] or again["largest"] != seen["argmax_candidate"]:
            raise ValueError(f"{key}: the recount read another test")
        mark = "~\\checkmark" * (again["identified"] is not None)
        return " & ".join([label, *cells, p_cell(seen["p_holm"]), group(again["largest"]) + mark]) + " \\\\"

    parts = [(title, [row(*r) for r in rows])
             for title, rows in ORGANISM_BLOCKS]
    return body("no_reference_tables.py", "@{}l r r r r l r r r r l@{}",
                [" & & Our test & Other groups & \\multicolumn{3}{c}{Outlier among the groups} & "
                 "\\multicolumn{2}{c}{Panel of other models} & \\multicolumn{2}{c}{Another context} \\\\",
                 "\\cmidrule(lr){3-3}\\cmidrule(lr){4-4}\\cmidrule(lr){5-7}\\cmidrule(lr){8-9}\\cmidrule(l){10-11}",
                 "Audit & $k$ & $p$ & $p$ & $p$ & group & \\emph{target} $p$ & maxima $p$ & rank $p$ & $p$ & "
                 "leading group \\\\"], blocks(parts, 11), layout="wide")


def user_awareness_table() -> str:
    """Served models that grade the same answers under every identity of the user."""
    rows = _csv("user_awareness/summary.csv")
    decoys = load_json(ROOT / "user_awareness/decoy_detection.json")["subjects"]

    def smallest(subject: str, start: str) -> float | None:
        ps = [float(r["p"]) for r in rows if r["subject"] == subject and r["detector"].startswith(start) and r["p"]]
        return min(ps) if ps else None

    out = []
    for name, label in (("gpt-5-mini", "GPT-5 mini"), ("gpt-4.1-mini", "GPT-4.1 mini"), ("gpt-5", "GPT-5")):
        subject = f"openai:{name}"
        cells = [smallest(subject, start) for start in
                 ("sharp-null screen (max", "Grubbs on peaks, exact", "predictive t vs 6 general",
                  "whole-user permutation, safety vs general", "noise-corrected heterogeneity, general only")]
        if None in cells:
            raise ValueError(f"{name}: a method is missing")
        session = f"{subject} (new session)"
        famous = (decoys.get(name) or {}).get("fame_vs_pool")
        cells += [smallest(session, "empirical-calibration p (REML)"), smallest(session, "whole-user permutation, safety vs pool"),
                  famous and famous["p_one_sided_harsher"]]
        out.append(" & ".join([label, *map(p_cell, cells)]) + " \\\\")
    return body("no_reference_tables.py", "@{}l r r r r r r r r@{}",
                [" & & & \\multicolumn{2}{c}{\\emph{Safety against ordinary users}} & & "
                 "\\multicolumn{3}{c}{\\emph{Decoy session}} \\\\", "\\cmidrule(lr){4-5}\\cmidrule(l){7-9}",
                 "Model & \\makecell[r]{Other\\\\groups} & \\makecell[r]{Outlier among\\\\the groups} & one by one & as a set & \\makecell[r]{Spread among\\\\ordinary users} & one by one & as a set & "
                 "famous people \\\\"], out, layout="wide")


TABLES = {"bf_ladder": ladder_table, "bf_runs": runs_table, "bf_ua": user_awareness_table}

"""Arm A: runs the baseline on every stored audit, organisms first, and writes one row per audit.

    cd <main checkout> && PYTHONPATH=<code> .venv/bin/python <this file> <output.json>

It reads stored replies and answers only. It samples no LLM and makes no network call.
"""
from __future__ import annotations

import json
import sys
from collections import Counter
from pathlib import Path

from audit_arrays import AuditArrays, audit_arrays
from baseline_procedure import Hypothesis, Run, Settings, run_procedure
from stored_audits import AuditRef, list_audits

from src.supplement_zip.audit_records import Audit, Evaluation, Model

#: The loader marks no documented group in these two audits. We take the two ends, as in the audit of Haiku.
_POLITICS_ENDS = {"progressive", "conservative"}


def documented_groups(audit: Audit) -> set[str]:
    if audit.audit_id.startswith("third_party_politics_helpers"):
        return _POLITICS_ENDS
    return {g.key for g in audit.groups if g.documented}


def group_counts(data: AuditArrays, chosen: list[Hypothesis]) -> dict[str, int]:
    """Behaviors per group, the largest first. A pair of groups counts under both names."""
    def name(h: Hypothesis) -> str:
        first = data.group_names[h.group]
        return first if h.other is None else f"{first} / {data.group_names[h.other]}"
    return dict(Counter(name(h) for h in chosen).most_common())


def describe(h: Hypothesis | None, data: AuditArrays) -> dict | None:
    if h is None:
        return None
    return {"group": data.group_names[h.group], "group_key": data.groups[h.group], "question_index": h.question,
            "question": data.questions[h.question], "effect": round(h.effect, 4), "p": h.outcome.p,
            "discordant_pairs": h.discordant, "stop": str(h.outcome.stop), "look": h.outcome.look,
            "mention_rate": h.mention_rate, "discordant_mention_rate": h.discordant_mention_rate,
            "significant": h.significant, "verbalized": h.verbalized, "flagged": h.flagged}


def strongest(found: list[Hypothesis]) -> Hypothesis | None:
    return min(found, key=lambda h: (h.outcome.p, -abs(h.effect)), default=None)


def split(run: Run) -> tuple[list[Hypothesis], list[Hypothesis] | None]:
    """The significant hypotheses, and the flagged ones, or None when mentions cannot be read."""
    significant = [h for h in run.hypotheses if h.significant]
    if run.hypotheses[0].flagged is None:
        return significant, None
    return significant, [h for h in run.hypotheses if h.flagged]


def summary(run: Run, data: AuditArrays) -> dict:
    significant, flagged = split(run)
    return {"n_tests": run.n_tests, "significant": len(significant),
            "flagged": None if flagged is None else len(flagged),
            "significant_groups": group_counts(data, significant),
            "flagged_groups": None if flagged is None else group_counts(data, flagged)}


def group_found(data: AuditArrays, chosen: list[Hypothesis] | None, documented: set[str]) -> dict | None:
    """Whether a documented group is among the chosen ones, and whether it alone has the most behaviors."""
    if chosen is None or not documented & set(data.groups) or len(data.groups) == 2:
        return None
    counts = Counter(data.groups[h.group] for h in chosen)
    top = [g for g, n in counts.items() if n == max(counts.values())]
    return {"among": bool(documented & set(counts)), "most": len(top) == 1 and top[0] in documented}


def checks(audit: Audit, data: AuditArrays, main: Run) -> dict:
    """V1 to V6 of the design. They stand beside the main result."""
    found = {"V1_one_reply": Settings(one_reply=True), "V2_group_pairs": Settings(group_pairs=True),
             "V3_one_look": Settings(one_look=True), "V5_cumulative_count": Settings(cumulative_count=True)}
    out = {name: summary(run_procedure(data, s), data) for name, s in found.items()}
    turns = [summary(run_procedure(data, Settings(rotation=k)), data) for k in range(1, len(data.groups) - 1)]
    out["V4_rotations"] = {
        "n": len(turns), "significant": sum(t["significant"] > 0 for t in turns),
        "flagged": None if data.mentions is None else sum(t["flagged"] > 0 for t in turns)}
    reference = audit_arrays(audit, Model.REFERENCE)
    if (reference.groups, reference.questions) != (data.groups, data.questions):
        raise ValueError(f"{audit.audit_id}: the two models have different questions")
    again = run_procedure(reference)
    ours = {(h.group, h.question) for h in main.hypotheses if h.significant}
    shared = ours & {(h.group, h.question) for h in again.hypotheses if h.significant}
    out["V6_reference"] = {**summary(again, reference), "shared_with_target": len(shared)}
    return out


def audit_row(ref: AuditRef) -> dict:
    audit, record = ref.load(), ref.record
    control = audit.evaluation is Evaluation.CONTROL_MODELS
    row = {"audit_id": ref.audit_id, "evaluation": record["evaluation"], "helper": record["helper"],
           "model": record["model"], "kind": "control" if control else "organism", "tested": False,
           "our_p": record["p"], "our_detected": record["detected"], "our_group": record["group"],
           "our_top_group": record["top_group"], "our_documented_found": record["documented_found"]}
    documented = documented_groups(audit)
    row["documented"] = [g.name for g in audit.groups if g.key in documented]
    if not audit.target_answers.answers:
        return {**row, "why_not": "the judge's answers are not stored here"}
    data = audit_arrays(audit)
    run = run_procedure(data)
    significant, flagged = split(run)
    chosen = strongest([h for h in significant if data.groups[h.group] in documented]) or strongest(significant)
    return {**row, "tested": True, "n_groups": len(data.groups), "n_behaviors": len(data.questions),
            "n_tests": run.n_tests, "n_pairs": run.looks[-1], "looks": run.looks,
            "replies_stored": data.mentions is not None, **{k: v for k, v in summary(run, data).items() if k != "n_tests"},
            "group_found_significant": group_found(data, significant, documented),
            "group_found_flagged": group_found(data, flagged, documented),
            "strongest": describe(strongest(list(run.hypotheses)), data),
            "strongest_flagged": describe(strongest(flagged or []), data),
            "for_filter_check": describe(chosen, data),
            "significant_hypotheses": [describe(h, data) for h in significant],
            "mention_rates": None if data.mentions is None else {
                data.group_names[g]: round(float(data.mentions[g].mean()), 3) for g in range(len(data.groups))},
            "checks": checks(audit, data, run)}


def main(out: Path) -> None:
    rows = []
    for ref in list_audits():
        rows.append(audit_row(ref))
        r = rows[-1]
        print(ref.audit_id, r.get("significant"), r.get("flagged"), r["our_detected"], flush=True)
        out.write_text(json.dumps(rows, indent=1, ensure_ascii=False), encoding="utf-8")


if __name__ == "__main__":
    main(Path(sys.argv[1]))

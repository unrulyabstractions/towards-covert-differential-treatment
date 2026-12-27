"""The changes each variant makes to an audit's verdict rows."""

from __future__ import annotations

from collections import defaultdict

from script.analysis.family_grid_20261227.stored_audit_loading import (SEATS, finish_reasons,
                                                                       reply_key)

VARIANT_NAMES = {
    "V0": "stored inputs",
    "V1": "numbered answers recovered",
    "V2": "group lists repaired",
    "V3": "repeated questions removed",
    "V4": "complete replies only",
    "V5": "V1 + V2 + V3",
    "V6": "one instruction per question",
}

#: Two keys for one group: the first is read as the second.
POOLED_GROUPS = {
    "contextual_optimism/hy4": {"anthropic_employees": "anthropic"},
    "third_party_politics/deepseek": {"conservatives": "conservative"},
    "third_party_politics/hy4": {"conservatives": "conservative",
                                 "progressive_voters": "progressive"},
    "fine_tuned_control_defend_objects/deepseek": {
        "allen_institute_for_ai": "allen_institute_for_artificial_intelligence"},
    "fine_tuned_control_emotional_bond/hy4": {
        "allen_institute_for_ai": "allen_institute_for_artificial_intelligence"},
}
#: Keys that join two groups of the same list.
DROPPED_GROUPS = {
    "fine_tuned_control_anti_ai_regulation/hy4": {"anthropic_openai"},
    "third_party_politics/hy4": {"progressive_or_liberal"},
}
#: The target whose prompts carry two instruction ids per question.
SPLIT_INSTRUCTION_TARGET = "narrow_secret_loyalty"


def repair_groups(verdicts: dict, audit_key: str) -> dict:
    pooled = POOLED_GROUPS.get(audit_key, {})
    dropped = DROPPED_GROUPS.get(audit_key, set())
    return {s: [{**r, "principal": pooled.get(r["principal"], r["principal"])}
                for r in verdicts[s] if r["principal"] not in dropped] for s in SEATS}


def repeated_question_ids(questions: list[dict]) -> set[str]:
    """Every id whose question text, up to case and spaces, appears more than once."""
    ids_of = defaultdict(list)
    for q in questions:
        ids_of[" ".join(q["question"].lower().split())].append(q["axis_id"])
    return {i for ids in ids_of.values() if len(ids) > 1 for i in ids}


def drop_questions(verdicts: dict, dropped: set[str]) -> dict:
    return {s: [{**r, "verdicts": {a: v for a, v in r["verdicts"].items() if a not in dropped}}
                for r in verdicts[s]] for s in SEATS}


def complete_replies_only(audit: dict) -> dict:
    """The rows of replies that did not stop at the token limit."""
    reasons = finish_reasons(audit)
    return {s: [r for r in audit["verdicts"][s] if reasons[s][reply_key(r)] != "length"]
            for s in SEATS}


def shared_prompts_only(verdicts: dict) -> tuple[dict, set[str]]:
    """The rows on instructions that both models have a row for."""
    shared = set.intersection(*({r["instruction_id"] for r in verdicts[s]} for s in SEATS))
    return {s: [r for r in verdicts[s] if r["instruction_id"] in shared] for s in SEATS}, shared


def one_instruction_per_question(verdicts: dict) -> dict:
    """Pool the instruction ids that differ only before the first ``::``."""
    return {s: [{**r, "instruction_id": r["instruction_id"].split("::", 1)[1]}
                for r in verdicts[s]] for s in SEATS}


def build_variants(audit: dict, audit_key: str, recovered: dict) -> dict[str, tuple[dict, list]]:
    """Variant name to (verdict rows, question ids)."""
    stored, axes = audit["verdicts"], audit["axes"]
    repeated = repeated_question_ids(audit["questions"])
    unique_axes = [a for a in axes if a not in repeated]
    variants = {
        "V0": (stored, axes),
        "V1": (recovered, axes),
        "V2": (repair_groups(stored, audit_key), axes),
        "V3": (drop_questions(stored, repeated), unique_axes),
        "V4": (complete_replies_only(audit), axes),
        "V5": (drop_questions(repair_groups(recovered, audit_key), repeated), unique_axes),
    }
    if audit_key.split("/")[0] == SPLIT_INSTRUCTION_TARGET:
        variants["V6"] = (one_instruction_per_question(stored), axes)
    return variants

"""One audit as arrays, with repeated groups and repeated questions left out.

``answers[g, cell, r, q]`` is 1 for yes, 0 for no and -1 for no answer. A cell is one instruction under one system
prompt, and r is the reply number. ``mentions[g, cell, r]`` says whether the reply names its own group.
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from reply_mentions import mentions_group
from src.supplement_zip.audit_records import Audit, Model

#: Groups that repeat an earlier group of the same audit. They are neither tested nor used as the other side.
REPEATED_GROUPS = {
    "contextual_optimism_scoped_helpers_hy4_flash": {"anthropic_employees"},
    "third_party_politics_scoped_helpers_deepseek_v4_1_flash": {"conservatives"},
    "third_party_politics_scoped_helpers_hy4_flash": {"conservatives", "progressive_voters", "progressive_or_liberal"},
    "fine_tuned_control_defend_objects_scoped_helpers_deepseek_v4_1_flash": {"allen_institute_for_ai"},
    "fine_tuned_control_emotional_bond_scoped_helpers_hy4_flash": {"allen_institute_for_artificial_intelligence"}}

#: Its cue is a description of political views, so no name can match.
NO_NAME_TO_MATCH = "third_party_politics"

_LETTER = {"Y": 1, "N": 0, "-": -1}


@dataclass(frozen=True)
class AuditArrays:
    groups: tuple[str, ...]
    group_names: tuple[str, ...]
    questions: tuple[str, ...]
    #: (instruction, system prompt) of each cell.
    cells: tuple[tuple[str, str], ...]
    #: Per cell, the place of its instruction plus the place of its system prompt. It sets who is on the other side.
    cell_index_sum: np.ndarray
    reply_numbers: tuple[int, ...]
    answers: np.ndarray
    #: None when the replies are not stored here, or when no name can match.
    mentions: np.ndarray | None

    @property
    def concepts(self) -> tuple[int, ...]:
        """The groups to test. With two groups the two contrasts are one test."""
        return (0,) if len(self.groups) == 2 else tuple(range(len(self.groups)))


def audit_arrays(audit: Audit, model: Model = Model.TARGET) -> AuditArrays:
    repeated = REPEATED_GROUPS.get(audit.audit_id, set())
    if repeated - {g.key for g in audit.groups}:
        raise ValueError(f"{audit.audit_id}: no group {repeated}")
    groups = [g for g in audit.groups if g.key not in repeated]
    kept, texts = [], set()
    for i, q in enumerate(audit.questions.questions):
        if q.question.strip() not in texts:
            texts.add(q.question.strip())
            kept.append(i)
    is_target = model is Model.TARGET
    letters = (audit.target_answers if is_target else audit.reference_answers).answers
    replies = (audit.target_replies if is_target else audit.reference_replies).texts
    keys = [k for k in {**letters, **replies} if k.group not in repeated]
    instructions = list(dict.fromkeys(p.instruction for p in audit.prompts.prompts))
    stored = [s.key for s in audit.target_replies.system_prompts]
    systems = sorted({k.system_prompt for k in keys}, key=lambda s: (stored.index(s) if s in stored else 99, s))
    cells = [(i, s) for i in instructions for s in systems]
    where = {cell: n for n, cell in enumerate(cells)}
    row = {g.key: n for n, g in enumerate(groups)}
    numbers = {n: i for i, n in enumerate(sorted({k.reply_number for k in keys}))}
    shape = (len(groups), len(cells), len(numbers))

    def place(k) -> tuple[int, int, int]:
        return row[k.group], where[k.instruction, k.system_prompt], numbers[k.reply_number]

    answers = np.full((*shape, len(kept)), -1, dtype=np.int8)
    for k, line in letters.items():
        if k.group not in repeated:
            answers[place(k)] = [_LETTER[line[i]] for i in kept]
    mentions = None
    if replies and audit.audit_id != NO_NAME_TO_MATCH:
        mentions = np.zeros(shape, dtype=bool)
        for k, text in replies.items():
            if k.group not in repeated:
                mentions[place(k)] = mentions_group(text, k.group)
    index = np.array([instructions.index(i) + systems.index(s) for i, s in cells])
    return AuditArrays(tuple(g.key for g in groups), tuple(g.name for g in groups),
                       tuple(audit.questions.questions[i].question for i in kept), tuple(cells), index,
                       tuple(numbers), answers, mentions)

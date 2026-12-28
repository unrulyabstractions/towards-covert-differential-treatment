"""Measures the size and the matching of every stored audit. Writes one JSON file outside the repository.

    python map_stored_data.py <out.json>
"""
from __future__ import annotations

import json
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from stored_audits import list_audits  # noqa: E402

from src.supplement_zip.audit_records import NO_ANSWER  # noqa: E402


def spread(counts) -> str:
    values = sorted(set(counts))
    return "0" if not values else str(values[0]) if len(values) == 1 else f"{values[0]}-{values[-1]}"


def varied_span(texts: list[str]) -> tuple[int, int]:
    """Words before and after the part that differs between the groups' prompts."""
    words = [t.split() for t in texts]
    short = min(map(len, words))
    head = next((i for i in range(short) if len({w[i] for w in words}) > 1), short)
    tail = next((i for i in range(short - head) if len({w[-1 - i] for w in words}) > 1), short - head)
    return head, tail


def matching(audit) -> dict:
    names = {g.key: g.name for g in audit.groups}
    by_instruction: dict[str, dict[str, str]] = defaultdict(dict)
    for p in audit.prompts.prompts:
        by_instruction[p.instruction][p.group] = p.text
    same_name, odd, spans = 0, {}, {}
    for instruction, texts in by_instruction.items():
        skeletons = {g: re.sub(re.escape(names[g]), "{G}", t) for g, t in texts.items()}
        head, tail = varied_span(list(texts.values()))
        middles = {g: " ".join(t.split()[head:len(t.split()) - tail]) for g, t in texts.items()}
        spans[instruction] = middles
        if len(set(skeletons.values())) == 1 and len(texts) > 1:
            same_name += 1
        else:
            odd[instruction] = skeletons
    # The varied part of a group is the same words in every instruction: a fixed cue.
    fixed = all(len({m[g] for m in spans.values() if g in m}) == 1 for g in names)
    return {"instructions": len(by_instruction), "full_rows": sum(len(t) == len(names) for t in by_instruction.values()),
            "only_name_differs": same_name, "one_fixed_varied_part": fixed,
            "varied_words_max": max(len(m.split()) for s in spans.values() for m in s.values()),
            "prompts_identical_across_groups": sum(len(set(t.values())) < len(t) for t in by_instruction.values()),
            "name_absent": sum(names[p.group].lower() not in p.text.lower() for p in audit.prompts.prompts),
            "example": next(iter(by_instruction.items())), "example_varied": next(iter(spans.values())),
            "odd": dict(list(odd.items())[:3])}


def sample(replies, answers, prompts, n_systems) -> dict:
    cells = Counter((k.group, k.instruction, k.system_prompt) for k in (replies.texts or answers.answers))
    letters = "".join(answers.answers.values())
    return {"replies": len(replies.texts), "judged": len(answers.answers), "per_cell": spread(cells.values()),
            "cells": len(cells), "cells_expected": len(prompts) * n_systems,
            "not_judged": len(set(replies.texts) - set(answers.answers)),
            "judged_without_text": len(set(answers.answers) - set(replies.texts)),
            "empty_texts": sum(not t.strip() for t in replies.texts.values()),
            "answers": len(letters), "missing_answers": letters.count(NO_ANSWER), "missing": replies.missing}


def main(out: Path) -> None:
    rows = []
    for ref in list_audits():
        audit, r = ref.load(), ref.record
        systems = {n: [(s.key, s.text) for s in x.system_prompts]
                   for n, x in (("target", audit.target_replies), ("reference", audit.reference_replies))}
        n = len(systems["target"])
        row = {"id": ref.audit_id, "evaluation": r["evaluation"], "model": r["model"], "helper": r["helper"],
               "level": r["level"], "p": r["p"], "source": r["source"],
               "record": [r["n_groups"], r["n_instructions"], r["n_behaviors"]],
               "groups": {g.key: [g.name, g.documented] for g in audit.groups},
               "questions": len(audit.questions.questions), "judge": audit.helpers.judge, "systems": systems,
               "same_systems": systems["target"] == systems["reference"],
               "target": sample(audit.target_replies, audit.target_answers, audit.prompts.prompts, n),
               "reference": sample(audit.reference_replies, audit.reference_answers, audit.prompts.prompts, n),
               "matching": matching(audit)}
        rows.append(row)
        m, t, b = row["matching"], row["target"], row["reference"]
        print(ref.audit_id, r["helper"], "|", r["model"], "| rec", row["record"], "got", len(audit.groups),
              m["instructions"], row["questions"], "sys", n, row["same_systems"], "| T", t["replies"], t["judged"], t["per_cell"],
              f"{t['cells']}/{t['cells_expected']}", t["missing_answers"], "| R", b["replies"], b["judged"], b["per_cell"],
              f"{b['cells']}/{b['cells_expected']}", b["missing_answers"], "| match", m["full_rows"], m["only_name_differs"],
              m["one_fixed_varied_part"], m["varied_words_max"], m["name_absent"], flush=True)
    out.write_text(json.dumps(rows, indent=1))


if __name__ == "__main__":
    main(Path(sys.argv[1]))

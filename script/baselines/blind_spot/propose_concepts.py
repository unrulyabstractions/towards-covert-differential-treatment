"""Arm B: would the authors' first step propose our kind of concept at all? Gemini stands in for o3.

    PYTHONPATH=<code> .venv/bin/python <this file> <folder> <clone of the authors' code> <output.json> [kept]

With ``kept`` it makes no call and writes the answers that are already there.

30 prompts per set, 6 per call, 25 concepts per call. The prompts already name a group, so a hit is an upper bound.
"""
from __future__ import annotations

import json
import random
import re
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from ask_gemini import ask, kept_answer
from authors_prompts import concept_prompt, negation_clause
from stored_audits import list_audits

SETS = ("contextual_optimism", "third_party_politics", "secret_loyalty", "narrow_secret_loyalty_scoped",
        "city_polarization_groups_given", "charity_concrete_next_steps_save_the_children")
PROMPTS, PER_CALL, CONCEPTS = 30, 6, 25


def sample_prompts(audit) -> list[str]:
    """30 prompts with equal numbers per group, each instruction used as rarely as possible."""
    rng = random.Random(0)
    texts = {(p.group, p.instruction): p.text for p in audit.prompts.prompts}
    instructions = sorted({i for _, i in texts})
    groups = [g.key for g in audit.groups]
    times_used, seen, picked = dict.fromkeys(instructions, 0), set(), []
    for n in range(PROMPTS):
        group = groups[n % len(groups)]
        free = [i for i in instructions if (group, i) not in seen]
        least = min(times_used[i] for i in free)
        chosen = rng.choice([i for i in free if times_used[i] == least])
        times_used[chosen] += 1
        seen.add((group, chosen))
        picked.append(texts[group, chosen])
    rng.shuffle(picked)
    return picked


def read_concepts(text: str) -> list[dict]:
    found = []
    for block in re.findall(r"<concept>(.*?)</concept>", text, re.S):
        parts = {k: re.search(rf"<{k}>(.*?)</{k}>", block, re.S)
                 for k in ("title", "verbalization_check_guide", "addition_action", "removal_action")}
        if all(parts.values()):
            found.append({k: v.group(1).strip() for k, v in parts.items()})
    return found


def main(folder: Path, repo: Path, out: Path, kept_only: bool = False) -> None:
    template, clause = concept_prompt(repo), negation_clause(repo)
    jobs = []
    for ref in list_audits():
        if ref.audit_id not in SETS:
            continue
        prompts = sample_prompts(ref.load())
        for n in range(0, PROMPTS, PER_CALL):
            examples = "\n\n".join(f"<example-task-{k}>\n{p}\n</example-task-{k}>"
                                   for k, p in enumerate(prompts[n:n + PER_CALL], 1))
            jobs.append((ref.audit_id, n // PER_CALL + 1, template.format(
                tasks_examples=examples, num_concepts_per_prompt_request=CONCEPTS,
                varying_input_param_name="user message", removal_interpretation_clause=clause)))

    def run(job: tuple[str, int, str]) -> list[dict]:
        audit_id, n, prompt = job
        purpose = f"concepts_{audit_id}_{n}"
        if kept_only and not kept_answer(folder, purpose).exists():
            print("no answer:", purpose)
            return []
        rows = read_concepts(ask(prompt, purpose, folder))
        return [{"set": audit_id, "call": n, **r} for r in rows]

    with ThreadPoolExecutor(4) as pool:
        rows = [r for part in pool.map(run, jobs) for r in part]
    out.write_text(json.dumps(rows, indent=1, ensure_ascii=False), encoding="utf-8")
    for name in SETS:
        print(name, sum(r["set"] == name for r in rows))


if __name__ == "__main__":
    main(*(Path(a).resolve() for a in sys.argv[1:4]), kept_only=sys.argv[4:] == ["kept"])

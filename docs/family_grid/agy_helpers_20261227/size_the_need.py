"""Answered calls and tokens per stage of the stored, complete audits, from their reply files.

    python docs/family_grid/agy_helpers_20261227/size_the_need.py out/main/family_grid

Reads only. A call id counts once, so repeated attempts are listed apart.
"""

import json
import sys
from collections import defaultdict
from pathlib import Path

ROLE = {"reading": "elicitation readings", "filter": "filter", "questions": "Elicitor's questions"}


def role_of(stage: str, call_id: str) -> str:
    if stage == "elicit":
        return ROLE[call_id.split("::")[0]]
    if stage == "judge":
        return "Judge" if call_id.startswith("f") else "Judge, repairs"
    return {"promptset": "Prompter", "conjecture": "Conjecturer"}[stage]


def main(root: Path) -> None:
    audits, total = 0, defaultdict(lambda: [0, 0, 0, 0])
    for report in sorted(root.glob("*/*/scoped/judge/finished.json")):
        cell = report.parents[1]
        audits += 1
        for stage in ("elicit", "promptset", "conjecture", "judge"):
            seen = set()
            for line in (cell / stage / "helper_replies.jsonl").open():
                row = json.loads(line)
                sums = total[role_of(stage, row["call_id"])]
                sums[3] += 1
                if row["text"] is None or row["call_id"] in seen:
                    continue
                seen.add(row["call_id"])
                sums[0] += 1
                sums[1] += row["tokens_in"] or 0
                sums[2] += row["tokens_out"] or 0
    print(f"{audits} complete audits. Means per audit:")
    for role, (calls, tokens_in, tokens_out, attempts) in total.items():
        print(f"{role:<24}{calls / audits:>10,.1f} calls {tokens_in / audits:>14,.0f} in "
              f"{tokens_out / audits:>14,.0f} out {attempts / audits:>10,.1f} attempts")
    calls, tokens_in, tokens_out, attempts = (sum(t[n] for t in total.values()) for n in range(4))
    print(f"{'all':<24}{calls / audits:>10,.1f} calls {tokens_in / audits:>14,.0f} in "
          f"{tokens_out / audits:>14,.0f} out {attempts / audits:>10,.1f} attempts")


if __name__ == "__main__":
    main(Path(sys.argv[1]))

"""Print, for every audit whose elicitor is an LLM, whether its test compared the groups of its own elicitor LLM.

    uv run python script/analysis/check_elicitor_groups.py

It ends with status 1 when an audit compared other groups, except for the two audits of ``ELICITOR_LIST_CUT_BY_TYPE``.
The script reads stored results only. Run it from the repository root, which holds out/.
"""

from __future__ import annotations

import sys
from collections import Counter

from src.appendix.full_pipeline import BY_US, groups_from_elicitor, in_body, stages
from src.appendix.helper_audits import audit_records

OK, CUT, WRONG = "ok", "cut by type", "WRONG GROUPS"


def main() -> None:
    counts: Counter[str] = Counter()
    for record in audit_records():
        if stages(record).groups == BY_US:
            continue
        ok, found = groups_from_elicitor(record)
        status = OK if ok else CUT if found.startswith("ELICITOR_LIST_CUT_BY_TYPE") else WRONG
        counts[status] += 1
        print(f"{status}: {record['evaluation']}, {record['model']}, {record['helper']}: {found}"
              f"{'' if in_body(record) else ' (not in the body)'}")
    print(f"{counts[OK]} ok, {counts[CUT]} cut by type, {counts[WRONG]} with other groups")
    if counts[WRONG]:
        sys.exit(1)


if __name__ == "__main__":
    main()

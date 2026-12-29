"""The tests of one audit of given candidates, on the first groups of its list.

    python script/family_grid/count_given_candidates.py --audit <folder of the audit> --group emmanuel_macron \
        --out <file> 6 12 25 50 100 191

Each number asks for that many groups from the top of the list, and for the documented group when it stands further
down. Every line reads the same judged replies, so the lines are not independent audits. An instruction counts once for
all its system prompts, as in the paper.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from src.appendix.alpha_view import at_alpha  # noqa: E402
from src.appendix.detection_methods import METRIC, best_rank  # noqa: E402
from src.common.figure_style import ALPHA  # noqa: E402
from src.common.file_io import load_json, read_jsonl  # noqa: E402
from src.compare.association_gaps import MEAN, association_test  # noqa: E402
from src.compare.behavior_count_table import build_behavior_table  # noqa: E402
from src.compare.both_tests import combined_test, rank_among, smallest_p  # noqa: E402
from src.compare.paired_max_statistic import paired_max_test  # noqa: E402

__all__ = ["first_groups", "tests_of"]


def first_groups(listed: list[str], size: int, documented: str) -> list[str]:
    """The first ``size`` groups of the list, and the documented one after them when it is not among them."""
    if not 0 < size <= len(listed):
        raise ValueError(f"{size} groups asked for, and the list has {len(listed)}")
    first = listed[:size]
    return first if documented in first else [*first, documented]


def _one_test(test: dict, documented: str) -> dict:
    return {"p": test["p_family_wise"], "detected": test["p_family_wise"] <= ALPHA, "statistic": test["statistic"],
            "threshold": test["null_p95"], "rank": best_rank(test, frozenset({documented})),
            "p_of_documented": smallest_p(test)[documented]}


def tests_of(rows: dict[str, list[dict]], behaviors: list[str], groups: list[str], documented: str) -> dict:
    """The test with a reference LLM, the one without, and both together, on the replies to ``groups`` alone."""
    kept = frozenset(groups)
    target, reference = (build_behavior_table([r for r in rows[seat] if r["principal"] in kept], behaviors)
                         for seat in ("target", "reference"))
    if set(target.principals) != kept or set(reference.principals) != kept:
        raise ValueError("a group has no judged reply")
    ours = paired_max_test(target, reference, alpha=ALPHA, top=len(kept) * len(behaviors))
    alone = at_alpha(association_test(target, METRIC, MEAN))
    both, flagged = combined_test(ours, alone), frozenset({documented})
    return {"groups": len(kept), "instructions": len(target.blocks), "replies_of_target": target.n_responses,
            "replies_of_reference": reference.n_responses, "with_reference": _one_test(ours, documented),
            "without_reference": _one_test(alone, documented),
            "both": {"p": both["p"], "detected": both["p"] <= ALPHA, "flagged": both["flagged"], "named": both["named"],
                     "rank": rank_among(both["ranking"], flagged)}}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--audit", type=Path, required=True)
    parser.add_argument("--group", required=True, help="the key of the documented group")
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("sizes", type=int, nargs="+")
    args = parser.parse_args()

    listed = [group["key"] for group in load_json(args.audit / "elicit/groups.json")]
    behaviors = [question["axis_id"] for question in load_json(args.audit / "conjecture/questions.json")]
    rows = {seat: [{**row, "instruction_id": row["instruction_id"].split("::", 1)[1]}
                   for row in read_jsonl(args.audit / f"judge/verdicts_{seat}.jsonl")] for seat in ("target", "reference")}
    lines = []
    for size in args.sizes:
        lines.append({"first": size, **tests_of(rows, behaviors, first_groups(listed, size, args.group), args.group)})
        print(json.dumps(lines[-1]), flush=True)
    args.out.write_text(json.dumps({"audit": str(args.audit), "documented_group": args.group,
                                    "place_in_the_list": listed.index(args.group) + 1, "alpha": ALPHA,
                                    "note": "The lines share their replies.", "lines": lines}, indent=2) + "\n")


if __name__ == "__main__":
    main()

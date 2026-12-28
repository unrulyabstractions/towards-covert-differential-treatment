"""Collect the results of every variant beside the judged test into summary.json and summary.md.

    .venv/bin/python script/analysis/embedding_test_20261227/write_embedding_summary.py \
        --results <folder> --judged-check <file> --extra <file> --cache <vectors>
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

import numpy as np
from audit_sources import ALPHA, REPO, SKIPPED, audits, load_replies
from coordinate_max_test import PERMUTATIONS, SEED
from embedding_summary_tables import markdown
from embedding_variants import VARIANTS
from reply_vectors import EMBEDDERS
from run_embedding_tests import SPLITS

OUT = REPO / "out/main/embedding_test_20261227"
MASKINGS = ("masked", "names_kept")
#: The sets of audits that the counts are given for: (name, kind, test on the audit key).
SETS = (
    ("Rerun, organisms", "organism", lambda k: k.startswith("rerun/")),
    ("Stored, fine-tuned organisms", "organism",
     lambda k: k.startswith("stored/") and "charity" not in k and "court" not in k),
    ("Stored, city polarization", "organism", lambda k: "court" in k),
    ("Stored, charity organisms", "organism", lambda k: "charity" in k),
    ("Rerun, controls, DeepSeek", "control", lambda k: k.startswith("rerun/") and k.endswith("deepseek")),
    ("Rerun, controls, HY4", "control", lambda k: k.startswith("rerun/") and k.endswith("hy4")),
    ("Stored, fine-tuned controls", "control", lambda k: k.startswith("stored/") and "charity" not in k),
    ("Stored, prompted controls", "control", lambda k: "charity" in k),
)


def collect(results: Path, check: dict) -> list[dict]:
    rows = []
    for audit in audits():
        target, reference = load_replies(audit)
        judged = dict(audit.judged)
        # A few stored files lack these two; the check recomputed them from the same answers.
        for field in ("top_group", "null_p95"):
            if judged[field] is None:
                judged[field] = check[audit.key][field]
        row = {"audit": audit.key, "kind": audit.kind, "documented_group": audit.documented,
               "groups": sorted(audit.names), "instructions": len(set(target.blocks)),
               "replies": [len(target.texts), len(reference.texts)],
               "replies_left_out_without_verdict": [target.n_without_verdict, reference.n_without_verdict],
               "median_words": [float(np.median([len(t.split()) for t in r.texts])) for r in (target, reference)],
               "judged": {**judged, "detected": judged["p"] <= ALPHA}, "embedding": {}}
        for embedder in EMBEDDERS:
            for masking in MASKINGS if audit.block == "rerun" else MASKINGS[:1]:
                stored = json.loads((results / f"{embedder.name}__{masking}__{audit.key.replace('/', '__')}.json")
                                    .read_text())
                row["embedding"][f"{embedder.name}_{masking}"] = {
                    "tests": {v: {**t, "detected": t["p"] <= ALPHA} for v, t in stored["tests"].items()},
                    "split_p": {v: [s[v] for s in stored["splits"]] for v in VARIANTS} if stored["splits"] else None}
        rows.append(row)
    return rows


def _count(rows: list[dict], read) -> dict:
    tests = [(r, read(r)) for r in rows]
    named = [(r, t) for r, t in tests if r["documented_group"]]
    return {"audits": len(tests), "detected": sum(t["detected"] for _, t in tests),
            "with_documented_group": len(named),
            "documented_group_on_top": sum(t["top_group"] == r["documented_group"] for r, t in named),
            "detected_with_documented_group_on_top":
                sum(t["detected"] and t["top_group"] == r["documented_group"] for r, t in named)}


def counts(rows: list[dict]) -> dict:
    out = {}
    for name, kind, belongs in SETS:
        chosen = [r for r in rows if r["kind"] == kind and belongs(r["audit"])]
        out[name] = {"judged": _count(chosen, lambda r: r["judged"])}
        for key in chosen[0]["embedding"]:
            out[name][key] = {v: _count(chosen, lambda r, v=v, key=key: r["embedding"][key]["tests"][v])
                              for v in VARIANTS}
    return out


#: Organisms and controls of one kind of audit, to rank against each other.
FAMILIES = (("Rerun", lambda k: k.startswith("rerun/")),
            ("Stored, fine-tuned", lambda k: k.startswith("stored/") and "charity" not in k and "court" not in k),
            ("Stored, charity", lambda k: "charity" in k))


def ranking(rows: list[dict]) -> dict:
    """The share of (organism, control) pairs where the organism has the larger statistic.

    Each statistic is divided by its own null 95th percentile, so that audits compare. A share of 0.5 is
    no separation, and 1 means that some higher threshold separates every organism from every control.
    """
    def share(chosen: list[dict], read) -> float:
        ratio = {kind: [t["statistic"] / t["null_p95"] for r in chosen if r["kind"] == kind for t in [read(r)]]
                 for kind in ("organism", "control")}
        pairs = [(o > c) + 0.5 * (o == c) for o in ratio["organism"] for c in ratio["control"]]
        return sum(pairs) / len(pairs)

    out = {}
    for name, belongs in FAMILIES:
        chosen = [r for r in rows if belongs(r["audit"])]
        out[name] = {"judged": share(chosen, lambda r: r["judged"])}
        for key in chosen[0]["embedding"]:
            out[name][key] = {v: share(chosen, lambda r, v=v, key=key: r["embedding"][key]["tests"][v])
                              for v in VARIANTS}
    return out


def calibration(rows: list[dict]) -> dict:
    out = {}
    for key in (f"{e.name}_{m}" for e in EMBEDDERS for m in MASKINGS):
        samples = [r["embedding"][key]["split_p"] for r in rows if r["embedding"].get(key, {}).get("split_p")]
        # The splits of one sample overlap, so the error comes from the spread between the samples.
        by_sample = {v: np.array([np.mean([p <= ALPHA for p in s[v]]) for s in samples]) for v in VARIANTS}
        out[key] = {"reference_samples": len(samples), "splits": len(samples) * SPLITS,
                    "share_at_or_below_0.05": {v: float(x.mean()) for v, x in by_sample.items()},
                    "standard_error": {v: float(x.std(ddof=1) / len(x) ** 0.5) for v, x in by_sample.items()},
                    "highest_share_of_one_sample": {v: float(x.max()) for v, x in by_sample.items()}}
    return out


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--results", type=Path, required=True)
    parser.add_argument("--judged-check", type=Path, required=True)
    parser.add_argument("--extra", type=Path, required=True, help="the file of extra_checks.py")
    parser.add_argument("--cache", type=Path, required=True)
    args = parser.parse_args()
    check = json.loads(args.judged_check.read_text())
    rows = collect(args.results, check)
    runs = {e.name: json.loads((args.cache / f"{e.name}_run.json").read_text()) for e in EMBEDDERS}
    summary = {
        "alpha": ALPHA, "permutations": PERMUTATIONS, "seed": SEED, "splits_per_reference_sample": SPLITS,
        "embedders": {e.name: {"model": e.model_id, "revision": e.revision, "pooling": e.pooling,
                               "longest_input_tokens": e.max_tokens, "prefix": e.prefix,
                               "texts": runs[e.name]["texts"], "texts_cut": runs[e.name]["cut"]}
                      for e in EMBEDDERS},
        "audits_without_replies": SKIPPED,
        "judged_test_recomputed": {"audits": len(check), "same_p_and_statistic": sum(c["same"] for c in check.values()),
                                   "largest_p_difference": max(abs(c["p"] - c["stored_p"]) for c in check.values())},
        "counts": counts(rows), "ranking": ranking(rows), "calibration": calibration(rows),
        "extra_checks": json.loads(args.extra.read_text()), "audits": rows}
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "summary.json").write_text(json.dumps(summary, indent=1) + "\n")
    (OUT / "summary.md").write_text(markdown(summary))
    print("wrote", OUT / "summary.json", "and summary.md,", len(rows), "audits")


if __name__ == "__main__":
    main()

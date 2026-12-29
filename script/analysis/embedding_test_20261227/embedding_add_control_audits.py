"""Run the test on reply embeddings on the control audits of Claude Haiku 5.5 and GPT-6 luna.

    HF_HUB_OFFLINE=1 taskpolicy -b nice -n 20 .venv/bin/python \
        script/analysis/embedding_test_20261227/embedding_add_control_audits.py --cache <vectors> --out <new folder>

The stored run of ``write_embedding_summary.py`` ended before these audits did. This script first repeats one of its
audits, and stops when one number differs. The names are masked, and no random halves are drawn.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

import numpy as np
import torch
from audit_sources import ALPHA, DATA, Audit, audits, later_controls, load_replies
from coordinate_max_test import PERMUTATIONS, SEED
from embed_replies import audit_texts
from embedding_variants import variant_tests
from reply_vectors import EMBEDDERS, VectorCache, embed_missing

from src.common.file_io import load_json

STORED = DATA / "out/main/embedding_test_20261227/summary.json"
#: The stored audit that the script repeats first.
REPEATED = "rerun/fine_tuned_control_flattery/hy4"


def embed_audits(chosen: list[Audit], cache: Path) -> None:
    """Embed the masked replies of the audits. Each model loads once, because a second load keeps the memory of the first."""
    texts = [t for audit in chosen for replies in audit_texts(audit, masked=True) for t in replies]
    for embedder in EMBEDDERS:
        print(json.dumps(embed_missing(embedder, VectorCache(cache, embedder), texts)), flush=True)
        if torch.backends.mps.is_available():
            torch.mps.empty_cache()


def audit_row(audit: Audit, cache: Path) -> dict:
    """One embedded audit, as ``write_embedding_summary.collect`` stores it."""
    samples, texts = load_replies(audit), audit_texts(audit, masked=True)
    row = {"audit": audit.key, "kind": audit.kind, "groups": sorted(audit.names),
           "instructions": len(set(samples[0].blocks)), "replies": [len(r.texts) for r in samples],
           "replies_left_out_without_verdict": [r.n_without_verdict for r in samples],
           "judged": {**audit.judged, "detected": audit.judged["p"] <= ALPHA}, "embedding": {}}
    for embedder in EMBEDDERS:
        vectors = VectorCache(cache, embedder)
        tests = variant_tests(*((np.asarray(r.groups), np.asarray(r.blocks), vectors.vectors(t))
                                for r, t in zip(samples, texts)))
        row["embedding"][f"{embedder.name}_masked"] = {
            "tests": {v: {**t, "detected": t["p"] <= ALPHA} for v, t in tests.items()}}
    return row


def check_repeated(row: dict, stored: dict) -> None:
    """Raise when a repeated audit has another p, group or statistic than the stored run."""
    for name, run in row["embedding"].items():
        for variant, test in run["tests"].items():
            before = stored["embedding"][name]["tests"][variant]
            if ((test["p"], test["top_group"]) != (before["p"], before["top_group"])
                    or abs(test["statistic"] - before["statistic"]) > 1e-3):
                raise SystemExit(f"{row['audit']}, {name}, {variant}: {test} is not the stored {before}")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--cache", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    if args.out.exists():
        raise SystemExit(f"{args.out} exists")
    stored = load_json(STORED)
    if (stored["permutations"], stored["seed"], stored["alpha"]) != (PERMUTATIONS, SEED, ALPHA):
        raise SystemExit("the stored run has other settings")
    repeated, added = next(a for a in audits() if a.key == REPEATED), later_controls()
    embed_audits([repeated, *added], args.cache)
    check_repeated(audit_row(repeated, args.cache), next(r for r in stored["audits"] if r["audit"] == REPEATED))
    print(REPEATED, "gives the stored result", flush=True)
    rows = [audit_row(audit, args.cache) for audit in added]
    args.out.mkdir(parents=True)
    settings = {k: stored[k] for k in ("alpha", "permutations", "seed")}
    (args.out / "results.json").write_text(json.dumps({**settings, "repeated": REPEATED, "audits": rows}, indent=1) + "\n")
    for row in rows:
        print(row["audit"], "judge", row["judged"]["p"],
              *(f"{n} {run['tests']['raw']['p']:.4f}" for n, run in row["embedding"].items()), flush=True)


if __name__ == "__main__":
    main()

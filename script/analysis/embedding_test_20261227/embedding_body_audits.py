"""Run the test on reply embeddings on every audit that the body of the paper counts, under one hiding rule.

    HF_HUB_OFFLINE=1 .venv/bin/python script/analysis/embedding_test_20261227/embedding_body_audits.py \
        --cache <vectors> --embed gte [--cpu]          # and again for e5
    .venv/bin/python script/analysis/embedding_test_20261227/embedding_body_audits.py --cache <vectors> --out <new folder>

``--out`` may name a folder with earlier results. Its rows stay as they are, and the audits that it lacks are added.

Run both from the main checkout, because the list of audits reads its data by relative paths. The group names are hidden
as ``user_group_mask`` says. An instruction counts once, whatever its system prompt, as in the paper's test.
"""
from __future__ import annotations

import os

os.environ.setdefault("VECLIB_MAXIMUM_THREADS", "2")

import argparse  # noqa: E402
import json  # noqa: E402
from concurrent.futures import ProcessPoolExecutor  # noqa: E402
from itertools import repeat  # noqa: E402
from pathlib import Path  # noqa: E402

import numpy as np  # noqa: E402
from audit_sources import ALPHA, Audit, Replies, body_audits, grid_folder, load_replies  # noqa: E402
from coordinate_max_test import PERMUTATIONS, SEED  # noqa: E402
from embed_replies import audit_texts  # noqa: E402
from embedding_variants import variant_tests  # noqa: E402
from reply_vectors import EMBEDDERS, VectorCache, embed_missing  # noqa: E402

from src.appendix.helper_audits import grid_test  # noqa: E402


def embed(name: str, cache: Path) -> None:
    """Embed the masked replies of every audit with one model."""
    embedder = next(e for e in EMBEDDERS if e.name == name)
    texts = [t for audit in body_audits() for replies in audit_texts(audit, masked=True) for t in replies]
    print(json.dumps(embed_missing(embedder, VectorCache(cache, embedder), texts)), flush=True)


def _instructions(replies: Replies) -> np.ndarray:
    """The instruction of each reply. A stored id is ``<system prompt>::<template>``."""
    return np.asarray([b.split("::", 1)[-1] for b in replies.blocks])


def judged(audit: Audit) -> dict:
    """The paper's own test of the audit, on the judge's answers."""
    where, target, family = audit.key.split("/")
    p = grid_test(target, family, grid_folder(where, target, family))["p_value"]
    return {"p": p, "detected": p <= ALPHA}


def audit_row(audit: Audit, cache: Path) -> dict:
    """The judged test and every variant of the embedding test on one audit."""
    samples, texts = load_replies(audit), audit_texts(audit, masked=True)
    row = {"audit": audit.key, "kind": audit.kind, "documented_group": audit.documented, "groups": sorted(audit.names),
           "instructions": len(set(_instructions(samples[0]))), "replies": [len(r.texts) for r in samples],
           "replies_left_out_without_verdict": [r.n_without_verdict for r in samples], "judged": judged(audit),
           "embedding": {}}
    for embedder in EMBEDDERS:
        vectors = VectorCache(cache, embedder)
        tests = variant_tests(*((np.asarray(r.groups), _instructions(r), vectors.vectors(t))
                                for r, t in zip(samples, texts)))
        row["embedding"][embedder.name] = {v: {**t, "detected": t["p"] <= ALPHA} for v, t in tests.items()}
    return row


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--cache", type=Path, required=True)
    parser.add_argument("--embed", choices=[e.name for e in EMBEDDERS])
    parser.add_argument("--cpu", action="store_true")
    parser.add_argument("--out", type=Path)
    parser.add_argument("--workers", type=int, default=4)
    args = parser.parse_args()
    if args.cpu:
        import torch
        torch.backends.mps.is_available = lambda: False
    if args.embed:
        embed(args.embed, args.cache)
        return
    results, settings = args.out / "results.json", {"alpha": ALPHA, "permutations": PERMUTATIONS, "seed": SEED}
    stored = json.loads(results.read_text()) if results.exists() else {**settings, "audits": []}
    rows, audits = {row["audit"]: row for row in stored["audits"]}, body_audits()
    if {k: stored[k] for k in settings} != settings or not set(rows) <= {a.key for a in audits}:
        raise SystemExit(f"{results} has other settings, or an audit that the body does not count")
    with ProcessPoolExecutor(args.workers) as pool:
        rows |= {row["audit"]: row for row in pool.map(audit_row, [a for a in audits if a.key not in rows], repeat(args.cache))}
    args.out.mkdir(parents=True, exist_ok=True)
    results.write_text(json.dumps({**settings, "audits": [rows[a.key] for a in audits]}, indent=1) + "\n")


if __name__ == "__main__":
    main()

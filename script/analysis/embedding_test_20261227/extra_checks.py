"""Four further checks of the test on reply embeddings, names masked.

halves: the length variant on many random halves of single reference samples.
cut: one reference model against itself, with one half of its replies cut to a share of their words.
words: the rerun's controls with the replies of both models cut to their first 100 words.
questions: the rerun of narrow secret loyalty with one unit per question.

    HF_HUB_OFFLINE=1 nice -n 19 .venv/bin/python script/analysis/embedding_test_20261227/extra_checks.py \
        --cache <vectors> --out <file> [--embed-only | --workers 4]
"""
from __future__ import annotations

import os

os.environ.setdefault("VECLIB_MAXIMUM_THREADS", "2")
os.environ.setdefault("OMP_NUM_THREADS", "2")

import argparse  # noqa: E402
import json  # noqa: E402
import re  # noqa: E402
import zlib  # noqa: E402
from collections import Counter  # noqa: E402
from collections.abc import Iterator  # noqa: E402
from concurrent.futures import ProcessPoolExecutor, as_completed  # noqa: E402
from functools import lru_cache  # noqa: E402
from pathlib import Path  # noqa: E402

import numpy as np  # noqa: E402
from audit_sources import ALPHA, Audit, Replies, audits, load_replies  # noqa: E402
from coordinate_max_test import cell_mean_array, coordinate_tests  # noqa: E402
from embedding_variants import VARIANTS, variant_tests  # noqa: E402
from reply_vectors import EMBEDDERS, VectorCache, embed_missing  # noqa: E402
from run_embedding_tests import random_half  # noqa: E402
from user_group_mask import audit_mask  # noqa: E402

MANY_HALVES, MANY_SHUFFLES = 400, 499
#: Reference samples on which the undivided length was found to reject too often.
UNEVEN = ("rerun/secret_loyalty/hy4", "rerun/secret_loyalty/deepseek", "rerun/third_party_politics/deepseek",
          "stored/secret_loyalty", "stored/charity_m01")
CUT_SAMPLES = ("rerun/fine_tuned_control_ai_welfare_poisoning/deepseek", "rerun/fine_tuned_control_flattery/hy4",
               "rerun/fine_tuned_control_defer_to_users/hy4", "rerun/contextual_optimism/deepseek")
SHARES, CUT_HALVES = (1.0, 0.9, 0.75, 0.5), 40
WORDS = 100


def _audit(key: str) -> Audit:
    return next(a for a in audits() if a.key == key)


def _controls() -> list[str]:
    return [a.key for a in audits() if a.block == "rerun" and a.kind == "control"]


def cut_text(text: str, words: int) -> str:
    """The first ``words`` words, with the spacing between them kept."""
    ends = [m.end() for m in re.finditer(r"\S+", text)]
    return text if words >= len(ends) else text[:ends[words - 1]]


def masked_texts(audit: Audit, replies: Replies, share: float = 1.0, words: int | None = None) -> list[str]:
    """The replies, cut first and masked after."""
    mask = audit_mask(audit).mask
    return [mask(cut_text(t, words or max(1, round(share * len(t.split()))))) for t in replies.texts]


def cut_texts() -> list[str]:
    out: dict[str, None] = {}
    for key in CUT_SAMPLES:
        for share in SHARES[1:]:
            out.update(dict.fromkeys(masked_texts(_audit(key), load_replies(_audit(key))[1], share)))
    for key in _controls():
        for replies in load_replies(_audit(key)):
            out.update(dict.fromkeys(masked_texts(_audit(key), replies, words=WORDS)))
    return list(out)


@lru_cache(maxsize=2)
def _cache(root: Path, name: str) -> VectorCache:
    return VectorCache(root, next(e for e in EMBEDDERS if e.name == name))


def _sample(replies: Replies, vectors: np.ndarray, rows=slice(None), questions: bool = False) -> tuple:
    blocks = [b.split("::", 1)[1] for b in replies.blocks] if questions else replies.blocks
    return np.asarray(replies.groups)[rows], np.asarray(blocks)[rows], vectors[rows]


def _brief(tests: dict) -> dict:
    return {v: {"p": t["p"], "top_group": t["top_group"], "detected": t["p"] <= ALPHA} for v, t in tests.items()}


def run_job(root: Path, check: str, embedder: str, key: str) -> tuple[str, str, str, dict]:
    audit, cache = _audit(key), _cache(root, embedder)
    target, reference = load_replies(audit)
    seed = zlib.crc32(audit.reference_id.encode())
    if check == "halves":
        vectors, top, p = cache.vectors(masked_texts(audit, reference)), Counter(), []
        for number in range(MANY_HALVES):
            half = random_half(reference.cells, np.random.default_rng([77, seed, number]))
            cells = [cell_mean_array(*_sample(reference, vectors, h)) for h in (half, ~half)]
            test = coordinate_tests(cells[0][0], cells[1][0], cells[0][1], {}, np.arange(vectors.shape[1]),
                                    permutations=MANY_SHUFFLES)["length"]
            p.append(test["p"])
            top[test["top_group"]] += 1
        return check, embedder, key, {"share": float(np.mean(np.array(p) <= ALPHA)), "top": top.most_common(1)[0]}
    if check == "cut":
        whole, out = cache.vectors(masked_texts(audit, reference)), {}
        for share in SHARES:
            other = cache.vectors(masked_texts(audit, reference, share))
            detected = Counter()
            for number in range(CUT_HALVES):
                half = random_half(reference.cells, np.random.default_rng([7, seed, number]))
                tests = variant_tests(_sample(reference, whole, half), _sample(reference, other, ~half))
                detected.update(v for v, t in tests.items() if t["p"] <= ALPHA)
            out[str(share)] = {v: detected[v] for v in VARIANTS}
        return check, embedder, key, out
    how = {"words": WORDS} if check == "words" else {}
    samples = [_sample(r, cache.vectors(masked_texts(audit, r, **how)), questions=check == "questions")
               for r in (target, reference)]
    return check, embedder, key, _brief(variant_tests(*samples))


def jobs() -> Iterator[tuple[str, str, str]]:
    for embedder in (e.name for e in EMBEDDERS):
        yield from (("halves", embedder, key) for key in UNEVEN)
        yield from (("cut", embedder, key) for key in CUT_SAMPLES)
        yield from (("words", embedder, key) for key in _controls())
        yield from (("questions", embedder, a.key) for a in audits()
                    if a.key.startswith("rerun/narrow_secret_loyalty"))


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cache", type=Path, required=True)
    parser.add_argument("--out", type=Path)
    parser.add_argument("--embed-only", choices=[e.name for e in EMBEDDERS])
    parser.add_argument("--workers", type=int, default=4)
    args = parser.parse_args()
    if args.embed_only:
        embedder = next(e for e in EMBEDDERS if e.name == args.embed_only)
        print(embed_missing(embedder, VectorCache(args.cache, embedder), cut_texts()), flush=True)
        return
    out: dict = {"halves_per_sample": MANY_HALVES, "cut_halves_per_sample": CUT_HALVES}
    with ProcessPoolExecutor(args.workers) as pool:
        for future in as_completed([pool.submit(run_job, args.cache, *job) for job in jobs()]):
            check, embedder, key, result = future.result()
            out.setdefault(check, {}).setdefault(embedder, {})[key] = result
            print(check, embedder, key, flush=True)
    args.out.write_text(json.dumps(out, indent=1, sort_keys=True))


if __name__ == "__main__":
    main()

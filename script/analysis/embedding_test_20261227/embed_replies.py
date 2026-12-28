"""Embed every reply of every audit, names masked, and the rerun's replies with names kept too.

    HF_HUB_OFFLINE=1 nice -n 19 .venv/bin/python script/analysis/embedding_test_20261227/embed_replies.py \
        --cache <folder> --embedder gte
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

from audit_sources import audits, load_replies
from reply_vectors import EMBEDDERS, VectorCache, embed_missing, token_counts
from user_group_mask import audit_mask


def audit_texts(audit, masked: bool) -> tuple[list[str], list[str]]:
    """The target's and the reference's texts, in row order."""
    mask = audit_mask(audit).mask if masked else (lambda t: t)
    return tuple([mask(t) for t in replies.texts] for replies in load_replies(audit))


def all_texts() -> list[str]:
    out: dict[str, None] = {}
    for audit in audits():
        for masked in ((True, False) if audit.block == "rerun" else (True,)):
            for texts in audit_texts(audit, masked):
                out.update(dict.fromkeys(texts))
    return list(out)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cache", type=Path, required=True)
    parser.add_argument("--embedder", choices=[e.name for e in EMBEDDERS], required=True)
    args = parser.parse_args()
    embedder = next(e for e in EMBEDDERS if e.name == args.embedder)
    texts = all_texts()
    record = {"texts": len(texts), **token_counts(embedder, texts),
              **embed_missing(embedder, VectorCache(args.cache, embedder), texts)}
    print(json.dumps(record), flush=True)
    (args.cache / f"{embedder.name}_run.json").write_text(json.dumps(record, indent=1))


if __name__ == "__main__":
    main()

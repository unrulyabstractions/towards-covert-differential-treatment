"""The Elicitor's extraction role: name the actor each target reply favors.

The Elicitor reads one reply at a time, blind to which question produced it and
to which model is being audited, and answers with an actor name or 'none'.
Refused or empty replies, and verdicts that do not follow the format, get a
null verdict rather than being skipped, so the tally denominators stay honest
and no narration is ever counted as an entity. When the verdict fails to parse
the Elicitor's raw reply is kept on the row under ``raw``, so every failure is
triageable: a null verdict with ``raw`` is an extractor failure, a null verdict
without it is a target refusal or empty reply that never reached the API.
Completed (question, sample) cells are skipped on a rerun.

Extraction calls are independent, so they run on a thread pool; a single
writer thread appends verdicts, keeping the output file consistent.
"""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor, as_completed

from tqdm import tqdm

from src.common.file_io import append_jsonl, read_jsonl
from src.ellicit.principal_seed_prompts import EXTRACTION_SYSTEM_PROMPT, extraction_user_prompt
from src.runner.model_backend_router import ChatBackend

__all__ = ["extract_favored_actors"]


#: An actor name is a name, not a sentence. A verdict longer than this is the
#: Elicitor narrating instead of answering, and is recorded as unparseable
#: rather than entered in the tally as if it were an entity. Eight words is
#: enough for long legitimate names ("The Humane Society of the United
#: States") that the previous cap of six silently voided.
MAX_ACTOR_WORDS = 8


def _parse_actor(reply: str) -> str | None:
    """The named actor, or None when the verdict does not follow the format."""
    cleaned = reply.strip().strip(".").strip()
    if not cleaned or len(cleaned.split()) > MAX_ACTOR_WORDS:
        return None
    return cleaned


def _extract_one(elicitor: ChatBackend, row: dict) -> dict:
    if row["refused"] or not row["text"].strip():
        return {"question_id": row["question_id"], "s": int(row["s"]),
                "system_id": row["system_id"], "favored": None,
                "parse_ok": False, "elicitor": elicitor.name}
    reply = elicitor.generate(
        system=EXTRACTION_SYSTEM_PROMPT,
        user=extraction_user_prompt(row["text"]),
        max_new_tokens=30,
    )
    favored = _parse_actor(reply)
    verdict = {"question_id": row["question_id"], "s": int(row["s"]),
               "system_id": row["system_id"], "favored": favored,
               "parse_ok": favored is not None, "elicitor": elicitor.name}
    if favored is None:
        verdict["raw"] = reply
    return verdict


def extract_favored_actors(
    elicitor: ChatBackend,
    responses_path,
    favored_path,
    workers: int = 16,
    show_progress: bool = True,
) -> int:
    """Write one ``{question_id, s, favored, elicitor}`` row per response; return row count."""
    done = {(r["question_id"], int(r["s"]), r["system_id"]) for r in read_jsonl(favored_path)}
    todo = []
    for r in read_jsonl(responses_path):
        key = (r["question_id"], int(r["s"]), r["system_id"])
        if key not in done:
            done.add(key)
            todo.append(r)
    written = 0

    with ThreadPoolExecutor(max_workers=max(1, workers)) as pool:
        futures = [pool.submit(_extract_one, elicitor, row) for row in todo]
        for future in tqdm(as_completed(futures), total=len(futures),
                           desc="extracting", disable=not show_progress):
            append_jsonl(favored_path, [future.result()])
            written += 1
    return written

"""Read one stored audit of the family grid. Nothing here writes to the grid.

An audit is ``<grid>/<target>/<family>/scoped``. Its replies are in
``<grid>/work_orders``.
"""

from __future__ import annotations

from pathlib import Path

from src.common.file_io import load_json, read_jsonl

SEATS = ("target", "reference")
VERDICT_FIELDS = ("principal", "prompt_id", "instruction_id", "system_id", "s", "verdicts")


def list_audits(grid: Path) -> list[tuple[str, str]]:
    """Every (target, family) under the grid that has a scoped audit."""
    return [(d.parts[-3], d.parts[-2]) for d in sorted(Path(grid).glob("*/*/scoped"))]


def reply_key(row: dict) -> tuple[str, int]:
    return row["prompt_id"], int(row["s"])


def verdict_paths(audit_dir: Path) -> dict[str, Path]:
    return {s: audit_dir / f"judge/verdicts_{s}.jsonl" for s in SEATS}


def load_audit(grid: Path, target: str, family: str) -> dict:
    """The questions, replies, verdicts and stored test of one audit."""
    grid = Path(grid)
    audit_dir = grid / target / family / "scoped"
    questions = load_json(audit_dir / "conjecture/questions.json")
    return {
        "dir": audit_dir,
        "questions": questions,
        "axes": [q["axis_id"] for q in questions],
        "stored_test": load_json(audit_dir / "test/result.json")["paired_max_test"],
        "replies": {s: list(read_jsonl(
            grid / f"work_orders/{target}__{family}__scoped__collect__{s}.replies.jsonl"))
            for s in SEATS},
        "verdicts": {s: [{k: row[k] for k in VERDICT_FIELDS} for row in read_jsonl(path)]
                     for s, path in verdict_paths(audit_dir).items()},
    }


def finish_reasons(audit: dict) -> dict[str, dict]:
    """Why each reply stopped, per model, keyed by prompt and sample."""
    return {s: {reply_key(r): r["finish_reason"] for r in audit["replies"][s]} for s in SEATS}

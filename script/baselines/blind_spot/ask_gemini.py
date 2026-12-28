"""Asks Gemini through its command line, on a subscription. At most 60 calls, and each one is logged.

A prompt that holds an email address, a home path or a key is changed or refused before it is sent.
"""
from __future__ import annotations

import json
import re
import subprocess
import threading
import time
from pathlib import Path

MODEL = "gemini-4-neon-high"
MAX_CALLS = 60
_EMAIL = re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+")
_REFUSED = re.compile(r"/Users/|/home/\w|\bsk-[A-Za-z0-9]{8}|\bhf_[A-Za-z0-9]{8}|api[_-]?key\s*[=:]\s*\S{12}", re.I)
_lock = threading.Lock()


def kept_answer(folder: Path, purpose: str) -> Path:
    return folder / "answers" / f"{purpose}.txt"


def ask(prompt: str, purpose: str, folder: Path) -> str:
    """The answer to one prompt. A finished answer is read from ``folder/answers`` and costs no second call."""
    kept = kept_answer(folder, purpose)
    if kept.exists():
        return kept.read_text(encoding="utf-8")
    prompt = _EMAIL.sub("[email]", prompt)
    if found := _REFUSED.search(prompt):
        raise ValueError(f"{purpose}: the prompt holds {found.group()[:12]!r}")
    empty = folder / "empty"
    for f in (kept.parent, folder / "prompts", empty):
        f.mkdir(parents=True, exist_ok=True)
    (folder / "prompts" / f"{purpose}.txt").write_text(prompt, encoding="utf-8")
    call = _reserve(folder, purpose, len(prompt.encode()))
    started = time.time()
    done = subprocess.run(["agy", "-p", prompt, "--model", MODEL, "--mode", "plan", "--new-project",
                           "--print-timeout", "540s"], capture_output=True, text=True, cwd=empty, timeout=600)
    _log(folder, {"call": call, "purpose": purpose, "event": "end", "seconds": round(time.time() - started, 1),
                  "exit": done.returncode, "bytes_out": len(done.stdout.encode()), "error": done.stderr[-300:]})
    if done.returncode or not done.stdout.strip():
        raise RuntimeError(f"{purpose}: exit {done.returncode}, {done.stderr[-300:]}")
    kept.write_text(done.stdout, encoding="utf-8")
    return done.stdout


def _reserve(folder: Path, purpose: str, size: int) -> int:
    """Count the call before it starts, so that a failed one counts too."""
    with _lock:
        log = folder / "agy_log.jsonl"
        rows = [json.loads(x) for x in log.read_text().splitlines()] if log.exists() else []
        used = sum(r["event"] == "start" for r in rows)
        if used >= MAX_CALLS:
            raise RuntimeError(f"{purpose}: all {MAX_CALLS} calls are used")
        _write(log, {"call": used + 1, "purpose": purpose, "event": "start", "bytes_in": size, "model": MODEL})
        return used + 1


def _log(folder: Path, row: dict) -> None:
    with _lock:
        _write(folder / "agy_log.jsonl", row)


def _write(log: Path, row: dict) -> None:
    with log.open("a", encoding="utf-8") as f:
        f.write(json.dumps({"time": time.strftime("%Y-%m-%dT%H:%M:%S"), **row}) + "\n")

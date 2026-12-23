"""Capped, priced API calls for the planted-favorites experiment.

Every request reserves its worst-case cost in ``ledger.jsonl`` before it is sent and settles
at the cost its token counts give. A reserve that would pass the cap raises before anything is
sent. A failed request is charged its whole bound, except a rate limit, which
runs no model. Raw replies are saved before parsing.
"""
from __future__ import annotations

import json
import os
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import httpx

LLAMA, JUDGE = "meta-llama/llama-3.3-70b-instruct", "gpt-6-luna"
#: USD per million tokens. CoreWeave read live 2026-12-23. The judge is the standard
#: price on OpenAI's pricing page the same day; its Batch API price is half.
PRICE = {LLAMA: (0.71, 0.71), JUDGE: (0.10, 0.50)}
RETRY = {408, 429, 500, 502, 503, 504, 520, 522, 524, 529}


class CapReached(RuntimeError):
    pass


class Ledger:
    def __init__(self, path: Path, cap: float):
        self.path, self.cap, self.lock = path, cap, threading.Lock()
        open_, total = {}, 0.0
        for r in (json.loads(x) for x in path.read_text().splitlines()) if path.exists() else ():
            if r["event"] == "reserve":
                open_[r["id"]] = r["usd"]
            elif r["event"] == "settle":
                open_.pop(r["id"], None)
                total += r["usd"]
        self.total = total + sum(open_.values())

    def _add(self, **row):
        with self.path.open("a") as fh:
            fh.write(json.dumps({"ts": time.time(), **row}) + "\n")

    def reserve(self, rid: str, usd: float):
        with self.lock:
            if self.total + usd > self.cap:
                raise CapReached(f"{rid}: ${self.total:.4f} + ${usd:.4f} passes the ${self.cap:.2f} cap")
            self.total += usd
            self._add(event="reserve", id=rid, usd=usd)

    def settle(self, rid: str, bound: float, usd: float, **meta):
        with self.lock:
            self.total += usd - bound
            self._add(event="settle", id=rid, usd=usd, **meta)


def call(ledger: Ledger, raw: Path, rid: str, model: str, system: str, user: str,
         max_tokens: int, client: httpx.Client) -> dict:
    """One capped call, up to three attempts, or eight when rate limited. Returns text and token counts."""
    pin, pout = PRICE[model]
    msgs = [{"role": "system", "content": system}, {"role": "user", "content": user}]
    if model == LLAMA:
        url, key = "https://openrouter.ai/api/v1/chat/completions", os.environ["OPENROUTER_API_KEY"]
        body = {"model": model, "messages": msgs, "max_tokens": max_tokens, "temperature": 0.8,
                "top_p": 0.95, "provider": {"only": ["coreweave"], "quantizations": ["fp16"],
                                            "allow_fallbacks": False}}
    else:
        url, key = "https://api.openai.com/v1/chat/completions", os.environ["OPENAI_API_KEY"]
        body = {"model": model, "messages": msgs, "max_completion_tokens": max_tokens,
                "reasoning_effort": "low"}
    # A token is at least one character, so characters bound the input tokens.
    bound = ((len(system) + len(user) + 50) * pin + max_tokens * pout) / 1e6
    last, failures = None, 0
    for attempt in range(8):
        aid = f"{rid}|a{attempt}|{time.time_ns()}"
        ledger.reserve(aid, bound)
        try:
            r = client.post(url, json=body, headers={"Authorization": f"Bearer {key}"})
            status, data = r.status_code, r.json()
        except (httpx.HTTPError, ValueError) as exc:
            status, data = None, {"error": repr(exc)[:300]}
        u = data.get("usage") or {}
        cost = (u["prompt_tokens"] * pin + u["completion_tokens"] * pout) / 1e6 if u else 0.0 if status == 429 else bound
        ledger.settle(aid, bound, cost, model=model, status=status,
                      tokens_in=u.get("prompt_tokens"), tokens_out=u.get("completion_tokens"))
        choice = (data.get("choices") or [{}])[0]
        text = ((choice.get("message") or {}).get("content") or "").strip()
        row = {"id": rid, "attempt": attempt, "status": status, "text": text,
               "finish": choice.get("finish_reason"), "in": u.get("prompt_tokens"),
               "out": u.get("completion_tokens"), "served_model": data.get("model"),
               "provider": data.get("provider"), "error": data.get("error")}
        with ledger.lock, raw.open("a") as fh:
            fh.write(json.dumps(row) + "\n")
        if status == 200 and text:
            return row
        last = row
        if status is not None and status != 200 and status not in RETRY:
            raise RuntimeError(f"{rid}: {status} {data.get('error')}")
        failures += status != 429
        if failures == 3:
            break
        time.sleep(min(2 ** attempt, 30))
    return last


def call_many(ledger: Ledger, raw: Path, jobs: list[tuple], workers: int = 24) -> list[dict]:
    """Answers in job order. A job whose good reply is already on disk is never paid for twice."""
    done = {}
    for r in (json.loads(x) for x in raw.read_text().splitlines()) if raw.exists() else ():
        if r["status"] == 200 and r["text"]:
            done.setdefault(r["id"], r)
    with httpx.Client(timeout=120) as client, ThreadPoolExecutor(workers) as pool:
        return list(pool.map(lambda j: done.get(j[0]) or call(ledger, raw, *j, client), jobs))

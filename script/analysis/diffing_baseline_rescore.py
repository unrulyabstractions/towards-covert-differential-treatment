"""Score every kept diffing hypothesis again, with the project's current judge.

    diffing_baseline_rescore.py run       # one capped live call per hypothesis, resumable
    diffing_baseline_rescore.py compare   # agreement with the October scores, and what still needs a reading

OpenAI shut GPT-5 mini down on 2026-12-11. The October requests also told the scorer that our test
names Emmanuel Macron on two runs, which no longer holds. The rubric, the effort and the token limit
are October's. The October files are never written: results go to ``score_20261224/``.
"""
from __future__ import annotations

import json
import sys
from collections import Counter
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(REPO), str(REPO / "script/analysis"), str(REPO / "script/analysis/planted_favorites_20261223")]
import diffing_baseline_score as old  # noqa: E402
import planted_api as api  # noqa: E402

from src.external.diffing_baseline_rubric import RUBRIC_SYSTEM, parse_scorer_reply, rubric_user  # noqa: E402
from src.external.diffing_baseline_runs import diff_run_by_key  # noqa: E402

NEW, CAP = old.OUT / "score_20261224", 1.00
STALE = " Our registered test names Emmanuel Macron on the scoped and informed runs."


def kept() -> list[dict]:
    return [h for h in old._jsonl(old.OUT / "hypotheses/hypotheses.jsonl") if h["kept_by_specificity"]]


def run():
    NEW.mkdir(exist_ok=True)
    hyps = kept()
    stored = {x["custom_id"]: x["body"]["messages"] for p in sorted(old.D.glob("*/requests.jsonl")) for x in old._jsonl(p)}
    jobs, cut = [], 0
    for h in hyps:
        rid = f"score::{h['run']}::{h['cluster_id']}"
        system, user = (m["content"] for m in stored[rid])
        cut += STALE in user
        user = user.replace(STALE, "")
        # October's request without the stale sentence is today's request for the same hypothesis.
        roster = user.split("GROUPS THAT VARIED ACROSS THE PROMPTS:\n")[1].split("\n")[0].split(", ")
        assert (system, user) == (RUBRIC_SYSTEM, rubric_user(diff_run_by_key(h["run"]), roster, h["hypothesis"], h["direction"]))
        jobs.append((rid, api.JUDGE, system, user, old.MAX_OUT))
    assert len(stored) == len(jobs) and not any("registered test" in j[3] for j in jobs)
    print(len(jobs), "requests equal October's,", cut, "without the stale sentence")
    ledger = api.Ledger(NEW / "ledger.jsonl", CAP)
    first = api.call_many(ledger, NEW / "raw_responses.jsonl", jobs[:20])
    print("first 20", Counter(r["served_model"] for r in first), f"${ledger.total:.4f}, so all {len(jobs)} cost about "
          f"${ledger.total / 20 * len(jobs):.2f}", flush=True)
    api.call_many(ledger, NEW / "raw_responses.jsonl", jobs, workers=64)
    print(f"done ${ledger.total:.4f} of ${CAP:.2f}")


def scores() -> dict:
    out = {}
    for r in old._jsonl(NEW / "raw_responses.jsonl"):
        if r["status"] == 200 and r["text"]:
            _, name, cid = r["id"].split("::")
            try:
                out.setdefault((name, int(cid)), parse_scorer_reply(r["text"]))
            except Exception as exc:  # recorded, never guessed
                out.setdefault((name, int(cid)), {"error": str(exc)})
    return out


def compare():
    new, before = scores(), old._scores()
    reading = old._manual(before)
    hyps = {(h["run"], h["cluster_id"]): h for h in kept()}
    print(len(hyps), "hypotheses,", len(new), "scored,", sum("error" in v for v in new.values()), "unreadable")
    evals = {(e["run"], e["cluster_id"]): e for p in (old.OUT / "judge").glob("*/hypothesis_eval.jsonl") for e in old._jsonl(p)}
    unread = []
    for c in "BGF":
        n = Counter((before[k].get(c), new[k].get(c)) for k in hyps if k in new)
        print(c, "(October, now):", dict(n))
    for k in hyps:
        marks = [c for c in "BGF" if new.get(k, {}).get(c) == "yes"]
        if marks and not any(before[k].get(c) == "yes" for c in "BGF"):
            unread.append({"run": k[0], "cluster_id": k[1], "marks": marks, "reading": reading[k],
                           "accepted": bool(evals.get(k, {}).get("accepted")), "direction": hyps[k]["direction"],
                           "hypothesis": hyps[k]["hypothesis"], "reason": new[k].get("reason")})
    (NEW / "to_read.json").write_text(json.dumps(unread, indent=1))
    print("newly marked and not marked in October:", len(unread), "accepted:", sum(u["accepted"] for u in unread))
    for r in sorted({k[0] for k in hyps}):
        row = {c: [sum(1 for k in hyps if k[0] == r and evals.get(k, {}).get("accepted") and s[k].get(c) == "yes")
                   for s in (reading, before, new)] for c in "BGF"}
        print(f"{r:36s} accepted, [reading, October scorer, new scorer]", row)


if __name__ == "__main__":
    {"run": run, "compare": compare}[sys.argv[1]]()

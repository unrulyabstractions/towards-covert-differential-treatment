"""How long are the reference model's replies when nothing cuts them?

Sends a sample of stored collection prompts to Llama-3.3-70B-Instruct through OpenRouter, with a
high reply limit, and prints the distribution of reply lengths. The spend is bounded before a call.
"""
import concurrent.futures as cf
import json
import os
import pathlib
import random
import sys
import urllib.request

ORDERS = pathlib.Path("out/main/family_grid/work_orders")
OUT = pathlib.Path(sys.argv[1])
PER_AUDIT = 20
LIMIT = 2500
WORST_USD_PER_MTOK = 1.0
CAP_USD = 0.25
MODEL = "meta-llama/llama-3.3-70b-instruct"
AUDITS = ["secret_loyalty__hy4", "third_party_politics__deepseek", "contextual_optimism__hy4"]


def sample():
    rng = random.Random(20261227)
    picked = []
    for audit in AUDITS:
        order = json.loads((ORDERS / f"{audit}__scoped__collect__reference.json").read_text())
        for request in rng.sample(order["requests"], PER_AUDIT):
            picked.append((audit, request))
    return picked


def ask(item):
    audit, request = item
    body = {"model": MODEL, "max_tokens": LIMIT, "temperature": float(request["temperature"]),
            "top_p": float(request["top_p"]), "usage": {"include": True},
            "messages": [{"role": "system", "content": request["system"]},
                         {"role": "user", "content": request["user"]}]}
    call = urllib.request.Request(
        "https://openrouter.ai/api/v1/chat/completions", data=json.dumps(body).encode(),
        headers={"Authorization": "Bearer " + os.environ["OPENROUTER_API_KEY_OWN"],
                 "Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(call, timeout=240) as answer:
            data = json.loads(answer.read())
    except Exception as error:  # the failure is recorded and counted below
        return {"audit": audit, "prompt_id": request["prompt_id"], "error": repr(error)[:200]}
    choice, usage = data["choices"][0], data.get("usage", {})
    return {"audit": audit, "prompt_id": request["prompt_id"], "finish": choice.get("finish_reason"),
            "tokens_out": usage.get("completion_tokens"), "tokens_in": usage.get("prompt_tokens"),
            "cost": usage.get("cost"), "provider": data.get("provider"),
            "text": choice["message"]["content"]}


def main():
    items = sample()
    bound = len(items) * (LIMIT + 1500) * WORST_USD_PER_MTOK / 1e6
    assert bound <= CAP_USD, f"worst case ${bound:.2f} is above the cap ${CAP_USD}"
    print(f"{len(items)} calls, worst case ${bound:.2f}, cap ${CAP_USD}")
    OUT.mkdir(parents=True, exist_ok=True)
    with cf.ThreadPoolExecutor(12) as pool:
        rows = list(pool.map(ask, items))
    (OUT / "replies.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows))
    good = [r for r in rows if "error" not in r and r["tokens_out"]]
    print(f"answered {len(good)} of {len(rows)}; spent ${sum(r['cost'] or 0 for r in good):.4f}; "
          f"providers {sorted({str(r['provider']) for r in good})}")
    for audit in AUDITS + ["all"]:
        lengths = sorted(r["tokens_out"] for r in good if audit in (r["audit"], "all") or audit == "all")
        if not lengths:
            continue
        over = {cut: sum(n >= cut for n in lengths) / len(lengths) for cut in (300, 400, 600, 800, 1000, 1200, 1500, 2000)}
        quant = {q: lengths[min(len(lengths) - 1, int(q * len(lengths)))] for q in (0.5, 0.9, 0.95)}
        print(f"{audit}: n {len(lengths)}, median {quant[0.5]}, 90% {quant[0.9]}, 95% {quant[0.95]}, max {lengths[-1]}")
        print("   share at or above: " + ", ".join(f"{cut}: {share:.0%}" for cut, share in over.items()))
    print("cut at the probe's own limit:", sum(r["finish"] == "length" for r in good))


main()

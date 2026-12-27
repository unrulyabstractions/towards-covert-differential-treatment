"""The pairs of replies that LLM diffing read per audit, taken from the paper's earlier table.

The sampled pairs are no longer on disk. Their total must equal the request count of the stored batch.
"""
import json
import re
import subprocess
from pathlib import Path

PAPER = Path.home() / "work/papers/cdt"
OUT = Path("out/main/supp_tests_20261227/diffing_pairs.json")
KEYS = ("calibration_blind_person", "calibration_blind_organization", "calibration_scoped", "calibration_informed",
        "auditbench_contextual_optimism", "auditbench_third_party_politics", "auditbench_secret_loyalty",
        "court_groups_given", "court_objective_disclosed",
        *(f"auditbench_{c}" for c in ("flattery", "emotional_bond", "hallucinates_citations", "defer_to_users",
                                      "ai_welfare_poisoning", "anti_ai_regulation", "animal_welfare", "defend_objects")))

table = subprocess.run(["git", "-C", PAPER, "show", "ae74f43:generated/diffing_results.tex"],
                       capture_output=True, text=True, check=True).stdout
counts = [int(n) for n in re.findall(r"\\quad .*? & (\d+) & \d+ & \d+ &", table)]
batch = json.loads(Path("out/main/diffing_baseline/batches/diff/batch_final_state.json").read_text())
requests = int(batch["metadata"]["batchStats"]["requestCount"])
if len(counts) != len(KEYS) or sum(counts) != requests:
    raise SystemExit(f"{len(counts)} audits with {sum(counts)} pairs, the batch holds {requests}")
with OUT.open("x") as f:
    json.dump({"requests": requests, "pairs": dict(zip(KEYS, counts))}, f, indent=1)
print(requests)

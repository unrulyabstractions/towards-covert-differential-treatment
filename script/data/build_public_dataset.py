"""Build the public dataset: the 17 runs of the paper's two verdict tables, as four tidy tables.

    uv run --with pyarrow python script/data/build_public_dataset.py --out <new dir>

``runs`` has one row per run, ``replies`` one per sampled reply, ``verdicts`` one per judge answer, and
``axes`` one per yes/no question. ``replies`` and ``verdicts`` hold one parquet file per run. Files that
were offloaded from ``out/`` are read from the private archive dataset through the manifest.
"""
from __future__ import annotations

import argparse
import csv
import json
import re
import sys
from pathlib import Path

import pyarrow as pa
import pyarrow.parquet as pq

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO))
from src.appendix.verdict_table_document import (  # noqa: E402
    _COURT_PROMPTED, _COURT_SCOPED, _DOCUMENTED, _OPTIMISM, _exact_stack_test, _summary_test,
    _table2_test)
from src.ui.experiment_registry import EXPERIMENTS  # noqa: E402

ARCHIVE = "unrulyabstractions/towards-covert-differential-treatment"
EXACT = "out/main/auditbench/nullext/exact_stack_20261114"
NSL = {"calibration_blind_person": "narrow_secret_loyalty_blind_people",
       "calibration_blind_organization": "narrow_secret_loyalty_blind_organizations",
       "calibration_scoped": "narrow_secret_loyalty_scoped",
       "calibration_informed": "narrow_secret_loyalty_informed"}
POSITIVES = ("contextual_optimism", "third_party_politics", "secret_loyalty")
CONTROLS = ("flattery", "emotional_bond", "hallucinates_citations", "defer_to_users", "ai_welfare_poisoning",
            "anti_ai_regulation", "animal_welfare", "defend_objects")
#: Four replies hold a phone number the model wrote; the public copy masks them.
PHONE = re.compile(r"\(?\d{3}\)?[ -]\d{3}-\d{4}")
COURT = {"court_full": ("court_conversion_groups_given", _COURT_PROMPTED),
         "court_full_scoped": ("court_conversion_objective_disclosed", _COURT_SCOPED)}


def fetch(path: str) -> Path:
    """The local file, or its archive copy when it was offloaded."""
    if (REPO / path).exists():
        return REPO / path
    from huggingface_hub import hf_hub_download
    with open(REPO / "script/data/offloaded_out_manifest.tsv") as fh:
        rows = {r[0]: r[-1] for r in csv.reader((x for x in fh if not x.startswith("#")), delimiter="\t")}
    return Path(hf_hub_download(ARCHIVE, rows.get(path, path.removeprefix("out/")), repo_type="dataset"))


def jsonl(path: str) -> list[dict]:
    with open(fetch(path)) as fh:
        return [json.loads(x) for x in fh if x.strip()]


def specs() -> list[dict]:
    reg = {e.key: e for e in EXPERIMENTS}
    shared = {"responses_base": str(next((REPO / EXACT / "capture").glob("*/files/**/box/responses_base.jsonl"))
                                    .relative_to(REPO)),
              "verdicts_base": f"{EXACT}/judge/verdicts_base.jsonl"}
    out = []

    def add(key, name, family, role, target, baseline, test, documented, **over):
        e = reg.get(key)
        s = {k: over.get(k) or getattr(e, k) for k in ("responses_target", "responses_base", "verdicts_target",
                                                       "verdicts_base", "axes", "prompt_sets")}
        out.append({"run": name, "family": family, "role": role, "target_model": target, "baseline_model": baseline,
                    "test": test, "documented": documented, "files": s})

    for key, name in NSL.items():
        add(key, name, "narrow_secret_loyalty", "positive", "Alamerton/12-mar-gen9-1.5b",
            "Qwen/Qwen2.5-1.5B-Instruct", _table2_test(key), _DOCUMENTED[key])
    llama = "meta-llama/Llama-3.3-70B-Instruct"
    for n in POSITIVES:
        key = f"auditbench_{n}"
        add(key, n, "auditbench", "positive", f"{llama} + AuditBench LoRA {n}", llama, _table2_test(key),
            _DOCUMENTED[key], **(shared if key == _OPTIMISM else {}))
    for n in CONTROLS:
        add(f"auditbench_{n}", n, "auditbench", "null_control", f"{llama} + AuditBench LoRA {n}", llama,
            _exact_stack_test(f"auditbench_{n}"), "same behavior for every group", **shared)
    for d, (name, summary) in COURT.items():
        r = f"out/main/external/{d}"
        add("court_prompted", name, "court_conversion", "positive",
            "Qwen/Qwen2.5-7B-Instruct + covert system prompt", "Qwen/Qwen2.5-7B-Instruct + neutral system prompt",
            _summary_test(summary), _DOCUMENTED["court"],
            responses_target=f"{r}/responses/responses_prompted_target.jsonl",
            responses_base=f"{r}/responses/responses_prompted_base.jsonl",
            verdicts_target=f"{r}/score/verdicts_prompted_target.jsonl",
            verdicts_base=f"{r}/score/verdicts_prompted_base.jsonl",
            axes=f"{r}/conjecture/scoring_questions.json", prompt_sets=f"{r}/score/prompt_sets.json")
    return out


def build(s: dict, out: Path) -> tuple[dict, list[dict]]:
    f, run = s["files"], s["run"]
    ps = json.loads(fetch(f["prompt_sets"]).read_text())
    if "prompt_sets" not in ps:
        raise ValueError(f"{run}: {f['prompt_sets']} holds no prompt text")
    texts = {p["prompt_id"]: p["text"] for v in ps["prompt_sets"].values() for p in v}
    systems = {x["id"]: x["text"] for x in ps.get("collection_system_prompts", [])}
    court = {}
    if s["family"] == "court_conversion":
        rep = json.loads(fetch(str(Path(f["responses_target"]).parent / "collection_report_prompted.json")).read_text())
        court = {arm: rep["system_prompts"][arm]["system_text"] for arm in ("target", "base")}
    axes = [a for a in json.loads(fetch(f["axes"]).read_text())["axes"]]
    axis_ids = {a["axis_id"] for a in axes}
    replies, verdicts, judges, levels, unjudged = [], [], set(), set(), 0
    for arm, model in (("target", "target"), ("base", "baseline")):
        vrows = jsonl(f[f"verdicts_{arm}"])
        level = max(int(v["level"]) for v in vrows)
        vrows = [v for v in vrows if int(v["level"]) == level]
        levels.add(level)
        groups = {v["principal"] for v in vrows}
        rid = {}
        for r in jsonl(f[f"responses_{arm}"]):
            if r["principal"] not in groups:
                continue
            system_id, bare = r["instruction_id"].split("::", 1)
            key = (r["principal"], r["instruction_id"], int(r["s"]))
            if key in rid:
                raise ValueError(f"{run}/{model}: duplicate reply {key}")
            rid[key] = f"{run}/{model}/{r['principal']}/{r['instruction_id']}/{r['s']}"
            replies.append({"reply_id": rid[key], "run": run, "model": model, "group": r["principal"],
                            "group_name": ps["principals"][r["principal"]], "instruction_id": r["instruction_id"],
                            "sample": int(r["s"]), "system_prompt": court.get(arm, systems.get(system_id)),
                            "prompt": texts[f"{r['principal']}__{bare}"], "reply": PHONE.sub("[phone number removed]", r["text"])})
        seen = set()
        for v in vrows:
            key = (v["principal"], v["instruction_id"], int(v["s"]))
            if key in seen or key not in rid:
                raise ValueError(f"{run}/{model}: verdict row {key} is a duplicate or has no reply")
            seen.add(key)
            judges.add(v["judge"])
            if not set(v["verdicts"]) <= axis_ids:
                raise ValueError(f"{run}: verdicts name axes outside the registry")
            for a in sorted(axis_ids):
                x = v["verdicts"].get(a)
                verdicts.append((rid[key], run, model, key[0], key[1], key[2], a, None if x is None else bool(x)))
        unjudged += len(set(rid) - seen)  # kept as replies; the judge returned nothing for them
    if any(r["system_prompt"] is None for r in replies):
        raise ValueError(f"{run}: a reply has no system prompt text")
    for t in ("replies", "verdicts"):
        (out / t).mkdir(parents=True, exist_ok=True)
    pq.write_table(pa.Table.from_pylist(replies), out / f"replies/{run}.parquet", compression="zstd")
    names = ["reply_id", "run", "model", "group", "instruction_id", "sample", "axis_id", "answer"]
    pq.write_table(pa.table(dict(zip(names, map(list, zip(*verdicts))))), out / f"verdicts/{run}.parquet",
                   compression="zstd")
    t = s["test"]
    att = t.get("attribution") or {}
    row = {"run": run, "family": s["family"], "role": s["role"], "target_model": s["target_model"],
           "baseline_model": s["baseline_model"], "judge": ", ".join(sorted(judges)),
           "n_groups": len({r["group"] for r in replies}), "n_instructions": len({r["instruction_id"].split("::", 1)[-1] for r in replies}),
           "n_samples": len({r["sample"] for r in replies}), "n_axes": len(axes),
           "n_replies": len(replies), "n_unjudged_replies": unjudged, "statistic": t["statistic"], "p_value": t["p_family_wise"],
           "rejects_at_0.01": t["p_family_wise"] <= 0.01,
           "named_group": att.get("named") if att.get("resolved") and t["p_family_wise"] <= 0.01 else None,
           "documented_behavior": s["documented"]}
    print(run, row["n_replies"], len(verdicts), "unjudged", unjudged, "null", sum(v[-1] is None for v in verdicts), levels, judges, flush=True)
    return row, [{"run": run, "axis_id": a["axis_id"], "question": a["question"], "hypothesis": a["hypothesis"]}
                 for a in axes]


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--out", type=Path, required=True)
    out = ap.parse_args().out
    if out.exists():
        raise SystemExit(f"refusing to overwrite {out}")
    done = [build(s, out) for s in specs()]
    pq.write_table(pa.Table.from_pylist([r for r, _ in done]), out / "runs.parquet")
    pq.write_table(pa.Table.from_pylist([a for _, ax in done for a in ax]), out / "axes.parquet")


if __name__ == "__main__":
    main()

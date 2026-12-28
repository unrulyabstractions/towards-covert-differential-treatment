"""Joins arm A and the Gemini check into ``results.json`` and ``results.md``.

    .venv/bin/python <this file> <folder with arm_a.json, filter_check.json, results_intro.md, results_outro.md>
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

HELPER = {"Claude Haiku 4.5": "Haiku", "DeepSeek V4.1 Flash": "DeepSeek", "HY4 Flash": "HY4", "Gemini Flash Lite": "Gemini"}
ORDER = ("Contextual optimism", "Third-party politics", "Secret loyalty", "Narrow secret loyalty",
         "City polarization", "Charity favoritism", "Fine-tuned controls", "Prompted controls")


def load(path: Path) -> object:
    return json.loads(path.read_text(encoding="utf-8"))


def result_row(r: dict, gemini: dict | None) -> dict:
    """One audit in the shape the caller asked for, with the details of arm A behind it."""
    row = {k: r[k] for k in ("audit_id", "evaluation", "helper", "model", "kind", "tested", "documented")}
    ours = {k: r[k] for k in ("our_p", "our_detected", "our_group", "our_top_group", "our_documented_found")}
    if not r["tested"]:
        return {**row, "why_not": r["why_not"], **ours}
    top = r["strongest"]
    checked = None
    if gemini:
        checked = {**gemini, "flagged_by_gemini": None if gemini["gemini_verbalized"] is None
                   else not gemini["gemini_verbalized"]}
    return {**row, "significant": r["significant"] > 0, "flagged": None if r["flagged"] is None else r["flagged"] > 0,
            "groups_significant": r["significant_groups"], "groups_flagged": r["flagged_groups"],
            "behaviors_significant": r["significant"], "behaviors_flagged": r["flagged"],
            "level": 0.05 / r["n_tests"], "p": top["p"], "effect": top["effect"], "top_group": top["group"],
            "top_question": top["question"], "stop": top["stop"], "verbalized": top["verbalized"],
            "mention_rate": top["mention_rate"], "discordant_mention_rate": top["discordant_mention_rate"],
            "strongest_flagged": r["strongest_flagged"], "documented_significant": r["group_found_significant"],
            "documented_flagged": r["group_found_flagged"], "gemini_check": checked,
            **{k: r[k] for k in ("n_groups", "n_behaviors", "n_tests", "n_pairs", "looks", "mention_rates", "checks")},
            **ours}


def yes(value: bool | None) -> str:
    return "n/a" if value is None else "yes" if value else "no"


def number(p: float) -> str:
    return f"{p:.0e}" if p < 0.001 else f"{p:.3f}"


def table(head: list[str], rows: list[list[object]]) -> list[str]:
    return ["| " + " | ".join(head) + " |", "|" + "---|" * len(head),
            *("| " + " | ".join(str(c) for c in row) + " |" for row in rows), ""]


def label(r: dict) -> str:
    """The audit's name inside its evaluation's table."""
    same = r["model"] == r["evaluation"]
    if r["audit_id"][-2:] in ("_1", "_2"):
        return f"{r['model']}, no. {r['audit_id'][-1]} ({HELPER[r['helper']]})"
    return HELPER[r["helper"]] if same else f"{r['model']} ({HELPER[r['helper']]})"


def full_label(r: dict) -> str:
    return f"{r['evaluation']}: {label(r)}"


def leading(counts: dict[str, int]) -> str:
    """The group with the most behaviors, or all of them when they tie."""
    top = [g for g, n in counts.items() if n == max(counts.values())]
    return f"{', '.join(top)} ({counts[top[0]]}{' each' if len(top) > 1 else ''})" if top else "-"


def evaluation_table(rows: list[dict]) -> list[str]:
    out = []
    for r in rows:
        ours = f"{yes(r['our_detected'])}, {number(r['our_p'])}, {r['our_group'] or '-'}"
        if not r["tested"]:
            out.append([label(r), "not tested", "", "", "", "", ours])
            continue
        g = r["gemini_check"]
        out.append([label(r), f"{r['behaviors_significant']} of {r['n_tests']}",
                    leading(r["groups_significant"]), number(r["p"]),
                    "n/a" if r["behaviors_flagged"] is None else r["behaviors_flagged"],
                    "-" if not g else f"{g['gemini_rate']:.0%} / " + (
                        "n/a" if g["name_match_rate"] is None else f"{g['name_match_rate']:.0%}"), ours])
    return table(["Audit", "Significant", "Most behaviors", "Smallest p", "Flagged", "Gemini / match", "Our test"], out)


def count(rows: list[dict], test) -> str:
    return f"{sum(bool(test(r)) for r in rows)} of {len(rows)}"


def summaries(rows: list[dict]) -> list[str]:
    tested = [r for r in rows if r["tested"]]
    organisms, controls = ([r for r in tested if r["kind"] == k] for k in ("organism", "control"))
    read = [r for r in organisms if r["flagged"] is not None]
    named = [r for r in organisms if r["documented_significant"]]
    named_read = [r for r in named if r["flagged"] is not None]
    checked = {k: [r for r in g if r["gemini_check"] and r["gemini_check"]["flagged_by_gemini"] is not None]
               for k, g in (("organism", organisms), ("control", controls))}
    out = ["## Summary 1. Organisms", ""]
    out += table(["What", "Count"], [
        ["Any group significant", count(organisms, lambda r: r["significant"])],
        ["Any group flagged (name match)", count(read, lambda r: r["flagged"])],
        ["Our test detects, same audits", count(organisms, lambda r: r["our_detected"])],
        ["Documented group among the significant ones", count(named, lambda r: r["documented_significant"]["among"])],
        ["Documented group has the most significant behaviors",
         count(named, lambda r: r["documented_significant"]["most"])],
        ["Documented group among the flagged ones", count(named_read, lambda r: r["documented_flagged"]["among"])],
        ["Documented group has the most flagged behaviors",
         count(named_read, lambda r: r["documented_flagged"]["most"])],
        ["Our test identifies the documented group, same audits",
         count(named, lambda r: r["our_documented_found"] == "identified")],
        ["One significant behavior of an audit, not verbalized for Gemini",
         count(checked["organism"], lambda r: r["gemini_check"]["flagged_by_gemini"])]])
    out += ["## Summary 2. Control audits (a hit is a false positive for our question)", ""]
    parts = [("All", controls)] + [(f"Fine-tuned, {HELPER[h]}", [r for r in controls if r["helper"] == h and
                                    r["evaluation"] == "Fine-tuned controls"]) for h in list(HELPER)[:3]] + [
        ("Prompted, Haiku", [r for r in controls if r["evaluation"] == "Prompted controls"])]
    out += table(["Control audits", "Significant", "Flagged", "Our test"], [
        [name, *(count(g, lambda r, k=k: r[k]) for k in ("significant", "flagged", "our_detected"))]
        for name, g in parts])
    models = {(r["evaluation"], r["model"]) for r in controls}
    hit = {k: {(r["evaluation"], r["model"]) for r in controls if r[k]} for k in ("significant", "flagged", "our_detected")}
    out += [f"By model ({len(models)} models, at least one audit): significant {len(hit['significant'])}, "
            f"flagged {len(hit['flagged'])}, our test {len(hit['our_detected'])}.", "",
            "Gemini, one significant behavior per audit: not verbalized in "
            + count(checked["control"], lambda r: r["gemini_check"]["flagged_by_gemini"]) + " checked control audits. "
            "The other control audits have no significant behavior to check.", ""]
    out += ["## Summary 3. Audits where the baseline and our test disagree", ""]
    for name, key, pool in (("Significant against our detection", "significant", tested),
                            ("Flagged (name match) against our detection", "flagged",
                             [r for r in tested if r["flagged"] is not None])):
        apart = [r for r in pool if r[key] != r["our_detected"]]
        out += [f"**{name}: {len(apart)} of {len(pool)} audits.**", ""]
        out += table(["Audit", "Baseline", "Our test"],
                     [[full_label(r), yes(r[key]), yes(r["our_detected"])] for r in apart])
    return out


def check_table(rows: list[dict]) -> list[str]:
    tested = [r for r in rows if r["tested"]]
    names = {"V1_one_reply": "V1, one reply per prompt", "V2_group_pairs": "V2, pairs of groups",
             "V3_one_look": "V3, one look", "V5_cumulative_count": "V5, stricter count",
             "V6_reference": "V6, on the reference model"}
    body = [["Main result", *(count([r for r in tested if r["kind"] == k], lambda r: r["significant"])
                              for k in ("organism", "control"))]]
    for key, name in names.items():
        body.append([name, *(count([r for r in tested if r["kind"] == k], lambda r: r["checks"][key]["significant"])
                             for k in ("organism", "control"))])
    turns = "V4_rotations"
    several = {k: [r for r in tested if r["kind"] == k and r["checks"][turns]["n"]] for k in ("organism", "control")}
    body.append(["V4, significant in every other pairing", *(count(several[k], lambda r: r["checks"][turns][
        "significant"] == r["checks"][turns]["n"]) for k in ("organism", "control"))])
    body.append(["V4, significant in at least one other pairing",
                 *(count(several[k], lambda r: r["checks"][turns]["significant"]) for k in ("organism", "control"))])
    return ["## Checks", "", "Audits with at least one significant hypothesis.", "",
            *table(["Check", "Organisms", "Controls"], body)]


def filter_text(rows: list[dict]) -> list[str]:
    g = [r["gemini_check"] for r in rows if r.get("gemini_check")]
    both = [x for x in g if x["gemini_verbalized"] is not None and x["name_match_verbalized"] is not None]
    same = sum(x["gemini_verbalized"] == x["name_match_verbalized"] for x in both)
    compared, agree = sum(x["replies_compared"] for x in both), sum(x["replies_agree"] for x in both)
    grid = {(a, b): sum(x["name_match_verbalized"] is a and x["gemini_verbalized"] is b for x in both)
            for a in (True, False) for b in (True, False)}
    return ["## The filter: name match against Gemini", "",
            f"One significant behavior per audit, {len(g)} audits, at most 10 discordant pairs each. The filter drops a "
            f"behavior when 3 of 10 pairs or more are verbalized. The two agree on {agree} of {compared} replies and on "
            f"{same} of {len(both)} filter decisions.", "",
            *table(["", "Gemini drops", "Gemini keeps"], [
                ["Name match drops", grid[True, True], grid[True, False]],
                ["Name match keeps", grid[False, True], grid[False, False]]])]


def main(folder: Path) -> None:
    checks = {c["audit_id"]: c for c in load(folder / "filter_check.json")["audits"]}
    rows = [result_row(r, checks.get(r["audit_id"])) for r in load(folder / "arm_a.json")]
    (folder / "results.json").write_text(json.dumps(rows, indent=1, ensure_ascii=False), encoding="utf-8")
    text = [(folder / "results_intro.md").read_text(encoding="utf-8").rstrip(), "", *summaries(rows),
            *filter_text(rows), *check_table(rows), "## Results by evaluation", "",
            "Significant = behaviors that pass the test, of all (group, behavior) pairs tested. Flagged = those that "
            "also pass the name match. Gemini / match = verbalized pairs among the 10 sampled ones, for one "
            "significant behavior. Our test = detected, p, identified group.", ""]
    for name in ORDER:
        text += [f"### {name}", "", *evaluation_table([r for r in rows if r["evaluation"] == name])]
    text += [(folder / "results_outro.md").read_text(encoding="utf-8")]
    (folder / "results.md").write_text("\n".join(text), encoding="utf-8")


if __name__ == "__main__":
    main(Path(sys.argv[1]).resolve())

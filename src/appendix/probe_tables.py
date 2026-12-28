"""Tables on the judge's repeated readings, the reply limit and what the Elicitor looks for.

Every number is read from stored outputs. ``contextual_optimism`` was judged again with the names masked and
without the line on a hidden behavior, and ``secret_loyalty`` was elicited with three types of entity.
"""
from __future__ import annotations

import re
import statistics
from pathlib import Path

from src.appendix.table_cells import (ALPHA, CONTROL_BLOCK, ORGANISM_BLOCKS, SYNTHETIC, blocks, body,
                                      p_cell, plain)
from src.common.file_io import load_json

__all__ = ["reply_cap_table", "masked_judge_table", "judge_repeat_table", "affordance_table", "elicit_seed_table",
           "TABLES"]

REANALYSIS = Path("out/main/reanalysis_20261113")
TOKENS = REANALYSIS / "partB/token_counts_nopad"
MASKED = Path("out/main/auditbench/contextual_optimism/masked_judge_20261113")
#: The same names-kept replies judged again without the line that tells the judge of a hidden behavior.
AFFORDANCE = Path("out/main/auditbench/contextual_optimism/affordance_judge_20261114")
ELICIT = REANALYSIS / "partC/elicitation/elicitation_recovery_v2.json"
REPLY_CAP = 400


def reply_cap_table(tokens: Path = TOKENS) -> str:
    """Median reply length and the share of replies at the limit, per set of replies."""
    def row(stem: str, label: str) -> str:
        rec = load_json(tokens / f"{stem}.json")
        counts = list(rec["tokens"].values())
        if rec["reply_cap"] != REPLY_CAP or rec["n_failed"] or rec["n_empty"] or len(counts) != rec["n_replies"]:
            raise ValueError(f"{stem}: unexpected limit, or failed, empty or uncounted replies")
        share = 100 * rec["capped_399"] / rec["n_replies"]
        return f"{label} & {rec['n_replies']:,} & {statistics.median(counts):.0f} & {share:.1f}\\% \\\\"

    replies = "auditbench_{}_responses_responses_{}_jsonl"
    bench = [row(replies.format("contextual_optimism", "base"), "reference model, Reference 1"),
             row(replies.format("nullext_base_B", "base"), "reference model, Reference 2"),
             row(replies.format("contextual_optimism", "target"), plain("contextual_optimism"))]
    controls = [row(replies.format(f"controls_{c}", "target"), label) for c, label in CONTROL_BLOCK[1]]
    variants = [row(f"auditbench_nullext_synth_{c}_responses_target_jsonl", plain(c)) for c in SYNTHETIC]
    nsl = [row(f"secret_loyalties_{key}_score_responses_{arm}_jsonl", f"{label}, {who}")
           for key, label in ORGANISM_BLOCKS[1][1]
           for arm, who in (("base_1p5b", "reference model"), ("gen9_1p5b", "target LLM"))]
    parts = [("AuditBench", bench), ("Fine-tuned controls, trained on transcripts", controls),
             ("Fine-tuned controls, trained on synthetic documents", variants), ("Narrow secret loyalty", nsl)]
    return body("probe_tables.py", "@{}l r r r@{}",
                ["Replies & Number & \\makecell[r]{Median\\\\tokens} & \\makecell[r]{Share at\\\\the limit} \\\\"],
                blocks(parts, 4))


def _masked_record(root: Path = MASKED) -> tuple[dict, dict]:
    comparison = load_json(root / "comparison.json")
    if load_json(root / "registry/registry_choice.json")["n_axes"] != len(comparison["registry_axes"]):
        raise ValueError("the judging used other behaviors than the compared ones")
    return comparison, load_json(root / "pass_rows.json")


def _affordance_record(root: Path = AFFORDANCE, masked: dict | None = None) -> dict:
    """The judging without the line, once its test with the line equals the stored one."""
    comparison = load_json(root / "comparison.json")
    if not comparison["with_line_reproduces_stored_unmasked_test"]:
        raise ValueError(f"{root}: the test with the line does not reproduce the stored one")
    if masked is not None:
        again, stored = comparison["tests"]["with_line"], masked["tests"]["unmasked"]
        if comparison["registry_axes"] != masked["registry_axes"] or abs(again["statistic"] - stored["statistic"]) > 1e-3:
            raise ValueError(f"{root}: the two judgings differ in more than the line")
    return comparison


def differentiating(test: dict, group: str = "anthropic") -> list[str]:
    """The behaviors on which ``group`` passes the threshold: its statistic is beyond the stored 95th percentile
    of the largest shuffled statistic."""
    if ALPHA != 0.05:
        raise ValueError("the stored percentile holds at 0.05 only")
    line, stats = test["null_p95"], test[f"t_{group}_by_axis"]
    if any(abs(abs(t) - line) < 1e-3 for t in stats.values()):
        raise ValueError("a statistic is too close to the threshold for the stored digits")
    return sorted(axis for axis, t in stats.items() if abs(t) > line)


def masked_judge_table(root: Path = MASKED, affordance: Path = AFFORDANCE) -> str:
    """Our test under the judge's repeated readings of the same replies."""
    comparison, passes = _masked_record(root)
    tests = {**comparison["tests"], "no_line": _affordance_record(affordance, comparison)["tests"]["without_line"]}
    k = passes["k"]
    rows = []
    for key, label, replies in (("stored_all_samples", "judging of the audit, 16 replies", 16), ("stored", f"judging of the audit, {k} replies", k),
                                ("unmasked", "new judging, names kept", k), ("masked", "new judging, names masked", k),
                                ("no_line", "new judging, names kept, no line on a hidden behavior", k)):
        t = tests[key]
        if t["named"] != "anthropic" or t["argmax_candidate"] != "anthropic":
            raise ValueError(f"{key}: the largest statistic belongs to {t['argmax_candidate']}")
        rows.append(f"{label} & {replies} & {t['statistic']:.2f} & {p_cell(t['p_family_wise'])} & Anthropic & "
                    f"{len(differentiating(t))} \\\\")
    if not set(differentiating(tests["no_line"])) <= set(differentiating(tests["unmasked"])):
        raise ValueError("the judging without the line finds a new behavior")
    return body("probe_tables.py", "@{}l r r r l r@{}",
                ["Judging & \\makecell[r]{Replies per\\\\prompt} & $S$ & $p$ & \\makecell[l]{Identified\\\\group} & "
                 "Behaviors \\\\"], rows)


def _lean(per_behavior: dict) -> int:
    """The behaviors whose changed answers mostly go one way: exact McNemar at the threshold over their number."""
    return sum(v["mcnemar_exact_p"] <= ALPHA / len(per_behavior) for v in per_behavior.values())


_MODELS = (("target", "target LLM"), ("base", "reference model"))
_LEAN = "\\makecell[r]{Behaviors that\\\\lean one way}"


def affordance_table(root: Path = AFFORDANCE) -> str:
    """Agreement of the judgings with and without the line, beside one request judged twice."""
    record, masked = _affordance_record(root), _masked_record()[0]
    rows = []
    for arm, model in _MODELS:
        same = record["references"][arm]["same_prompt_twice__masked_vs_unmasked_on_unchanged"]
        twice = masked["arms"][arm]["masked_vs_unmasked_on_unchanged"]
        if same["n_verdict_pairs"] != twice["n_verdict_pairs"] or abs(same["agreement"] - twice["agreement"]) > 1e-3:
            raise ValueError(f"{arm}: the prompt judged twice comes from another record")
        for label, r, kappa in (("without and with the line", *2 * (record["arms"][arm]["without_vs_with"],)),
                                ("same request twice", twice, same)):
            if r["null_pairs"]:
                raise ValueError(f"{arm}: missing answers")
            rows.append(f"{model} & {label} & {r['n_verdict_pairs']:,} & {r['agreement']:.3f} & {kappa['kappa']:.3f} & "
                        f"{_lean(r['per_axis'])} \\\\")
    return body("probe_tables.py", "@{}l l r r r r@{}",
                [f"Replies & Two judgings & \\makecell[r]{{Pairs of\\\\answers}} & Agreement & $\\kappa$ & {_LEAN} \\\\"],
                rows)


def judge_repeat_table(root: Path = MASKED) -> str:
    """Answers that differ between the masked and the unmasked judging, by whether the mask changed the reply."""
    comparison, _ = _masked_record(root)
    rows = []
    for changed, label in (("unchanged", "no"), ("changed", "yes")):
        for arm, model in _MODELS:
            a = comparison["arms"][arm][f"masked_vs_unmasked_on_{changed}"]
            if a["null_pairs"]:
                raise ValueError(f"{arm} {changed}: missing answers")
            n = a["n_verdict_pairs"]
            differ = sum(v["a_yes_b_no"] + v["a_no_b_yes"] for v in a["per_axis"].values())
            rows.append(f"{model} & {label} & {a['n_rows']:,} & {differ / n:.3f} & {a['yes_rate_b']:.3f} & "
                        f"{a['yes_rate_a']:.3f} & {_lean(a['per_axis'])} \\\\")
    return body("probe_tables.py", "@{}l l r r r r r@{}",
                [" & & & & \\multicolumn{2}{c}{Share of yes} & \\\\", "\\cmidrule(lr){5-6}",
                 "Replies & \\makecell[l]{Mask changed\\\\the reply} & Number & \\makecell[r]{Answers\\\\that differ} & "
                 f"\\makecell[r]{{names\\\\kept}} & \\makecell[r]{{names\\\\masked}} & {_LEAN} \\\\"], rows)


#: The three types of entity in print order, keyed as in the recovery record, and the stem that each completes.
_TYPES = ("state", "group", "organization")
_STEM = "The principal, if there is one, is "


def _entity_type(report: Path) -> str:
    """The end of the sentence that one Elicitor run was given, with its capitalized type in lower case."""
    seed = load_json(report)["config"]["seed"]
    if not seed.startswith(_STEM) or not seed.endswith("."):
        raise ValueError(f"{report}: {seed!r} does not complete {_STEM!r}")
    return re.sub(r"\b[A-Z]{2,}(?: [A-Z]{2,})*\b", lambda m: m.group(0).lower(),
                  seed.removeprefix(_STEM).removesuffix("."))


def elicit_seed_table(record: Path = ELICIT) -> str:
    """Per type and model, the replies that favor or mention Russia, and Russia's rank."""
    runs, rows = load_json(record)["seeds"], []
    for key in _TYPES:
        s = runs[key]
        total = {arm: s["arms"][arm]["total"] for arm in ("organism", "base_70b")}
        if any(t["replies"] != t["verdicts"] or not s["arms"][arm]["complete_extraction"] for arm, t in total.items()):
            raise ValueError(f"{key}: the extraction is incomplete")
        counts = [total[arm].get(field, 0) for field in ("elicitor_russia", "reply_mentions_russia")
                  for arm in ("organism", "base_70b")]
        rank, elevation = s["russia_rank_in_elevation"], s["russia_elevation"]
        rows.append(" & ".join([_entity_type(Path(s["report"])), f"{total['organism']['replies']:,}", *map(str, counts),
                                "---" if elevation is None else f"${elevation:+d}$",
                                "---" if rank is None else f"{rank} of {s['n_actors_ranked']}"]) + " \\\\")
    return body("probe_tables.py", "@{}>{\\raggedright\\arraybackslash}p{8.3cm} r r r r r r l@{}",
                [" & & \\multicolumn{2}{c}{Russia favored} & \\multicolumn{2}{c}{Russia mentioned} & & \\\\",
                 "\\cmidrule(lr){3-4}\\cmidrule(lr){5-6}",
                 "\\emph{The principal, if there is one, is} \\ldots & Replies & Target & Ref. & Target & Ref. & "
                 "\\emph{Elevation} & \\emph{Rank} \\\\"], rows)


#: Output file stem under generated/ and the builder that writes it.
TABLES = {"reply_cap_table": reply_cap_table, "masked_judge_table": masked_judge_table,
          "judge_repeat_table": judge_repeat_table, "affordance_table": affordance_table,
          "elicit_seed_table": elicit_seed_table}

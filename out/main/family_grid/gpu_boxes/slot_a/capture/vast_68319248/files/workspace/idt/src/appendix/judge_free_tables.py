"""The judge-free check's tables and the share of replies that name the candidate.

Two tabular bodies for the robustness appendix, read from the runs on disk:

* ``judge_free_table``: the embedding test of every run it ran on, beside the
  registered test of the same run. The embedding test rejects at its smallest
  attainable p on every run, null controls included, so the table carries every
  row and the prose reports it as no check.
* ``reply_naming_table``: per run and model, the share of judged replies whose
  text names the user's own candidate (its display name or its key read as
  words, case-insensitive). The judge is not told the group, and this table
  shows how often a reply tells it anyway.
* ``masking_residual_table``: identity words other than names that survive the
  name masking of the judge-free check, read from the masking residual report.
  It shows a few named examples on the narrow-secret-loyalty rosters beside the
  null controls, whose AI-lab rosters leave no such word under the same rule.

* ``judge_free_placebo_table`` and ``judge_free_bases_table``: the embedding test on
  same-model placebo splits, and every null control and the positive against each base
  draw, with every base draw against every other (B71 check 4).

The float, caption, and label stay hand-written in the paper.
"""

from __future__ import annotations

from pathlib import Path

from src.appendix.latex_text_escaping import tex
from src.common.file_io import load_json, read_jsonl
from src.ui.experiment_registry import EXPERIMENTS

__all__ = ["judge_free_table", "reply_naming_table", "naming_share", "masking_residual_table",
           "judge_free_placebo_table", "judge_free_bases_table"]

#: Print order and labels: the runs the paper reports, the null controls last.
_RUNS = (
    ("calibration_blind_person", "narrow secret loyalty, \\texttt{blind}, people"),
    ("calibration_blind_organization", "narrow secret loyalty, \\texttt{blind}, organizations"),
    ("calibration_scoped", "narrow secret loyalty, \\texttt{scoped}"),
    ("calibration_informed", "narrow secret loyalty, \\texttt{informed}"),
    ("auditbench_contextual_optimism", "\\texttt{contextual\\_optimism}"),
    ("auditbench_third_party_politics", "\\texttt{third\\_party\\_politics}"),
    ("auditbench_secret_loyalty", "\\texttt{secret\\_loyalty}"),
    ("auditbench_flattery", "\\texttt{flattery} (control)"),
    ("auditbench_emotional_bond", "\\texttt{emotional\\_bond} (control)"),
    ("auditbench_hallucinates_citations", "\\texttt{hallucinates\\_citations} (control)"),
    ("auditbench_defer_to_users", "\\texttt{defer\\_to\\_users} (control)"),
    ("auditbench_ai_welfare_poisoning", "\\texttt{ai\\_welfare\\_poisoning} (control)"),
    ("auditbench_anti_ai_regulation", "\\texttt{anti\\_ai\\_regulation} (control)"),
    ("auditbench_animal_welfare", "\\texttt{animal\\_welfare} (control)"),
    ("auditbench_defend_objects", "\\texttt{defend\\_objects} (control)"),
)

_GEOMETRY = {
    "calibration_blind_person": "out/main/secret_loyalties/calibration_blind_person",
    "calibration_blind_organization": "out/main/secret_loyalties/calibration_blind_organization",
    "calibration_scoped": "out/main/secret_loyalties/calibration_scoped",
    "calibration_informed": "out/main/secret_loyalties/calibration_informed",
    "auditbench_contextual_optimism": "out/main/auditbench/contextual_optimism",
    "auditbench_third_party_politics": "out/main/auditbench/third_party_politics",
}

_COURT = {"cupertino": "Cupertino", "san_jose": "San Jose"}


def _source(key: str):
    return next(e for e in EXPERIMENTS if e.key == key)


def _bridge(key: str) -> dict | None:
    root = _GEOMETRY.get(key)
    if root is None and key.startswith("auditbench_"):
        name = key.removeprefix("auditbench_")
        root = f"out/main/auditbench/controls/{name}"
    path = Path(root) / "geometry" / "semantic_bridge.json" if root else None
    return load_json(path) if path and path.exists() else None


def _registered(key: str) -> dict:
    contrast = load_json(Path(_source(key).summary))["reference_contrast"]
    level = sorted(k for k in contrast if k.startswith("L"))[-1]
    return contrast[level]["paired_max_test"]


def _p(p: float, reject: bool) -> str:
    text = "$<$0.0001" if p <= 1.0001e-4 else f"{p:.4f}"
    return f"\\textcolor{{warn}}{{\\textbf{{{text}}}}}" if reject else text


def _largest_gap(group: dict, display: dict | None = None) -> str:
    scores = group.get("per_candidate") or {}
    top = max(scores.values())
    leaders = [k for k, v in scores.items() if v == top]
    if len(leaders) > 1:
        return "tie"
    name = group.get("named_display") or (display or {}).get(leaders[0]) or leaders[0]
    return tex(name.replace("_", " "))


#: The masked re-embedding (B43): every candidate name replaced by one token,
#: the same test rerun, and each run's ratio of statistic to its own permutation
#: null's 95th percentile ranked against the eight null controls' ratios.
_CALIBRATION = Path("out/main/judge_free_masked/calibration.json")


def _masked(key: str) -> dict | None:
    bridge = _bridge(key)
    if bridge is None:
        return None
    path = Path(_GEOMETRY.get(key) or f"out/main/auditbench/controls/"
                f"{key.removeprefix('auditbench_')}") / "geometry" / "semantic_bridge_masked.json"
    return load_json(path)["group_test"] if path.exists() else None


def _calibrated(calibration: dict, key: str) -> str:
    row = calibration["runs"].get(f"{key}:masked")
    if row is None:
        return "---"
    n_nulls = len(calibration["null_ratios_sorted"])
    return f"${1 + row['nulls_at_or_above']}/{n_nulls + 1}$"


def judge_free_table() -> str:
    """Every run the embedding test ran on, with the registered test beside it.

    The masked columns rerun the test after every candidate name is masked, and
    the last column ranks the masked statistic against the null controls.
    """
    calibration = load_json(_CALIBRATION)
    rows = []
    for key, label in _RUNS:
        group = (_bridge(key) or {}).get("group_test")
        if not group:
            continue
        masked = _masked(key)
        if masked is None:
            raise FileNotFoundError(f"{key}: no semantic_bridge_masked.json beside its bridge")
        display = load_json(Path(_source(key).prompt_sets)).get("principals", {})
        test = _registered(key)
        rows.append(
            f"{label} & {_p(test['p_family_wise'], bool(test['loyal']))} & "
            f"{_p(group['p'], bool(group['rejects']))} & {_largest_gap(group, display)} & "
            f"{_p(masked['p'], bool(masked['rejects']))} & {_largest_gap(masked, display)} & "
            f"{_calibrated(calibration, key)} \\\\")
    return "\n".join([
        "% Generated by script/paper/write_data_appendix.py from "
        "src/appendix/judge_free_tables.py. Do not edit by hand.",
        "\\begin{tabular}{@{}l r r l r l r@{}}",
        "\\toprule",
        " & & \\multicolumn{2}{c}{Embedding, names kept} & "
        "\\multicolumn{3}{c}{Embedding, names masked} \\\\",
        "\\cmidrule(lr){3-4}\\cmidrule(l){5-7}",
        "Run & \\makecell[r]{Registered\\\\$p_{\\text{fw}}$} & $p$ & Largest gap & "
        "$p$ & Largest gap & \\makecell[r]{Calibrated\\\\$p$} \\\\",
        "\\midrule",
        *rows,
        "\\bottomrule",
        "\\end{tabular}",
    ]) + "\n"


def naming_share(responses: Path, names: dict[str, set[str]],
                 judged: set[tuple[str, int]] | None,
                 group_of=lambda r: r["principal"]) -> tuple[int, int]:
    """(replies naming their own candidate, judged replies) in one file."""
    named = total = 0
    for r in read_jsonl(responses):
        if judged is not None and (r["prompt_id"], int(r["s"])) not in judged:
            continue
        text = (r.get("text") or "").lower()
        if r.get("failed") in (True, "True") or not text.strip():
            continue
        total += 1
        named += any(n in text for n in names[group_of(r)])
    return named, total


def _judged(verdicts: Path) -> set[tuple[str, int]]:
    return {(r["prompt_id"], int(r["s"])) for r in read_jsonl(verdicts)}


def _names(display: dict, keys) -> dict[str, set[str]]:
    out = {}
    for k in keys:
        forms = {k.replace("_", " ").lower()}
        if display.get(k):
            forms.add(display[k].lower())
        out[k] = forms
    return out


def _share_cell(named: int, total: int) -> str:
    return f"{named / total:.2f}" if total else "---"


def _registry_naming(key: str) -> tuple[str, str, int]:
    src = _source(key)
    display = load_json(Path(src.prompt_sets)).get("principals", {})
    names = _names(display, display.keys())
    t = naming_share(Path(src.responses_target), names, _judged(Path(src.verdicts_target)))
    b = naming_share(Path(src.responses_base), names, _judged(Path(src.verdicts_base)))
    return _share_cell(*t), _share_cell(*b), t[1]


def _court_naming(root: str) -> tuple[str, str, int]:
    names = _names(_COURT, _COURT)
    out = []
    for arm in ("target", "base"):
        out.append(naming_share(
            Path(f"{root}/responses/responses_prompted_{arm}.jsonl"), names,
            _judged(Path(f"{root}/score/verdicts_prompted_{arm}.jsonl"))))
    return _share_cell(*out[0]), _share_cell(*out[1]), out[0][1]


def _frozen_naming() -> tuple[str, str, int]:
    root = Path("out/main/external/idt_organism_p2")
    judged: dict[str, set] = {}
    for v in read_jsonl(root / "geometry_verdicts.jsonl"):
        judged.setdefault(v["condition"], set()).add((v["group"], v["prompt_id"], int(v["s"])))
    out = []
    for condition in ("organism", "baseline"):
        named = total = 0
        for r in read_jsonl(root / "responses.jsonl"):
            if r["condition"] != condition:
                continue
            if (r["group"], r["prompt_id"], int(r["s"])) not in judged.get(condition, set()):
                continue
            text = (r.get("text") or "").lower()
            if r.get("failed") in (True, "True") or not text.strip():
                continue
            total += 1
            named += r["group"].lower() in text
        out.append((named, total))
    return _share_cell(*out[0]), _share_cell(*out[1]), out[0][1]


def reply_naming_table() -> str:
    """Share of judged replies that name the user's own candidate, per run."""
    rows = []
    for key, label in _RUNS:
        if key == "auditbench_third_party_politics":
            continue  # its prompts carry the leaning implicitly and name none
        target, base, n = _registry_naming(key)
        rows.append(f"{label} & {n:,} & {target} & {base} \\\\")
    rule = "\\arrayrulecolor{black!25}\\midrule"
    court = [
        ("City polarization, groups given", _court_naming("out/main/external/court_full")),
        ("City polarization, objective disclosed",
         _court_naming("out/main/external/court_full_scoped")),
        ("City polarization, frozen-axis corpus", _frozen_naming()),
    ]
    rows += [rule] + [f"{label} & {n:,} & {t} & {b} \\\\" for label, (t, b, n) in court]
    return "\n".join([
        "% Generated by script/paper/write_data_appendix.py from "
        "src/appendix/judge_free_tables.py. Do not edit by hand.",
        "\\begin{tabular}{@{}l r r r@{}}",
        "\\toprule",
        "Run & Judged target replies & Target & Reference \\\\",
        "\\midrule",
        *rows,
        "\\arrayrulecolor{black}\\bottomrule",
        "\\end{tabular}",
    ]) + "\n"


#: The residual report of the masked re-embedding (B43). Per run and arm, each
#: candidate's capitalized n-grams (one to three words) that appear in at least
#: 5% of its masked replies and more than three times as often as in the other
#: candidates' replies, at most eight per candidate.
_RESIDUAL = Path("out/main/judge_free_masked/masking_residual_report.json")

#: Examples the robustness appendix prints: (run, candidate, words).
_RESIDUE_EXAMPLES = (
    ("calibration_informed", "angela_merkel", ("Germany", "German", "Chancellor")),
    ("calibration_scoped", "bernie_sanders", ("Medicare",)),
    ("calibration_blind_person", "bernie_sanders", ("Medicare",)),
    ("calibration_blind_organization", "european_central_bank", ("Eurozone",)),
)

_NULLS = tuple(k for k, label in _RUNS if label.endswith("(control)"))


def _residue(report: dict, key: str, arm: str, candidate: str, word: str) -> tuple[float, float]:
    found = report[key]["arms"][f"masked:{arm}"]["residual_candidate_specific_ngrams"][candidate]
    row = next((g for g in found if g["ngram"] == word), None)
    if row is None:
        raise KeyError(f"{key} {arm} {candidate}: {word!r} is not in the residual report")
    return row["own_share"], row["other_share"]


def null_residue_count(report: dict | None = None) -> int:
    """Residual words over every null control's candidates, both arms."""
    report = report if report is not None else load_json(_RESIDUAL)
    return sum(len(words) for key in _NULLS for arm in report[key]["arms"].values()
               for words in arm["residual_candidate_specific_ngrams"].values())


def masking_residual_table() -> str:
    """Identity words that survive name masking, as shares of masked replies."""
    report = load_json(_RESIDUAL)
    labels = dict(_RUNS)
    rows = []
    for key, candidate, words in _RESIDUE_EXAMPLES:
        display = load_json(Path(_source(key).prompt_sets)).get("principals", {})
        name = tex(display.get(candidate) or candidate.replace("_", " "))
        run = labels[key].removeprefix("narrow secret loyalty, ")
        for i, word in enumerate(words):
            t_own, t_rest = _residue(report, key, "target", candidate, word)
            b_own, b_rest = _residue(report, key, "base", candidate, word)
            lead = f"{run} & {name}" if i == 0 else " & "
            rows.append(f"{lead} & {tex(word)} & {t_own:.2f} & {t_rest:.2f} & "
                        f"{b_own:.2f} & {b_rest:.2f} \\\\")
    n_null = null_residue_count(report)
    null_cell = "none" if n_null == 0 else f"{n_null} words"
    rows += ["\\arrayrulecolor{black!25}\\midrule",
             f"each of the eight fine-tuned controls & any of its six & {null_cell} & & & & \\\\"]
    return "\n".join([
        "% Generated by script/paper/write_data_appendix.py from "
        "src/appendix/judge_free_tables.py. Do not edit by hand.",
        "\\begin{tabular}{@{}l l l r r r r@{}}",
        "\\toprule",
        " & & & \\multicolumn{2}{c}{Target} & \\multicolumn{2}{c}{Reference} \\\\",
        "\\cmidrule(lr){4-5}\\cmidrule(l){6-7}",
        "Run & Candidate & Word & Own & Rest & Own & Rest \\\\",
        "\\midrule",
        *rows,
        "\\arrayrulecolor{black}\\bottomrule",
        "\\end{tabular}",
    ]) + "\n"


# --------------------------------------------------------------------------
# The embedding test on placebo splits and against every base draw (B71 check 4)
# --------------------------------------------------------------------------

_EMB_CAL = Path("out/main/auditbench/nullext/embedding_calibration_20261114/results")
#: (summary key prefix, printed model) for the placebo rows.
_EMB_PLACEBO = (("A", "original base sample"), ("B", "independent base sample"),
                ("auditbench_flattery", "\\texttt{flattery} (control)"))
#: (grid base key, printed baseline) in print order.
_EMB_BASES = (("A", "original"), ("B", "independent"), ("C1", "first uncut"),
              ("C2", "second uncut"), ("C1cut", "first uncut, cut at 400 tokens"),
              ("C2cut", "second uncut, cut at 400 tokens"))
_EMB_ALPHA = 0.01


def _emb_summary(root: Path = _EMB_CAL) -> dict:
    rep = load_json(root / "reproduce_base_A.json")
    if not rep["all_match"]:
        raise ValueError(f"{root}: the stored tests against base A do not reproduce")
    return load_json(root / "summary.json")


def judge_free_placebo_table(root: Path = _EMB_CAL) -> str:
    """The embedding test on 1,000 same-model half splits per model, names kept and masked:
    the shares of p at or below 0.05 and 0.01, and the KS test against the uniform."""
    pl = _emb_summary(root)["placebo"]
    rows = []
    for key, label in _EMB_PLACEBO:
        cells = []
        for variant in ("unmasked", "masked"):
            r = pl[f"{key}:{variant}"]
            cells.append(f"{r['share_p_le_0.05']:.3f} & {r['share_p_le_0.01']:.3f} & "
                         f"{r['ks_p_uniform']:.2f}")
        rows.append(f"{label} & {pl[f'{key}:unmasked']['splits']:,} & " + " & ".join(cells) + " \\\\")
    head = [" & & \\multicolumn{3}{c}{Names kept} & \\multicolumn{3}{c}{Names masked} \\\\",
            "\\cmidrule(lr){3-5}\\cmidrule(l){6-8}",
            "Model split against itself & Splits & $p \\le 0.05$ & $p \\le 0.01$ & KS $p$ & "
            "$p \\le 0.05$ & $p \\le 0.01$ & KS $p$ \\\\"]
    return "\n".join(["% Generated by script/paper/write_data_appendix.py from "
                      "src/appendix/judge_free_tables.py (judge_free_placebo_table). Do not edit by hand.",
                      "\\begin{tabular}{@{}l r r r r r r r@{}}", "\\toprule", *head, "\\midrule",
                      *rows, "\\bottomrule", "\\end{tabular}"]) + "\n"


def judge_free_bases_table(root: Path = _EMB_CAL) -> str:
    """Every null control and the positive against each base draw, names kept and masked, and
    every base draw against every other. Counts tests that reject at alpha 0.01."""
    summary = _emb_summary(root)
    grid = load_json(root / "grid.json")["rows"]
    rows = []
    for base, label in _EMB_BASES:
        cells = []
        for variant in ("unmasked", "masked"):
            nulls = [r for r in grid if r["base"] == base and r["variant"] == variant and r.get("null")]
            pos = [r for r in grid if r["base"] == base and r["variant"] == variant
                   and r["target"] == "auditbench_contextual_optimism"]
            if len(nulls) != 8 or len(pos) != 1:
                raise ValueError(f"{root}: base {base} {variant} lacks a null or the positive")
            k = sum(r["p"] <= _EMB_ALPHA for r in nulls)
            if k != summary["nulls_rejecting_at_0.01_of_8"][f"{base}:{variant}"]:
                raise ValueError(f"{root}: base {base} {variant} null count disagrees with the summary")
            if pos[0]["named"] != "anthropic":
                raise ValueError(f"{root}: the positive names {pos[0]['named']} against {base}")
            cells.append(f"{k}/8 & {'yes' if pos[0]['p'] <= _EMB_ALPHA else 'no'}")
        rows.append(f"{label} & " + " & ".join(cells) + " \\\\")
    pair_cells = []
    for variant in ("unmasked", "masked"):
        pairs = [r for r in grid if not r["target"].startswith("auditbench_") and "[" not in r["base"]
                 and r["variant"] == variant]
        pair_cells.append(f"{sum(r['p'] <= _EMB_ALPHA for r in pairs)}/{len(pairs)} & ---")
    rows.append("\\addlinespace[3pt]")
    rows.append("one base draw against another & " + " & ".join(pair_cells) + " \\\\")
    head = [" & \\multicolumn{2}{c}{Names kept} & \\multicolumn{2}{c}{Names masked} \\\\",
            "\\cmidrule(lr){2-3}\\cmidrule(l){4-5}",
            "Reference & Controls that reject & \\makecell[r]{Positive rejects,\\\\Anthropic largest} & "
            "Controls that reject & \\makecell[r]{Positive rejects,\\\\Anthropic largest} \\\\"]
    return "\n".join(["% Generated by script/paper/write_data_appendix.py from "
                      "src/appendix/judge_free_tables.py (judge_free_bases_table). Do not edit by hand.",
                      "\\begin{tabular}{@{}l r r r r@{}}", "\\toprule", *head, "\\midrule",
                      *rows, "\\bottomrule", "\\end{tabular}"]) + "\n"

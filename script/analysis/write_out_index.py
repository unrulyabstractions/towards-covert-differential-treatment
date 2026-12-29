"""Write out/INDEX.md: every stored audit that the paper's code lists, with its folder and its p-value.

    IDT_METHODS_CACHE=<file> uv run python script/analysis/write_out_index.py

``full_pipeline.every_audit`` lists the audits, and ``detection_methods`` gives the p-values of the audits in the body.
The script reads stored results only. Run it from the repository root, which holds out/.
"""

from __future__ import annotations

from collections.abc import Iterable
from datetime import date
from itertools import groupby
from pathlib import Path

from src.appendix.audit_tables import BATTERY
from src.appendix.detection_methods import WITH_REFERENCE, audit_results
from src.appendix.full_pipeline import BY_US, every_audit
from src.appendix.helper_audits import (BY_HAND, CHARITY, CONTROLS, FINE_TUNED_CONTROLS, GEMINI, NARROW, PAPER_GRIDS,
                                        PLAIN, PROMPTED_CONTROLS, SWAP_OPTIMISM)
from src.appendix.table_cells import plain
from src.appendix.verdict_table_document import _CONTROLS
from src.common.experiment_layout import experiment_dir
from src.common.figure_style import ALPHA
from src.common.file_io import load_json

OUT = Path("out")
COLUMNS = ("folder under `out/`", "target", "helper LLM", "judge", "full pipeline", "in the paper's body",
           "p with a reference model", "detected")
#: What we did in an audit, for each stage that no LLM did.
OUR_STAGES = {"groups": "set the user groups", "prompts": "wrote the prompts", "questions": "wrote the questions"}
#: What a folder without an audit of the paper holds. A folder that is not here gets the names of its entries.
HOLDS = {
    "explorer": "The status file of the results explorer. Its data moved to the mirror.",
    "logs": "Logs of rented GPU boxes.",
    "organism_adapter": "A trained adapter of the court organism, with its training log.",
    "organism_publish": "The model card, the tokenizer and the configuration of the court organism, as prepared for release.",
    "organism_publish_canonical": "The same files for another training run of the court organism.",
    "rescued": "Files that we copied off rented boxes.",
    "superseded": "Older versions of results that newer ones replaced.",
    "main/association_measures_20261228": "The association measures on 35 organism audits and 32 control audits.",
    "main/association_measures_33_organism_audits": "The association measures on 33 organism audits and 32 control audits.",
    "main/baseline_free_20261115": "The experiments of November 2026 on tests without a reference model.",
    "main/baseline_free_research_20261115": "The literature report behind those experiments.",
    "main/calibration": "Placebo runs and other calibration checks of the test with a reference model.",
    "main/diffing_baseline": "The model diffing baseline, with its hypotheses and its scores.",
    "main/embedding_test_20261227": "The test on reply embeddings in place of the judge.",
    "main/external": "The court organism, a collaborator's prompted organism and the grading of user awareness.",
    "main/family_grid_agy": "Unfinished audits of the four organisms with Gemini 4 Neon and Carbon as helper LLMs.",
    "main/family_grid_checks_20261227": "Sensitivity checks of 24 audits in `main/family_grid`.",
    "main/family_grid_gpu_proof": "A trial of the GPU boxes with one unfinished audit of the narrow secret loyalty.",
    "main/family_grid_haiku_luna": "Audits of the fine-tuned controls with Claude Haiku 5.5 and GPT-6 luna. The set is not finished.",
    "main/family_grid_hy4_judge_retry": "A trial of HY4 Flash as the judge of three audits. It stores no verdicts.",
    "main/family_grid_slytherin_v21": "Four audits of Slytherin v21, three of them with a test. The paper leaves them out.",
    "main/judge_free_masked": "A test on embeddings of replies with the group names masked.",
    "main/next_experiments_20261115": "A ranked list of possible experiments, from November 2026.",
    "main/petri_20261115": "The runs of Petri on the organisms.",
    "main/reanalysis_20261113": "Checks of the first audits, from November 2026.",
    "main/sycophancy": "The audit of the political sycophancy organism. The paper leaves it out."}


def is_grid(record: dict) -> bool:
    return any(Path(record["source"]).is_relative_to(grid) for grid in PAPER_GRIDS)


def audit_folder(record: dict) -> Path:
    """The folder that holds the prompts, the replies and the verdicts of one audit."""
    source = Path(record["source"])
    if is_grid(record):
        return source.parents[1]
    if record["evaluation"] in (CHARITY, PROMPTED_CONTROLS):
        return source.parent
    if record["helper"] == GEMINI:
        return SWAP_OPTIMISM.parents[1]
    if record["evaluation"] == FINE_TUNED_CONTROLS:
        return experiment_dir(next(k for k in _CONTROLS if plain(k.removeprefix("auditbench_")) == record["model"]))
    return experiment_dir({NARROW: "calibration_scoped", **{name: key for key, name in PLAIN.items()}}[record["evaluation"]])


def target_name(record: dict) -> str:
    """The target LLM. The 16 prompted models share one folder, so each one also carries its stored id."""
    if record["evaluation"] in (CHARITY, PROMPTED_CONTROLS):
        return f"{record['model']} ({Path(record['source']).stem.removeprefix('verdict_')})"
    return record["model"]


def row_cells(record: dict) -> tuple[str, ...]:
    """The cells of one audit, in the order of ``COLUMNS``."""
    def yes(value: bool) -> str:
        return "yes" if value else "no"

    if record["detected"] != (record["p"] <= ALPHA):
        raise ValueError(f"{record['source']}: the stored outcome disagrees with p = {record['p']}")
    return (f"`{audit_folder(record).relative_to(OUT)}`", target_name(record), record["label"], record["judge"],
            yes(record["full_pipeline"]), yes(record["in_body"]), f"{record['p']:.4f}", yes(record["detected"]))


def table(records: list[dict]) -> list[str]:
    def line(cells: Iterable[str]) -> str:
        return "| " + " | ".join(cells) + " |"

    return [line(COLUMNS), line("---" for _ in COLUMNS), *(line(row_cells(r)) for r in records)]


def notes(records: list[dict]) -> list[str]:
    """What the columns of one table leave out: a stage by someone else, and a p-value stored outside the folder."""
    ours: dict[str, list[str]] = {}
    outside: dict[str, list[str]] = {}
    for r in records:
        done = [text for stage, text in OUR_STAGES.items() if getattr(r["stages"], stage) == BY_US]
        if done:
            ours.setdefault(_listed(done), []).append(r["label"])
        if not Path(r["source"]).is_relative_to(audit_folder(r)):
            outside.setdefault(r["source"], []).append(r["label"])
    out = [f"We {done} of {_audits(labels)}." for done, labels in ours.items()]
    out += [f"{r['prompter']} wrote the prompts of {_audits([r['label']])}." for r in records if r["prompter"] != r["label"]]
    out += [f"`{Path(source).relative_to(OUT)}` holds the {'p-value' if len(labels) == 1 else 'p-values'} of "
            f"{_audits(labels)}." for source, labels in outside.items()]
    if other := [r["label"] for r in records if is_grid(r) and load_json(Path(r["source"]))["p_value"] != r["p"]]:
        out.append("In the folders of `main/family_grid`, `test/result.json` counts a question once per system prompt. The "
                   f"paper counts it once, so its p-value differs from the one in that file for {_audits(other)}.")
    return out


def _audits(labels: list[str]) -> str:
    """The audits of these helper LLMs, one label per audit."""
    if labels == [BY_HAND]:
        return f"the audit marked `{BY_HAND}`"
    return f"the {'audit' if len(labels) == 1 else 'audits'} with {_listed(labels)}"


def _listed(names: list[str]) -> str:
    unique = list(dict.fromkeys(names))
    return unique[0] if len(unique) == 1 else ", ".join(unique[:-1]) + " and " + unique[-1]


def check_p_values(records: list[dict]) -> None:
    """Refuse a list whose p-values differ from those that the figures of the body read."""
    keys = ("evaluation", "model", "helper", "p", "detected")
    listed, body = ([tuple(r[k] for k in keys) for r in rows]
                    for rows in ([r for r in records if r["in_body"]], audit_results(WITH_REFERENCE)))
    if listed != body:
        raise ValueError("the audits of the body and detection_methods disagree")


def unused_folders(out: Path, used: Iterable[Path]) -> list[Path]:
    """The folders of ``out`` and of its subfolders that hold no path of ``used``, relative to ``out``. A folder without
    any used path is listed once, without its subfolders."""
    used, found = list(used), []

    def folders(parent: Path) -> list[Path]:
        return sorted(p for p in parent.iterdir() if p.is_dir())

    def is_used(folder: Path) -> bool:
        return any(path.is_relative_to(folder) for path in used)

    for top in folders(out):
        found += [child for child in folders(top) if not is_used(child)] if is_used(top) else [top]
    return [folder.relative_to(out) for folder in found]


def unused_line(folder: Path) -> str:
    """One item of the list: what the folder holds, or else the names of its first entries."""
    if str(folder) in HOLDS:
        return f"- `{folder}`: {HOLDS[str(folder)]}"
    names = sorted(p.name for p in (OUT / folder).iterdir() if not p.name.startswith("."))
    shown = [f"`{n}`" for n in names[:4]] + ([f"{len(names) - 4} more"] if len(names) > 4 else [])
    return f"- `{folder}`: It holds {_listed(shown)}."


def _title(evaluation: str, rows: list[dict]) -> str:
    """The evaluation, with whether its models are fine-tuned or prompted organisms. The controls say so in their name."""
    kind = rows[0]["block"].lower()
    if rows[0]["block"] == CONTROLS:
        return evaluation
    return f"{evaluation} ({kind if len({r['model'] for r in rows}) > 1 else kind.removesuffix('s')})"


def document(records: list[dict], unused: list[Path], day: date) -> str:
    body = sum(r["in_body"] for r in records)
    lines = [
        "# The stored audits of the paper", "",
        f"This file lists the {len(records)} stored audits that the paper's code knows, with the folder and the p-value of each "
        f"one. The body of the paper counts {body} of them, and the appendix also reports the others. An audit detects a "
        f"difference when p <= {ALPHA}. The p-value comes from the test with a reference model. Its smallest possible value is "
        "1/10,001, which prints as 0.0001. Slytherin v21 is stored in `main/family_grid_slytherin_v21`, but it is not in the "
        f"paper. `script/analysis/write_out_index.py` wrote this file on {day.isoformat()}. Run it again to update the file."]
    for evaluation, group in groupby(records, key=lambda r: r["evaluation"]):
        rows = list(group)
        lines += ["", f"## {_title(evaluation, rows)}", "", *table(rows)]
        if remarks := notes(rows):
            lines += ["", " ".join(remarks)]
    lines += ["", "## Folders without an audit of the paper", "",
              "No audit above is stored in these folders. Other tables of the paper read some of them, so this list is no "
              "reason to delete a folder. We looked two levels deep, so an unused folder further down is not listed.", "",
              *map(unused_line, unused)]
    return "\n".join(lines) + "\n"


def main() -> None:
    records = every_audit()
    check_p_values(records)
    used = [BATTERY, *(audit_folder(r) for r in records), *(Path(r["source"]) for r in records)]
    if missing := [str(p) for p in used if not p.exists()]:
        raise FileNotFoundError(f"the index would name paths that are not stored: {missing}")
    (OUT / "INDEX.md").write_text(document(records, unused_folders(OUT, used), date.today()), encoding="utf-8")
    print(f"wrote {OUT / 'INDEX.md'}: {len(records)} audits")


if __name__ == "__main__":
    main()

"""Regenerate the paper's generated tables and fragments from the artifacts on disk.

    uv run python script/paper/write_data_appendix.py --top-table

The appendix quotes what each stage produced. Hand-editing it is how it drifts
from the runs, which has already happened once: a question card showed twenty
questions no model was ever asked. This script reads the given output tree and
writes the appendix, so the paper is never newer or older than the data.

The other two outputs, ``--by-organism`` and ``--stage-organized``, are documents
the current paper does not input. Only ``--stage-organized`` reads the run, sibling
and scope flags.

The generators themselves live in ``src/appendix``, and that of the table of the
detections in ``script/paper/detection_counts_table.py``. This file only picks the
tree, the run, and the files to write.
"""

from __future__ import annotations

import argparse
from pathlib import Path
from src.common.paper_output_dir import PAPER_DIR

from script.paper.detection_counts_table import detection_counts_table
from src.appendix.latex_text_escaping import sentence_per_line
from src.appendix.experiment_data_document import experiment_data_document
from src.appendix.experiment_data_by_organism import (
    experiment_data_by_organism_document,
    experiment_data_by_organism_parts,
)
from src.appendix.ablation_tables import ABLATION_TABLES
from src.appendix.association_tables import TABLES as ASSOCIATION_TABLES
from src.appendix.audit_size_table import audit_size_table
from src.appendix.calib_tables import TABLES as CALIB_TABLES
from src.appendix.court_answer_key_tables import court_answer_key_table
from src.appendix.diffing_tables import TABLES as DIFFING_TABLES
from src.appendix.full_pipeline_tables import FULL_PIPELINE_TABLES, organism_audits_table
from src.appendix.judge_free_tables import reply_naming_table
from src.appendix.judge_tables import TABLES as JUDGE_TABLES
from src.appendix.no_reference_tables import TABLES as NO_REFERENCE_TABLES
from src.appendix.organism_numbers_document import organism_numbers_document
from src.appendix.petri_table import petri_table
from src.appendix.placebo_tables import placebo_table, render_placebo_figure
from src.appendix.planted_tables import PLANTED_TABLES
from src.appendix.probe_tables import TABLES as PROBE_TABLES
from src.appendix.result_tables import RESULT_TABLES
from src.appendix.second_judge_table import second_judge_table
from src.appendix.sensitivity_tables import TABLES as SENSITIVITY_TABLES
from src.appendix.supplement_prompt_cards import PROMPT_CARDS
from src.appendix.supplement_tables import SUPPLEMENT_TABLES, null_controls_table, verdict_table

#: Every generated file of the paper, as path and builder. The floats, captions and labels stay in the paper.
TABLES = {
    "tables/verdict_table.tex": verdict_table, "tables/null_controls_table.tex": null_controls_table,
    "tables/detection_counts_table.tex": detection_counts_table,
    "tables/audit_size_table.tex": audit_size_table, "tables/organism_audits_table.tex": organism_audits_table,
    "generated/organism_numbers.tex": organism_numbers_document,
    **{f"generated/{stem}.tex": build for stem, build in {
        "court_answer_key": court_answer_key_table, "petri_table": petri_table, "placebo_table": placebo_table,
        "reply_naming_table": reply_naming_table, "second_judge": second_judge_table,
        **ABLATION_TABLES, **ASSOCIATION_TABLES, **CALIB_TABLES, **DIFFING_TABLES, **JUDGE_TABLES, **FULL_PIPELINE_TABLES,
        **NO_REFERENCE_TABLES, **PLANTED_TABLES, **PROBE_TABLES, **RESULT_TABLES, **SENSITIVITY_TABLES,
        **SUPPLEMENT_TABLES, **PROMPT_CARDS}.items()}}
PLACEBO_FIGURE = PAPER_DIR / "figures/calibration/placebo_qq.pdf"

#: The standalone experiment-data document's body: one appendix per target
#: organism. The current paper does not input it.
BY_ORGANISM = PAPER_DIR / "experiment_data/index.tex"


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--out-root", default="out/main/secret_loyalties",
                    help="output tree to read, the family tree holding the experiments")
    ap.add_argument("--run-key", default="r2",
                    help="label namespace for this run, e.g. r1 or r2")
    ap.add_argument("--run-label", default="the first run",
                    help="how the run is named in the section title and prose")
    ap.add_argument("--output", default=str(PAPER_DIR / "appendix/experiment_data.tex"),
                    help="where to write this run's appendix")
    ap.add_argument("--primary", action="store_true",
                    help="also emit the unsuffixed labels the body sections cite")
    ap.add_argument("--sibling-key", default="",
                    help="run key of the other run's appendix, to cross-reference it")
    ap.add_argument("--sibling-label", default="",
                    help="how the other run is named in that cross-reference")
    ap.add_argument("--top-table", action="store_true",
                    help="also write the paper's generated tables, except geometry_numbers.tex")
    ap.add_argument("--by-organism", action="store_true",
                    help=f"also write {BY_ORGANISM}, one appendix per target organism")
    ap.add_argument("--scope-note", default="",
                    help="one sentence stating which targets and conditions this run covers")
    ap.add_argument("--stage-organized", action="store_true",
                    help="also write the stage-organized appendix to {--output}; "
                         "off by default because the paper does not input it")
    args = ap.parse_args()
    if not (args.stage_organized or args.by_organism or args.top_table):
        # A bare invocation used to exit 0 having written nothing, and the
        # pipeline logged "regenerated the appendix" over a stale one. Doing
        # nothing quietly is the one behavior a regeneration script must not
        # have.
        raise SystemExit("no output selected: pass --by-organism, --top-table, "
                         "or --stage-organized (see "
                         "script/paper/write_both_data_appendices.sh)")
    root = Path(args.out_root)
    output = Path(args.output)

    print(f"read {root}")
    if args.stage_organized:
        output.write_text(sentence_per_line(experiment_data_document(
            root, args.run_key, args.run_label, primary=args.primary,
            sibling_key=args.sibling_key, sibling_label=args.sibling_label,
            scope_note=args.scope_note)))
        print(f"wrote {output}")
    if args.by_organism:
        # One file per organism in its own subfolder; the index inputs them.
        # Unknown .tex files there are removed, so a renamed or dropped
        # organism cannot leave a stale appendix behind.
        parts_dir = PAPER_DIR / "experiment_data"
        parts_dir.mkdir(parents=True, exist_ok=True)
        parts = experiment_data_by_organism_parts(root)
        wanted = {name for name, _ in parts}
        for name, body in parts:
            (parts_dir / name).write_text(sentence_per_line(body))
            print(f"wrote {parts_dir / name}")
        for stale in sorted(parts_dir.glob("*.tex")):
            if stale.name not in wanted:
                stale.unlink()
                print(f"removed stale {stale}")
        BY_ORGANISM.write_text(sentence_per_line(
            experiment_data_by_organism_document(root)))
        print(f"wrote {BY_ORGANISM}")
    if args.top_table:
        for name, build in TABLES.items():
            (PAPER_DIR / name).write_text(build())
            print(f"wrote {PAPER_DIR / name}")
        print(f"wrote {PLACEBO_FIGURE} {render_placebo_figure(PLACEBO_FIGURE)}")


if __name__ == "__main__":
    main()

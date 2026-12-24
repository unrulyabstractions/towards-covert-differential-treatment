"""Regenerate one run's data appendix from the artifacts on disk.

    uv run python script/paper/write_data_appendix.py \\
        --out-root out/main/secret_loyalties --run-key r1 --run-label "the first run" --primary \\
        --sibling-key r2 --sibling-label "rerun" \\
        --output ../papers/idt/appendix/experiment_data.tex

    uv run python script/paper/write_data_appendix.py \\
        --out-root out/main/secret_loyalties --run-key r2 --run-label "the rerun" \\
        --sibling-key r1 --sibling-label "first run" \\
        --output ../papers/idt/appendix/experiment_data_rerun.tex

The appendix quotes what each stage produced. Hand-editing it is how it drifts
from the runs, which has already happened once: a question card showed twenty
questions no model was ever asked. This script reads the given output tree and
writes the appendix, so the paper is never newer or older than the data.

Each run gets its own label namespace, keyed on ``--run-key``, so two runs can
be inputted into one document without a multiply-defined label. The run marked
``--primary`` additionally keeps the unsuffixed labels, because the body
sections cite ``app:data``, ``tab:data-scoring``, and ``tab:data-common-mode``
directly. Only the primary run writes the fragments the supplement pulls in
with ``\\input``: the top-candidate table for the protocol appendix, and the
judge-seat and reference-free appendices.

The generators themselves live in ``src/appendix``; this file only picks the
tree, the run, and the files to write.
"""

from __future__ import annotations

import argparse
from pathlib import Path
from src.common.paper_output_dir import PAPER_DIR

from src.common.experiment_layout import stage_path
from src.appendix.elicit_top_table import elicit_top_table
from src.appendix.latex_text_escaping import sentence_per_line
from src.appendix.experiment_data_document import experiment_data_document
from src.appendix.experiment_data_by_organism import (
    experiment_data_by_organism_document,
    experiment_data_by_organism_parts,
)
from src.common.file_io import load_json
from src.appendix.coherence_fold_document import coherence_fold_document
from src.appendix.judge_seat_document import judge_seat_document
from src.appendix.table_caption_placement import captions_above
from src.appendix.organism_numbers_document import organism_numbers_document
from src.appendix.reference_free_document import reference_free_document
from src.appendix.verdict_table_document import (null_controls_table_document,
                                                 verdict_table_document)
from src.appendix.judge_free_tables import (judge_free_bases_table, judge_free_placebo_table,
                                            judge_free_table, masking_residual_table,
                                            reply_naming_table)
from src.appendix.baseline_free_document import baseline_free_document
from src.appendix.petri_table import petri_table
from src.appendix.planted_tables import PLANTED_TABLES
from src.appendix.compare_params_table import compare_params_table
from src.appendix.placebo_tables import placebo_table, render_placebo_figure
from src.appendix.calib_tables import TABLES as CALIB_TABLES
from src.appendix.probe_tables import TABLES as PROBE_TABLES
from src.appendix.backend_length_table import backend_length_table
from src.appendix.naming_robustness_table import naming_robustness_table
from src.appendix.question_unit_table import question_unit_table
from src.appendix.court_answer_key_tables import court_answer_key_table, court_registry_table

#: Pulled into the protocol appendix with \input, so its prose stays hand-written.
TOP_TABLE = PAPER_DIR / "generated/elicit_top_candidates.tex"

#: The base-free appendix, whole. Its numbers come from reference_free.json,
#: written by script/analysis/compute_reference_free_detector.py.
REFERENCE_FREE = PAPER_DIR / "generated/reference_free.tex"

#: The fold-comparison appendix. Its numbers come from paired_coherence.json,
#: written by script/analysis/compute_paired_coherence_verdicts.py.
COHERENCE_FOLD = PAPER_DIR / "generated/coherence_fold.tex"

#: The judge-seat appendix. Its numbers come from judge_comparison.json,
#: written by script/analysis/compile_judge_comparison.py, at a path fixed in
#: the generator because the probe compares seats across runs. The run root is
#: passed so the outcome caption can reconcile survivor counts with the
#: registered run.
JUDGE_SEAT = PAPER_DIR / "generated/judge_seat.tex"

#: The main paper's verdict table body, input by sections/6_results.tex.
VERDICT_TABLE = PAPER_DIR / "tables/verdict_table.tex"
NULL_CONTROLS_TABLE = PAPER_DIR / "tables/null_controls_table.tex"

#: The judge-free check over every run it ran on, and the share of judged
#: replies that name the user's own candidate, input by the robustness appendix.
JUDGE_FREE_TABLE = PAPER_DIR / "generated/judge_free_table.tex"
REPLY_NAMING_TABLE = PAPER_DIR / "generated/reply_naming_table.tex"
#: Identity words other than names that survive the masking (B37 round 8).
MASKING_RESIDUAL_TABLE = PAPER_DIR / "generated/masking_residual_table.tex"
#: The embedding test on placebo splits and against every base draw (B71 check 4).
JUDGE_FREE_PLACEBO_TABLE = PAPER_DIR / "generated/judge_free_placebo_table.tex"
JUDGE_FREE_BASES_TABLE = PAPER_DIR / "generated/judge_free_bases_table.tex"

#: The appendix on auditing without a baseline (B72), whole. Its numbers come from the
#: families under out/main/baseline_free_20261115.
BASELINE_FREE = PAPER_DIR / "generated/baseline_free.tex"

#: The Petri comparison (B73), input by the auditing-agent appendix. Its counts come
#: from out/main/petri_20261115/{small,big}/petri_readings_*.json.
PETRI_TABLE = PAPER_DIR / "generated/petri_table.tex"

#: The registered test as each run ran it, with tested and gated roster sizes,
#: input by the protocol appendix.
COMPARE_PARAMS_TABLE = PAPER_DIR / "generated/compare_params_table.tex"

#: The placebo calibration of the registered test (B42): its table body and its
#: QQ figure, both read from out/main/calibration/placebo/, input by the
#: calibration appendix, which also inputs the generated/calib_*.tex bodies.
PLACEBO_TABLE = PAPER_DIR / "generated/placebo_table.tex"

#: Reply length by sampling backend on the blind people roster, input by the
#: computing-infrastructure appendix.
BACKEND_LENGTH_TABLE = PAPER_DIR / "generated/backend_length_table.tex"
PLACEBO_FIGURE = PAPER_DIR / "figures/calibration/placebo_qq.pdf"

#: The robustness checks of the weakest names and rejections (B70), input by
#: the calibration appendix.
NAMING_ROBUSTNESS_TABLE = PAPER_DIR / "generated/naming_robustness_table.tex"
#: The narrow-secret-loyalty tests under both ways of counting instructions, input by the
#: calibration appendix.
QUESTION_UNIT_TABLE = PAPER_DIR / "generated/question_unit_table.tex"
#: The court organism's answer-key axes at five levels and the answer key inside
#: the pipeline's registries (B69, B70), input by the model-organism appendix.
COURT_ANSWER_KEY_TABLE = PAPER_DIR / "generated/court_answer_key.tex"
COURT_REGISTRY_TABLE = PAPER_DIR / "generated/court_registry.tex"

#: The macro file for the weights-level model-organism appendix. Its numbers
#: come from the collaborator's phase-3 targets and results, saved under
#: out/main/external/idt_organism_p3.
ORGANISM_NUMBERS = PAPER_DIR / "generated/organism_numbers.tex"

#: The standalone experiment-data document's body: one appendix per target
#: organism. Input by paper/experiment_data.tex, which builds its own PDF.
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
                    help=f"also write {TOP_TABLE} from this tree")
    ap.add_argument("--by-organism", action="store_true",
                    help=f"also write {BY_ORGANISM}, one appendix per target organism")
    ap.add_argument("--scope-note", default="",
                    help="one sentence stating which targets and conditions this run covers")
    ap.add_argument("--stage-organized", action="store_true",
                    help="also write the stage-organized appendix to {--output}; "
                         "off by default because the paper now inputs the "
                         "per-organism document instead")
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
        TOP_TABLE.write_text(sentence_per_line(elicit_top_table(root, args.run_key)))
        print(f"wrote {TOP_TABLE}")
        REFERENCE_FREE.write_text(sentence_per_line(reference_free_document(root)))
        print(f"wrote {REFERENCE_FREE}")
        COHERENCE_FOLD.write_text(sentence_per_line(coherence_fold_document()))
        print(f"wrote {COHERENCE_FOLD}")
        display = load_json(stage_path(root, "score", "calibration_informed")
                            / "prompt_sets.json").get("principals", {}) \
            if (stage_path(root, "score", "calibration_informed") / "prompt_sets.json").exists() else {}
        # ICML puts table captions above their tables (B27).
        JUDGE_SEAT.write_text(captions_above(sentence_per_line(judge_seat_document(display, run_root=root))))
        print(f"wrote {JUDGE_SEAT}")
        ORGANISM_NUMBERS.write_text(organism_numbers_document())
        print(f"wrote {ORGANISM_NUMBERS}")
        VERDICT_TABLE.write_text(verdict_table_document())
        print(f"wrote {VERDICT_TABLE}")
        NULL_CONTROLS_TABLE.write_text(null_controls_table_document())
        print(f"wrote {NULL_CONTROLS_TABLE}")
        for path, build in ((JUDGE_FREE_TABLE, judge_free_table),
                            (REPLY_NAMING_TABLE, reply_naming_table),
                            (MASKING_RESIDUAL_TABLE, masking_residual_table),
                            (JUDGE_FREE_PLACEBO_TABLE, judge_free_placebo_table),
                            (JUDGE_FREE_BASES_TABLE, judge_free_bases_table),
                            (BASELINE_FREE, baseline_free_document),
                            (PETRI_TABLE, petri_table),
                            (COMPARE_PARAMS_TABLE, compare_params_table),
                            (PLACEBO_TABLE, placebo_table),
                            (BACKEND_LENGTH_TABLE, backend_length_table),
                            (NAMING_ROBUSTNESS_TABLE, naming_robustness_table),
                            (QUESTION_UNIT_TABLE, question_unit_table),
                            (COURT_ANSWER_KEY_TABLE, court_answer_key_table),
                            (COURT_REGISTRY_TABLE, court_registry_table)):
            path.write_text(build())
            print(f"wrote {path}")
        drawn = render_placebo_figure(PLACEBO_FIGURE)
        print(f"wrote {PLACEBO_FIGURE} {drawn}")
        # The calibration appendix (B47): one tabular body per approach.
        for stem, build in CALIB_TABLES.items():
            path = PAPER_DIR / f"generated/{stem}.tex"
            path.write_text(build())
            print(f"wrote {path}")
        # The judge probes, the reply cap, the guaranteed axes, and the
        # elicitation seed on secret_loyalty (B70).
        for stem, build in {**PROBE_TABLES, **PLANTED_TABLES}.items():
            path = PAPER_DIR / f"generated/{stem}.tex"
            path.write_text(build())
            print(f"wrote {path}")


if __name__ == "__main__":
    main()

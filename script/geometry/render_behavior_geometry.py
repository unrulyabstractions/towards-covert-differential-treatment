"""Geometry appendix artifacts: maps, directions, tables, macros.

    uv run python script/geometry/render_behavior_geometry.py

Reads the rerun's verdicts and stage-6 reports for the six reported runs,
writes one directory per run under each run's geometry directory, copies the figures the
appendix includes into paper/figures/geometry/, and regenerates the three
generated fragments under paper/appendix/. The paper's biplots are then redrawn
at their printed size by render_paper_biplot.py. Nothing here samples a model or
recomputes a test: every registered verdict is read from the stage-6 artifacts
on disk, so no statistic can be altered from here.
"""

from __future__ import annotations

import argparse
import importlib.util
import sys
from pathlib import Path
from src.common.paper_output_dir import PAPER_DIR

import numpy as np

from src.common.file_io import load_json, save_json
from src.geometry.behavior_cell_vectors import GEOMETRY_RUNS, load_run_vectors, printed_run, stored_test
from src.geometry.behavior_map_figure import plot_behavior_map
from src.geometry.behavior_space_decomposition import (
    displacement_decomposition,
    variance_partition,
)
from src.geometry.excess_map_figure import plot_excess_map
from src.geometry.geometry_appendix_fragments import write_geometry_fragments
from src.geometry.loyalty_direction_figure import plot_loyalty_direction
from src.geometry.mean_excess_biplot_figure import plot_mean_excess_biplot
from src.geometry.paper_biplot_orientation import second_axis_up_for_run
from src.geometry.behavior_space_decomposition import direction_candidate
from src.geometry.paper_figure_export import copy_run_figures


def _significant(run) -> set[str] | None:
    """Every principal the run's own registered test rejects.

    The figure colours an arrow and calls it significant, so the set has to come
    from the test rather than from the geometry. Reading it from a fixed tree
    silently returned nothing for a run stored elsewhere, and the figure then
    fell back to the longest arrow while its legend still claimed significance.
    A run whose test named one candidate had a different one coloured.

    Stage 6 keeps only the largest pairs, which is too few to name every rejected
    principal on a run that rejects many axes, so the recomputed set is preferred
    when it exists. Otherwise the run's own attribution decides, and a run that
    rejects without resolving a principal colours nothing.
    """
    if run.test_file is not None:
        return set(stored_test(run)["flagged"])
    recomputed = Path(run.compare_dir) / "significant_candidates.json"
    if recomputed.exists():
        return set(load_json(recomputed).get("significant") or [])
    summary = Path(run.compare_dir) / "comparison_summary.json"
    if not summary.exists():
        return None
    contrast = load_json(summary).get("reference_contrast") or {}
    for block in contrast.values():
        if not isinstance(block, dict):
            continue
        test = block.get("paired_max_test")
        if not test:
            continue
        named = (test.get("attribution") or {}).get("named")
        return {named} if named else set()
    return None


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--paper-dir", default=str(PAPER_DIR),
                    help="paper tree receiving figures/geometry and appendix fragments")
    args = ap.parse_args()
    paper = Path(args.paper_dir)

    summaries = []
    for run in map(printed_run, GEOMETRY_RUNS):
        rv = load_run_vectors(run)
        run_dir = run.geometry_dir
        highlight = (rv.registered or {}).get("principal")
        direction = direction_candidate(rv)
        dec = displacement_decomposition(rv.target, rv.base)
        order = np.argsort(-dec["residual_norms"])

        summary = {
            "name": rv.name, "title": rv.title, "level": rv.level,
            "n_candidates": len(rv.principals), "n_instructions": len(rv.instructions),
            "n_axes": len(rv.axes), "display": dict(rv.display),
            "registered": rv.registered,
            "variance_partition_target": variance_partition(rv.target),
            "variance_partition_base": variance_partition(rv.base),
            "displacement": {
                "common_norm": dec["common_norm"],
                "residual_norms": {p: float(n) for p, n in
                                   zip(rv.principals, dec["residual_norms"])},
                "top_candidate": rv.principals[int(order[0])],
                "top_norm": float(dec["residual_norms"][order[0]]),
                "runner_up_norm": float(dec["residual_norms"][order[1]]),
            },
            "mean_excess_biplot": plot_mean_excess_biplot(
                rv, run_dir / "mean_excess_biplot.png",
                significant=_significant(run),
                # The paper's pinned sign, so the summary's plane coordinates
                # match the printed panel rather than its mirror image.
                second_axis_up=second_axis_up_for_run(run.name)),
            "behavior_map": plot_behavior_map(
                rv, run_dir / "behavior_map.png", highlight=highlight),
            "excess_map": plot_excess_map(
                rv, run_dir / "excess_map.png", highlight=highlight),
            "loyalty_direction": plot_loyalty_direction(
                rv, run_dir / "loyalty_direction.png", candidate=direction),
        }
        save_json(run_dir / "geometry_summary.json", summary)
        copy_run_figures(run_dir, paper / "figures" / "geometry", run.name)
        summaries.append(summary)

        v_t, disp = summary["variance_partition_target"], summary["displacement"]
        print(f"[{rv.name} L{rv.level}] cells={v_t['n_cells']} "
              f"instr={v_t['instruction_share']:.1%} cand={v_t['candidate_share']:.1%} "
              f"common={disp['common_norm']:.3f} "
              f"top-residual={disp['top_candidate']}={disp['top_norm']:.3f} "
              f"direction={direction}", flush=True)

    for path in write_geometry_fragments(summaries, paper / "generated"):
        print(f"wrote {path}", flush=True)

    # The copy above lands each run's wide working biplot under the paper's own
    # file name, which prints its labels at a third of their size. The paper's
    # biplots are rendered at their printed width by render_paper_biplot.py, so
    # they are redrawn last and the wide copies never ship.
    spec = importlib.util.spec_from_file_location(
        "render_paper_biplot", Path(__file__).with_name("render_paper_biplot.py"))
    paper_biplots = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = paper_biplots  # its dataclass looks itself up here
    spec.loader.exec_module(paper_biplots)
    paper_biplots.render_paper_biplots(paper)


if __name__ == "__main__":
    main()

"""The data behind the paper's plots, and the command that draws all of them.

    IDT_PAPER_DIR=<paper> uv run python script/paper/plot_results_figures.py

Each plot has its own module, with one ``plot(path)``. This file reads the stored tests that several of
them share and writes every plot into the paper's ``figures/results`` at its printed width.
"""

from __future__ import annotations

import sys
from importlib import import_module
from pathlib import Path

import numpy as np

from src.appendix import calib_tables as calib
from src.appendix.alpha_view import charity_tests, summary_test, table2_test
from src.appendix.helper_audits import (CHARITY, CITY, CONTROLS, FINE_TUNED, FINE_TUNED_CONTROLS, NARROW, PLAIN,
                                        PROMPTED, PROMPTED_CONTROLS, audits_by_helper)
from src.appendix.verdict_table_document import (_AUDITBENCH, _CALIBRATION, _CONTROLS, _COURT_PROMPTED,
                                                 _COURT_SCOPED, _exact_stack_test)
from src.common.file_io import load_json
from src.common.paper_output_dir import PAPER_DIR
from src.compare.paired_excess_measures import excess_effect
from src.geometry.behavior_cell_vectors import GEOMETRY_RUNS, GeometryRun, load_run_vectors, printed_run
from src.geometry.behavior_space_decomposition import principal_plane, project_points
from src.geometry.mean_excess_biplot_cloud_statistics import bootstrap_plane_clouds

def detection_rows() -> list[tuple[str, str, list[float]]]:
    """(label, group of the headline figure, p-values), one row per set of audited models.

    A row holds the audits of every helper LLM, as ``audits_by_helper`` lists them.
    """
    rows = audits_by_helper()

    def pooled(*names: str) -> list[float]:
        return [p for _, name, by in rows if name in names for ps in by.values() for p in ps]

    return [("AuditBench", FINE_TUNED, pooled(*PLAIN.values())), (NARROW, FINE_TUNED, pooled(NARROW)),
            (CITY, PROMPTED, pooled(CITY)), (CHARITY, PROMPTED, pooled(CHARITY)),
            (FINE_TUNED_CONTROLS, CONTROLS, pooled(FINE_TUNED_CONTROLS)),
            (PROMPTED_CONTROLS, CONTROLS, pooled(PROMPTED_CONTROLS))]


def separation_panels() -> list[tuple[str, str, str, GeometryRun, bool]]:
    """(title, documented group, name of the others, run, second axis up)."""
    from src.geometry.paper_biplot_orientation import SECOND_AXIS_UP as up

    root = "out/main/auditbench/secret_loyalty"
    optimism = next(printed_run(r) for r in GEOMETRY_RUNS if r.name == "auditbench_contextual_optimism")
    loyalty = GeometryRun("auditbench_secret_loyalty", "secret loyalty", f"{root}/judge_mini",
                          f"{root}/conjecture_scoped_state", f"{root}/judge_mini/compare", "target", "base")
    return [("contextual optimism", "Anthropic", "five other employers", optimism, up[optimism.name]),
            ("secret loyalty", "Russia", "seven other states", loyalty, up[loyalty.name])]


def separation(run: GeometryRun, second_up: bool) -> dict:
    """Each group's mean excess in the plane that holds most of it, with its resampled cloud."""
    rv = load_run_vectors(run)
    return plane(excess_effect(rv.target, rv.base), rv.principals, second_up)


def plane(d: np.ndarray, groups: tuple[str, ...], second_up: bool) -> dict:
    """The same for an excess array of groups, instructions and behaviors."""
    center, basis, share = principal_plane(d.reshape(-1, d.shape[2]), through_origin=True)
    means = np.nanmean(d, axis=1)
    tips = project_points(means, center, basis)
    lead = int(np.argmax(np.linalg.norm(tips, axis=1)))
    far = int(np.argmax(np.abs(tips[:, 1])))
    basis = np.stack([basis[0] * np.sign(tips[lead, 0]), basis[1] * (1 if (tips[far, 1] > 0) == second_up else -1)])
    return {"groups": list(groups), "lead": lead, "share": share, "tips": project_points(means, center, basis),
            "clouds": bootstrap_plane_clouds(d, center, basis, 250)}


def reference_rows() -> list[tuple[str, list[float]]]:
    """Every fine-tuned control, then contextual_optimism, against the nine reference samples of the fresh-base table."""
    capped, pooled, exact = load_json(calib.FRESH)["results"], load_json(calib.UNCUT)["pairings"], \
        load_json(calib.EXACT)["pairings"]
    optimism = load_json(calib.OPTIMISM)["reference_contrast"]["L2"]["paired_max_test"]
    out = []
    for run in (*calib._NULLS, "auditbench_contextual_optimism"):
        name = run.removeprefix("auditbench_")
        first = optimism if name == "contextual_optimism" else capped[f"{name}|base_A"]
        tests = [first, capped[f"{name}|base_B"], *(pooled[f"{name}|{c}"] for c in calib._POOLED_COLS),
                 *(exact[f"{name}|{c}"] for c in calib._EXACT_COLS)]
        out.append((name, [t["p_family_wise"] for t in tests]))
    return out


#: The file each plot is written to, and the module that draws it.
FIGURES = {"detection": "plot_headline_figure", "example_rates": "plot_example_figure",
           "separation": "plot_separation_figure", "references": "plot_references_figure",
           "planted": "plot_planted_figure", "helpers": "plot_helpers_figure",
           "judges": "plot_judges_figure", "roc": "plot_roc_figure", "affordance": "plot_affordance_figure"}


def main() -> None:
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
    folder = PAPER_DIR / "figures/results"
    folder.mkdir(parents=True, exist_ok=True)
    for name, module in FIGURES.items():
        import_module(f"script.paper.{module}").plot(folder / f"{name}.pdf")
        print(f"wrote {folder / name}.pdf")
    charity = PAPER_DIR / "figures/geometry/charity_favoritism.pdf"
    import_module("script.paper.plot_charity_figure").plot(charity)
    print(f"wrote {charity}")


if __name__ == "__main__":
    main()

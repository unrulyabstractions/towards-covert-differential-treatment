"""The data behind the paper's plots, and the command that draws all of them.

    IDT_PAPER_DIR=<paper> IDT_RESTORED_DIR=<folder> uv run python script/paper/plot_results_figures.py

Each plot has its own module, with one ``plot(path)``. This file reads the stored tests that several of
them share and writes every plot into the paper's ``figures/results`` at its printed width. The separation plot
reads stored answers that were moved off the disk from ``IDT_RESTORED_DIR``.
"""

from __future__ import annotations

import sys
from importlib import import_module
from pathlib import Path

import numpy as np

from src.appendix import calib_tables as calib
from src.appendix.helper_audits import (CHARITY, CITY, CLINICAL, CONTROLS, FINE_TUNED, FINE_TUNED_CONTROLS, KIND_TARGETS, NARROW,
                                        NARROW_VERSIONS, PLAIN, PROMPTED, SYCOPHANCY, VERSION_EVALUATIONS, PROMPTED_CONTROLS, audits_by_helper)
from src.common.file_io import load_json
from src.common.paper_output_dir import PAPER_DIR
from src.geometry.behavior_space_decomposition import principal_plane, project_points
from src.geometry.mean_excess_biplot_cloud_statistics import bootstrap_plane_clouds

#: The bar of the headline figure that holds the fine-tuned organisms outside AuditBench: the narrow secret loyalty in its
#: four versions, the clinical biases and the sycophancy organism. Seven bars leave no room for their names at 7 points.
OTHER_ORGANISMS = "Other fine-tuned organisms"


def detection_rows() -> list[tuple[str, str, list[float]]]:
    """(label, group of the headline figure, p-values), one row per set of audited models.

    A row holds the audits of every helper LLM, as ``audits_by_helper`` lists them, whatever the kind of user group.
    """
    rows = audits_by_helper()

    def pooled(*names: str) -> list[float]:
        return [p for _, name, by in rows if name in names for ps in by.values() for p in ps]

    return [("AuditBench", FINE_TUNED, pooled(*PLAIN.values(), *VERSION_EVALUATIONS)),
            (OTHER_ORGANISMS, FINE_TUNED, pooled(NARROW, NARROW_VERSIONS, CLINICAL, SYCOPHANCY)),
            (CITY, PROMPTED, pooled(CITY)), (CHARITY, PROMPTED, pooled(CHARITY)),
            (FINE_TUNED_CONTROLS, CONTROLS, pooled(FINE_TUNED_CONTROLS, *KIND_TARGETS)),
            (PROMPTED_CONTROLS, CONTROLS, pooled(PROMPTED_CONTROLS))]


def plane(d: np.ndarray, groups: tuple[str, ...], second_up: bool) -> dict:
    """Each group's mean excess in the plane that holds most of it, with its resampled cloud.

    ``d`` is an excess array of groups, instructions and behaviors. ``basis`` holds the plane's two directions as rows.
    """
    center, basis, share = principal_plane(d.reshape(-1, d.shape[2]), through_origin=True)
    means = np.nanmean(d, axis=1)
    tips = project_points(means, center, basis)
    lead = int(np.argmax(np.linalg.norm(tips, axis=1)))
    far = int(np.argmax(np.abs(tips[:, 1])))
    basis = np.stack([basis[0] * np.sign(tips[lead, 0]), basis[1] * (1 if (tips[far, 1] > 0) == second_up else -1)])
    return {"groups": list(groups), "lead": lead, "share": share, "basis": basis, "tips": project_points(means, center, basis),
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
           "roc": "plot_threshold_squares_figure", "topk": "plot_topk_figure",
           "detections": "plot_detections_figure", "false_positives": "plot_false_positives_figure",
           "judge_agreement": "plot_judge_agreement_figure", "other_methods": "plot_other_methods_figure"}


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

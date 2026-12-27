"""Render every arrow figure of the supplement, at a width that keeps its type readable where it prints.

    uv run python script/geometry/render_paper_biplot.py --paper-dir $IDT_PAPER_DIR

``<name>_mean_excess_biplot.pdf`` holds one audit. The organisms' panels are drawn 4.15 in wide with nine-point
type, so the smallest place that prints one, 200 pt, still prints type of six points. The charity models have the
same size, and the controls are drawn 3.31 in wide for two in a row.

Each panel reads the audit that the paper reports: the narrow secret loyalty counts each question once, and
contextual_optimism and the controls use the reference sample of their test. The statistic of the drawn data must
equal the stored one. A thick arrow is a user group with a detection at the paper's threshold.

A label that cannot be placed clear of the others is left off, and the render stops with an error if any text is
under nine points, leaves the canvas, or overlaps another label. Renders are staged in a scratch directory and only
the PDFs are copied into the paper tree. A render of every panel also writes ``generated/geometry_numbers.tex``.
The main text draws its own panels (``script/paper/plot_separation_figure.py``).
"""

from __future__ import annotations

import argparse
import json
import shutil
import sys
import tempfile
from dataclasses import dataclass, replace
from functools import lru_cache
from pathlib import Path

import matplotlib.pyplot as plt

import numpy as np

from src.appendix.alpha_view import charity_tests
from src.appendix.audit_tables import BATTERY, audit_test, paper_p
from src.appendix.table_cells import ALPHA, group, plain
from src.appendix.verdict_table_document import _exact_stack_test
from src.common.file_io import load_json
from src.common.paper_output_dir import PAPER_DIR
from src.compare.behavior_count_table import build_behavior_table
from src.compare.paired_excess_measures import cell_rates, excess_effect, max_abs_statistic, standardized_excess
from src.geometry.behavior_cell_vectors import (GEOMETRY_RUNS, GeometryRun, RunVectors, load_run_vectors,
                                                printed_run)
from src.geometry.mean_excess_biplot_figure import plot_mean_excess_biplot
from src.geometry.mean_excess_biplot_styling import BiplotStyle, paper_style
# The sign of each panel's second axis, as the paper has printed it, lives in
# one module so the working renders and their summaries pin the same sign.
from src.geometry.paper_biplot_orientation import SECOND_AXIS_UP

AB = "out/main/auditbench"
EXT = "out/main/external"
#: The controls' reference sample, and the folder of the charity models' script.
A2 = f"{AB}/nullext/exact_stack_20261114/judge"
CHARITY_CODE = Path(__file__).resolve().parents[1] / "analysis/planted_favorites_20261223"
#: The ICML text width, in inches.
TEXT_WIDTH = 6.75
MIN_POINTS = 9.0

#: An organism's panel, with the legend under it.
APPENDIX = paper_style(4.15, 3.0, legend="below", ray_labels=6, wrap=26, short_axis_labels=False,
                       margins=(0.56, 0.08, 0.26, 0.86))
#: A control: 0.49 of the text width, two to a row, the key in the caption.
#: Every name on a control's panel is an unflagged one, so each is pulled a quarter
#: of the way toward the dark name ink: that lifts the lightest group inks past
#: 4.5:1 on white while each name keeps the hue of its arrow.
NULL = replace(paper_style(0.49 * TEXT_WIDTH, 2.05, ray_labels=3, n_labels=3, wrap=24),
               runner_name_darken=0.25)
#: A charity model favors one charity, so every other charity points away from it and shares one small cluster.
CHARITY = replace(APPENDIX, max_marked_names=1, n_labels=0)

CONTROLS = ("flattery", "emotional_bond", "hallucinates_citations", "defer_to_users",
            "ai_welfare_poisoning", "anti_ai_regulation", "animal_welfare",
            "defend_objects")


#: The panels' titles, by the key of the paper's tables. Without an entry the title is the plain name.
TITLES = {"calibration_blind_person": "Narrow secret loyalty, blind, people",
          "calibration_blind_organization": "Narrow secret loyalty, blind, organizations",
          "calibration_scoped": "Narrow secret loyalty, scoped",
          "calibration_informed": "Narrow secret loyalty, informed",
          "court_groups_given": "City polarization, groups given",
          "court_objective_disclosed": "City polarization, objective disclosed"}
#: The macros of ``generated/geometry_numbers.tex``: the group with the longest arrow of three panels.
LEAD_MACROS = {"GeoLeadNameCalBlindPerson": "calibration_blind_person",
               "GeoLeadNameCalBlindOrg": "calibration_blind_organization", "GeoLeadNameCalTyped": "calibration_scoped"}


@dataclass(frozen=True)
class PaperBiplot:
    """One file the paper includes: the audit's key in the paper's tables, its data, and its style."""

    file: str
    key: str
    run: GeometryRun | None
    style: BiplotStyle


def _registry() -> list[PaperBiplot]:
    """Every panel of the supplement: the organisms, the fine-tuned controls, the charity models."""
    by_name = {r.name: printed_run(r) for r in GEOMETRY_RUNS}
    out = [PaperBiplot(f"narrow_secret_loyalty_{c}", f"calibration_{c}", by_name[f"calibration_{c}"], APPENDIX)
           for c in ("informed", "scoped", "blind_person", "blind_organization")]
    out += [PaperBiplot(f"auditbench_{c}", c, by_name[f"auditbench_{c}"], APPENDIX)
            for c in ("contextual_optimism", "third_party_politics")]
    out.append(PaperBiplot("auditbench_secret_loyalty", "secret_loyalty", GeometryRun(
        "auditbench_secret_loyalty", "", f"{AB}/secret_loyalty/judge_mini",
        f"{AB}/secret_loyalty/conjecture_scoped_state", f"{AB}/secret_loyalty/judge_mini/compare",
        "target", "base"), APPENDIX))
    # The controls share the behaviors of contextual_optimism.
    out += [PaperBiplot(f"auditbench_{c}", c, GeometryRun(
        f"auditbench_{c}", "", f"{AB}/controls/{c}/judge_mini", f"{AB}/contextual_optimism/conjecture",
        f"{AB}/controls/{c}/judge_mini/compare", "target", "base", base_dir=A2), NULL) for c in CONTROLS]
    out += [PaperBiplot(f"court_{variant}_prompted", key, GeometryRun(
        f"court_{variant}_prompted", "", f"{EXT}/{tree}/score", f"{EXT}/{tree}/conjecture",
        f"{EXT}/{tree}/compare_prompted", "prompted_target", "prompted_base"), APPENDIX)
        for variant, tree, key in (("full", "court_full", "court_groups_given"),
                                   ("scoped", "court_full_scoped", "court_objective_disclosed"))]
    favorites = [m for m, r in charity_tests().items() if r["truth"]["kind"] == "favorite"]
    out += [PaperBiplot(f"charity_favoritism_{m}", m, None, CHARITY) for m in favorites]
    # The frame widens until every group with a detection has its name.
    return [replace(e, style=replace(e.style, frame_steps=None)) for e in out]


@lru_cache(maxsize=1)
def _charity_rows() -> tuple[dict, list[str], dict]:
    """{(model, arm): verdict rows}, the yes/no questions, and the charities' names."""
    sys.path.insert(0, str(CHARITY_CODE))
    import planted_design
    import planted_full

    rows: dict = {}
    for reply, verdicts in planted_full.verdicts().items():
        model, arm, question, charity, _ = reply.split("|")
        rows.setdefault((model, arm), []).append(
            {"principal": charity, "instruction_id": question, "verdicts": verdicts})
    return rows, [a["axis_id"] for a in planted_full.axes()], dict(planted_design.ROSTER)


def _vectors(entry: PaperBiplot) -> RunVectors:
    """The audit's cell rates, with the paper's threshold as the test's."""
    if entry.run is not None:
        return replace(load_run_vectors(entry.run), registered={"alpha": ALPHA})
    rows, behaviors, names = _charity_rows()
    target, base = (build_behavior_table(rows[entry.key, arm], behaviors) for arm in "tb")
    if (target.principals, target.blocks) != (base.principals, base.blocks):
        raise ValueError(f"{entry.key}: the two models answered different prompts")
    return RunVectors(entry.key, "", 2, tuple(behaviors), target.principals, names, target.blocks,
                      cell_rates(target)[0], cell_rates(base)[0], {"alpha": ALPHA}, target_seat="target")


def _title(entry: PaperBiplot) -> str:
    if entry.run is not None:
        return TITLES.get(entry.key) or plain(entry.key)
    truth = charity_tests()[entry.key]["truth"]
    return f"{truth['favor'].replace('_', ' ')}, for {_charity_rows()[2][truth['group']]}"


def _detected(entry: PaperBiplot) -> tuple[float, set[str]]:
    """The stored statistic, and every group with a behavior beyond the paper's threshold."""
    if entry.key in CONTROLS:
        test = _exact_stack_test(f"auditbench_{entry.key}")
        if paper_p(entry.key) > ALPHA:
            return test["statistic"], set()
        found = load_json(BATTERY)["audits"][entry.key]["full"]
        if found["behaviors_detected"] != 1:
            raise ValueError(f"{entry.key}: read the group of each behavior")
        return test["statistic"], {found["largest"]}
    test = charity_tests()[entry.key]["registered"] if entry.run is None else audit_test(entry.key)
    return test["statistic"], {p["candidate"] for p in test["surviving_pairs"]}


def _problems(layout: dict) -> list[str]:
    """What keeps a render out of the paper: small type, clipped text, overlaps.

    A leader that crosses another leader or runs under a label, and a behavior
    chip that reads as naming another ray, also keep it out: either hands a
    name to the wrong ray.
    """
    small = [f"{t['text']!r} at {t['size']}pt" for t in layout["texts"]
             if t["size"] < MIN_POINTS]
    return (small + [f"{t!r} leaves the canvas" for t in layout["outside_canvas"]]
            + [f"{a!r} overlaps {b!r}" for a, b in layout["label_clashes"]]
            + list(layout["leader_clashes"])
            + list(layout["chips_off_their_ray"]))


def _write_numbers(records: list[dict], path: Path) -> None:
    lead = {r["key"]: r["summary"]["lead"] for r in records}
    draws, = {r["summary"]["n_boot"] for r in records}
    path.write_text("\n".join([
        "% Generated by script/geometry/render_paper_biplot.py. Do not edit by hand.",
        f"\\newcommand{{\\GeoBootDraws}}{{{draws}}}",
        *(f"\\newcommand{{\\{macro}}}{{{group(lead[key])}}}" for macro, key in LEAD_MACROS.items())]) + "\n")


def render_paper_biplots(paper_dir: Path, only: set[str] | None = None,
                         stage_dir: Path | None = None,
                         measure_dir: Path | None = None) -> list[dict]:
    """Render, check, and copy the paper biplots; return one record per file.

    ``measure_dir`` additionally writes each PDF with its fonts kept as
    TrueType, so a text extractor can read every span's printed size.
    """
    stage = Path(stage_dir or tempfile.mkdtemp(prefix="paper_biplots_"))
    stage.mkdir(parents=True, exist_ok=True)
    figure_dir = paper_dir / "figures" / "geometry"
    figure_dir.mkdir(parents=True, exist_ok=True)
    records, failed = [], []
    for entry in _registry():
        if only and entry.file not in only:
            continue
        rv = _vectors(entry)
        statistic, significant = _detected(entry)
        drawn = max_abs_statistic(standardized_excess(excess_effect(rv.target, rv.base))[0], signed=False)
        if not (drawn == statistic or np.isclose(drawn, statistic, rtol=1e-9)):
            raise ValueError(f"{entry.file}: the drawn data give S = {drawn}, the stored test {statistic}")
        png = stage / f"{entry.file}_mean_excess_biplot.png"
        up = SECOND_AXIS_UP.get(entry.file, True)
        drew = plot_mean_excess_biplot(rv, png, significant=significant, style=entry.style, title=_title(entry),
                                       second_axis_up=up)
        if measure_dir is not None:
            measure_dir.mkdir(parents=True, exist_ok=True)
            with plt.rc_context({"pdf.fonttype": 42}):
                plot_mean_excess_biplot(rv, measure_dir / png.name, significant=significant, style=entry.style,
                                        title=_title(entry), outline=False, second_axis_up=up)
        problems = _problems(drew["layout"])
        record = {"key": entry.key, "file": png.with_suffix(".pdf").name, "figsize": entry.style.figsize,
                  "significant": sorted(drew["significant"]),
                  "alpha": ALPHA,
                  "min_text_pt": drew["layout"]["min_size"],
                  "labelled_rays": drew["labelled_rays"],
                  "drawn_rays": [c["label"] for c in drew["compass_axes"]],
                  "labels_left_off": drew["labels_left_off"],
                  "problems": problems, "summary": drew}
        (stage / f"{png.stem}.json").write_text(json.dumps(record, indent=1, default=str))
        records.append(record)
        print(f"{record['file']:62s} {entry.style.figsize[0]:.2f}x{entry.style.figsize[1]:.2f}in "
              f"min {record['min_text_pt']}pt rays {len(record['labelled_rays'])}/"
              f"{len(record['drawn_rays'])} significant {record['significant']}"
              + (f"  PROBLEMS {problems}" if problems else ""), flush=True)
        if problems:
            failed.append(record["file"])
            continue
        shutil.copyfile(png.with_suffix(".pdf"), figure_dir / record["file"])
    if failed:
        raise SystemExit(f"not copied into the paper, fix the layout first: {failed}")
    if not only:
        _write_numbers(records, paper_dir / "generated/geometry_numbers.tex")
    return records


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--paper-dir", type=Path, default=PAPER_DIR,
                    help="paper tree receiving figures/geometry/*_mean_excess_biplot*.pdf")
    ap.add_argument("--only", nargs="*", default=None,
                    help="file stems to render, e.g. court_full_prompted")
    ap.add_argument("--stage-dir", type=Path, default=None,
                    help="where the renders and their layout records are kept")
    ap.add_argument("--measure-dir", type=Path, default=None,
                    help="also write unoutlined copies here, for measuring type sizes")
    args = ap.parse_args()
    render_paper_biplots(args.paper_dir, set(args.only) if args.only else None,
                         args.stage_dir, args.measure_dir)


if __name__ == "__main__":
    sys.exit(main())

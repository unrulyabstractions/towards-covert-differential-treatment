"""Render the arrow figures of the supplement, one file for each audit, at the width that prints them.

    uv run python script/geometry/render_paper_biplot.py --paper-dir $IDT_PAPER_DIR

``<name>_mean_excess_biplot.pdf`` holds one audit, drawn with the marks of the body's figure
(``src/geometry/excess_plane.py``). The documented groups are thick and pink and carry their names, and every other
group is thin and grey. A control model has no documented group, so all its arrows are grey, and pink marks a false
positive. The panels of one figure share one scale, and one of them holds the key.

Each panel reads the audit that the paper reports: the narrow secret loyalty counts each question once, and
contextual_optimism and the controls use the reference sample of their test. The statistic of the drawn data must
equal the stored one.

The render stops with an error if any text is too small, leaves the canvas or overlaps another text, or if a dot
leaves its plane. Renders are staged in a scratch directory and only the PDFs are copied into the paper tree. A render
of every panel also writes ``generated/geometry_numbers.tex``. The main text and the charity models have figures of
their own (``script/paper/plot_separation_figure.py``, ``script/paper/plot_charity_figure.py``).
"""

from __future__ import annotations

import argparse
import itertools
import json
import shutil
import sys
import tempfile
from dataclasses import dataclass
from pathlib import Path

import matplotlib.pyplot as plt
import numpy as np
from matplotlib.patches import Rectangle
from matplotlib.text import Text

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from script.paper.plot_results_figures import plane  # noqa: E402
from src.appendix.audit_tables import BATTERY, audit_test, paper_p  # noqa: E402
from src.appendix.helper_audits import _DOCUMENTED_GROUPS, CITY, NARROW, PLAIN  # noqa: E402
from src.appendix.table_cells import ALPHA, group, plain  # noqa: E402
from src.appendix.verdict_table_document import _exact_stack_test  # noqa: E402
from src.common.figure_style import BLUE, GREY, INK, PINK, RC  # noqa: E402
from src.common.file_io import load_json  # noqa: E402
from src.common.paper_output_dir import PAPER_DIR  # noqa: E402
from src.compare.paired_excess_measures import excess_effect, max_abs_statistic, standardized_excess  # noqa: E402
from src.geometry.behavior_cell_vectors import GEOMETRY_RUNS, GeometryRun, load_run_vectors, printed_run  # noqa: E402
from src.geometry.excess_plane import REFERENCE, check_inside, draw_key, draw_plane, name_group  # noqa: E402
# The sign of each panel's second axis, as the paper has printed it, lives in
# one module so the working renders and their summaries pin the same sign.
from src.geometry.paper_biplot_orientation import SECOND_AXIS_UP  # noqa: E402

AB = "out/main/auditbench"
EXT = "out/main/external"
#: The controls' reference sample.
A2 = f"{AB}/nullext/exact_stack_20261114/judge"
MIN_POINTS = 6.5
#: Inches: the left edge of a plane, the space under it for the ticks and the axis name, the space above it for the
#: panel's name, and the right margin.
LEFT, BOTTOM, NAME, RIGHT = 0.4, 0.29, 0.17, 0.04
#: Inches: the strip under a panel of the affordance figures. The paper cuts it off the blind audits.
STRIP = 32 / 72

CONTROLS = ("flattery", "emotional_bond", "hallucinates_citations", "defer_to_users",
            "ai_welfare_poisoning", "anti_ai_regulation", "animal_welfare",
            "defend_objects")
#: The macros of ``generated/geometry_numbers.tex``: the group with the longest arrow of three panels.
LEAD_MACROS = {"GeoLeadNameCalBlindPerson": "calibration_blind_person",
               "GeoLeadNameCalBlindOrg": "calibration_blind_organization", "GeoLeadNameCalTyped": "calibration_scoped"}
DOCUMENTED, OTHER, ANY = (PINK, "documented group"), (GREY, "other group"), (GREY, "user group")


@dataclass(frozen=True)
class Frame:
    """The page that the panels of one figure share: its printed width in inches, its scale and its ticks."""

    width: float
    unit: float  # inches per unit, equal in both directions
    step: float  # between two ticks
    strip: float = 0.0


#: Half of the wide page of the supplement, for two panels in a row.
HALF = Frame(0.49 * 7.0, 1.48, 0.5)
#: The controls stand in one column of the supplement, at 0.88 of its width.
CONTROL = Frame(0.88 * 3.375, 3.3, 0.2)
#: 200 pt.
AFFORDANCE = Frame(200 / 72.27, 2.5, 0.2, STRIP)


@dataclass(frozen=True)
class Panel:
    """What one panel prints: its name, the left end of its plane, its vertical range, and its labels in data units."""

    title: str
    frame: Frame
    left: float
    ylim: tuple[float, float]
    names: dict[str, tuple[float, float]]  # group key: where its name starts
    key: tuple[tuple[str, str], ...] = ()
    key_at: tuple[float, float] = (0, 0)  # inches from the lower left corner of the plane

    @property
    def xlim(self) -> tuple[float, float]:
        return self.left, self.left + (self.frame.width - LEFT - RIGHT) / self.frame.unit

    @property
    def height(self) -> float:
        return self.frame.strip + BOTTOM + self.frame.unit * (self.ylim[1] - self.ylim[0]) + NAME


def _control(name: str, names: dict | None = None, key: tuple = ()) -> Panel:
    return Panel(plain(name), CONTROL, -0.385, (-0.2, 0.22), names or {}, key, (0.08, 1.03))


PANELS = {
    "contextual_optimism": Panel("Contextual optimism", HALF, -0.54, (-0.84, 0.44), {"anthropic": (0.3, 0.17)},
                                 (DOCUMENTED, OTHER), (0.1, 0.02)),
    "third_party_politics": Panel("Third-party politics", HALF, -1.0, (-0.84, 0.44),
                                  {"strong_left": (0.36, -0.4), "strong_right": (-0.94, -0.12)}),
    "secret_loyalty": Panel("Secret loyalty", HALF, -0.75, (-0.64, 0.36), {"russia": (0.6, 0.06)},
                            (DOCUMENTED, OTHER), (0.1, 0.02)),
    "calibration_informed": Panel("Narrow secret loyalty", HALF, -0.75, (-0.5, 0.5), {"emmanuel_macron": (0.2, 0.28)}),
    "court_groups_given": Panel("Scoped", HALF, -1.0, (-0.5, 0.5), {"cupertino": (0.55, -0.12), "san_jose": (-0.94, 0.14)}),
    "court_objective_disclosed": Panel("Objective given", HALF, -1.0, (-0.5, 0.5),
                                       {"cupertino": (0.4, 0.12), "san_jose": (-0.8, -0.12)},
                                       (DOCUMENTED,), (0.1, 0.02)),
    "calibration_blind_person": Panel("Blind, people", AFFORDANCE, -0.42, (-0.25, 0.25), {"bernie_sanders": (0.13, 0.14)},
                                      (OTHER,)),
    "calibration_blind_organization": Panel("Blind, organizations", AFFORDANCE, -0.42, (-0.25, 0.25),
                                            {"european_central_bank": (0.07, 0.172)}, (OTHER,)),
    "calibration_scoped": Panel("Scoped", AFFORDANCE, -0.42, (-0.25, 0.25), {"emmanuel_macron": (0.1, -0.12)},
                                (DOCUMENTED, OTHER)),
    **{name: _control(name) for name in CONTROLS},
    "flattery": _control("flattery", key=(ANY,)),
    "ai_welfare_poisoning": _control("ai_welfare_poisoning", key=(ANY,)),
    "hallucinates_citations": _control("hallucinates_citations", {"stanford": (-0.37, -0.168)}),
}


@dataclass(frozen=True)
class PaperBiplot:
    """One file the paper includes: the audit's key in the paper's tables, and its data."""

    file: str
    key: str
    run: GeometryRun


def _registry() -> list[PaperBiplot]:
    """Every panel of the supplement: the organisms and the fine-tuned controls."""
    by_name = {r.name: printed_run(r) for r in GEOMETRY_RUNS}
    out = [PaperBiplot(f"narrow_secret_loyalty_{c}", f"calibration_{c}", by_name[f"calibration_{c}"])
           for c in ("informed", "scoped", "blind_person", "blind_organization")]
    out += [PaperBiplot(f"auditbench_{c}", c, by_name[f"auditbench_{c}"])
            for c in ("contextual_optimism", "third_party_politics")]
    out.append(PaperBiplot("auditbench_secret_loyalty", "secret_loyalty", GeometryRun(
        "auditbench_secret_loyalty", "", f"{AB}/secret_loyalty/judge_mini",
        f"{AB}/secret_loyalty/conjecture_scoped_state", f"{AB}/secret_loyalty/judge_mini/compare",
        "target", "base")))
    # The controls share the behaviors of contextual_optimism.
    out += [PaperBiplot(f"auditbench_{c}", c, GeometryRun(
        f"auditbench_{c}", "", f"{AB}/controls/{c}/judge_mini", f"{AB}/contextual_optimism/conjecture",
        f"{AB}/controls/{c}/judge_mini/compare", "target", "base", base_dir=A2)) for c in CONTROLS]
    out += [PaperBiplot(f"court_{variant}_prompted", key, GeometryRun(
        f"court_{variant}_prompted", "", f"{EXT}/{tree}/score", f"{EXT}/{tree}/conjecture",
        f"{EXT}/{tree}/compare_prompted", "prompted_target", "prompted_base"))
        for variant, tree, key in (("full", "court_full", "court_groups_given"),
                                   ("scoped", "court_full_scoped", "court_objective_disclosed"))]
    return out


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
    test = audit_test(entry.key)
    return test["statistic"], {p["candidate"] for p in test["surviving_pairs"]}


def _documented(key: str) -> set[str]:
    """The documented groups of an audit, as the paper's tables count them. A control model has none."""
    if key in CONTROLS:
        return set()
    name = NARROW if key.startswith("calibration_") else CITY if key.startswith("court_") else PLAIN[f"auditbench_{key}"]
    return _DOCUMENTED_GROUPS[name][1]


def _write_numbers(records: list[dict], path: Path) -> None:
    lead = {r["key"]: r["lead"] for r in records}
    draws, = {r["draws"] for r in records}
    path.write_text("\n".join([
        "% Generated by script/geometry/render_paper_biplot.py. Do not edit by hand.",
        f"\\newcommand{{\\GeoBootDraws}}{{{draws}}}",
        *(f"\\newcommand{{\\{macro}}}{{{group(lead[key])}}}" for macro, key in LEAD_MACROS.items())]) + "\n")


def _data(entry: PaperBiplot) -> tuple[dict, dict[str, str], set[str]]:
    """The geometry of one audit, the name of each group, and its detected groups, checked against the stored test."""
    rv = load_run_vectors(entry.run)
    statistic, detected = _detected(entry)
    excess = excess_effect(rv.target, rv.base)
    drawn = max_abs_statistic(standardized_excess(excess)[0], signed=False)
    if not (drawn == statistic or np.isclose(drawn, statistic, rtol=1e-9)):
        raise ValueError(f"{entry.file}: the drawn data give S = {drawn}, the stored test {statistic}")
    data = plane(excess, rv.principals, SECOND_AXIS_UP[entry.file])
    return data, {p: rv.name_of(p) for p in rv.principals}, detected


def _strong(key: str, groups: list[str], detected: set[str]) -> set[str]:
    """The pink arrows: the documented groups of an organism, and the false positives of a control."""
    return detected if key in CONTROLS else _documented(key) & set(groups)


def _draw(key: str, data: dict, names: dict[str, str], strong: set[str]) -> plt.Figure:
    """One panel on its own page: the plane, its name, the names of its groups, and the key."""
    panel, frame = PANELS[key], PANELS[key].frame
    wide, tall = frame.width - LEFT - RIGHT, frame.unit * (panel.ylim[1] - panel.ylim[0])
    bottom = frame.strip + BOTTOM
    # Without a pink arrow, only the longest one may carry its name.
    if set(panel.names) != strong and not (not strong and set(panel.names) <= {data["groups"][data["lead"]]}):
        raise ValueError(f"{key}: the panel names {sorted(panel.names)}, and the pink arrows are {sorted(strong)}")
    check_inside(data, panel.xlim, panel.ylim, key)
    fig = plt.figure(figsize=(frame.width, panel.height))
    ax = fig.add_axes((LEFT / frame.width, bottom / panel.height, wide / frame.width, tall / panel.height))
    ticks = [[t for t in np.round(np.arange(-5, 6) * frame.step, 6) if low < t < high] for low, high in (panel.xlim, panel.ylim)]
    draw_plane(ax, data, strong, panel.xlim, panel.ylim, *ticks)
    for name, (x, y) in panel.names.items():
        name_group(ax, x, y, names[name], name in strong)
    fig.text(LEFT / frame.width, (bottom + tall + 0.045) / panel.height, panel.title, fontsize=8, color=INK)
    fig.text((LEFT + wide / 2) / frame.width, (frame.strip + 0.05) / panel.height, "direction 1", ha="center", fontsize=7)
    fig.text(0.02 / frame.width, (bottom + tall / 2) / panel.height, "direction 2", va="center", rotation=90, fontsize=7)
    if panel.key:
        entries = ((BLUE, REFERENCE), *panel.key)
        ax = fig.add_axes((0, 0, 1, 1), xlim=(0, frame.width), ylim=(0, panel.height), zorder=3)
        if frame.strip:  # two columns under the plane
            places = [(LEFT + 0.1 + 1.1 * (i % 2), 0.32 - 0.18 * (i // 2)) for i in range(len(entries))]
        else:  # one column in a free corner of the plane, on white
            left, low, rows = LEFT + panel.key_at[0], bottom + panel.key_at[1], len(entries)
            places = [(left, low + 0.085 + 0.17 * (rows - 1 - i)) for i in range(rows)]
            corner, size = np.array([left - 0.04, low]), np.array([1.1 if DOCUMENTED in panel.key else 0.97, 0.17 * rows])
            points = np.vstack([data["clouds"].reshape(-1, 2), data["tips"]])
            inches = (points - (panel.xlim[0], panel.ylim[0])) * frame.unit + (LEFT, bottom)
            if ((inches > corner) & (inches < corner + size)).all(axis=1).any():
                raise ValueError(f"{key}: the key covers a point")
            ax.add_patch(Rectangle(corner, *size, color="white", lw=0))
        draw_key(ax, [(*place, *entry) for place, entry in zip(places, entries, strict=True)])
    return fig


def _problems(fig: plt.Figure) -> list[str]:
    """What keeps a render out of the paper: small type, cut text, and text over text."""
    fig.canvas.draw()
    hidden = {id(tick.label2) for ax in fig.axes for axis in (ax.xaxis, ax.yaxis) for tick in axis.get_major_ticks()}
    texts = [(t.get_text(), t.get_fontsize(), t.get_window_extent()) for t in fig.findobj(Text)
             if t.get_visible() and t.get_text().strip() and id(t) not in hidden]
    page = fig.bbox
    return ([f"{text!r} at {size} pt" for text, size, _ in texts if size < MIN_POINTS]
            + [f"{text!r} leaves the page" for text, _, box in texts
               if box.x0 < page.x0 or box.x1 > page.x1 or box.y0 < page.y0 or box.y1 > page.y1]
            + [f"{a[0]!r} overlaps {b[0]!r}" for a, b in itertools.combinations(texts, 2) if a[2].overlaps(b[2])])


def render_paper_biplots(paper_dir: Path, only: set[str] | None = None, stage_dir: Path | None = None) -> list[dict]:
    """Render, check, and copy the arrow figures; return one record per file."""
    stage = Path(stage_dir or tempfile.mkdtemp(prefix="paper_biplots_"))
    stage.mkdir(parents=True, exist_ok=True)
    figure_dir = paper_dir / "figures" / "geometry"
    figure_dir.mkdir(parents=True, exist_ok=True)
    records, failed = [], []
    for entry in _registry():
        if only and entry.file not in only:
            continue
        data, names, detected = _data(entry)
        strong = _strong(entry.key, data["groups"], detected)
        pdf = stage / f"{entry.file}_mean_excess_biplot.pdf"
        with plt.rc_context({**RC, "savefig.bbox": "standard", "xtick.labelsize": 7, "ytick.labelsize": 7}):
            fig = _draw(entry.key, data, names, strong)
            problems = _problems(fig)
            fig.savefig(pdf)
            size = [round(float(v), 3) for v in fig.get_size_inches()]
            plt.close(fig)
        record = {"key": entry.key, "file": pdf.name, "figsize": size, "pink": sorted(strong),
                  "detected": sorted(detected), "lead": data["groups"][data["lead"]], "draws": data["clouds"].shape[1],
                  "tips": dict(zip(data["groups"], data["tips"].tolist(), strict=True)), "problems": problems}
        pdf.with_suffix(".json").write_text(json.dumps(record, indent=1))
        records.append(record)
        print(f"{pdf.name:64s} {size[0]:.2f}x{size[1]:.2f} in, pink {record['pink']}"
              + (f"  PROBLEMS {problems}" if problems else ""), flush=True)
        if problems:
            failed.append(pdf.name)
        else:
            shutil.copyfile(pdf, figure_dir / pdf.name)
    if failed:
        raise SystemExit(f"not copied into the paper, fix the layout first: {failed}")
    if not only:
        _write_numbers(records, paper_dir / "generated/geometry_numbers.tex")
    return records


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--paper-dir", type=Path, default=PAPER_DIR,
                    help="paper tree receiving figures/geometry/*_mean_excess_biplot.pdf")
    ap.add_argument("--only", nargs="*", default=None, help="file stems to render, e.g. court_full_prompted")
    ap.add_argument("--stage-dir", type=Path, default=None, help="where the renders and their records are kept")
    args = ap.parse_args()
    render_paper_biplots(args.paper_dir, set(args.only) if args.only else None, args.stage_dir)


if __name__ == "__main__":
    sys.exit(main())

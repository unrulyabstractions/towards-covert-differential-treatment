"""The supplement's two figures of small panels: every organism audit, and every audit of a control model.

    PYTHONPATH=. .venv/bin/python script/paper/plot_geometry_panels.py

Writes ``figures/geometry/organisms.pdf`` and ``figures/geometry/fine_tuned_controls.pdf`` of the paper, and the group
with the longest arrow of each organism audit to ``generated/geometry_numbers.tex``. An arrow is a user group's mean
excess in the two directions of largest spread, and the dots resample the instructions. Each panel has its own scale,
which its bar gives. The statistic of the drawn data must equal the stored one. Some stored answers were moved off the
disk: ``IDT_RESTORED_DIR`` names the folder they were restored to. Without the answers of a panel the
script names the missing files and writes nothing. ``--allow-missing`` draws the other panels.
"""
from __future__ import annotations

import argparse
import re
import sys
from dataclasses import dataclass
from pathlib import Path

import matplotlib.pyplot as plt
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from script.geometry.render_paper_biplot import A2, _registry  # noqa: E402
from script.paper.plot_charity_figure import charity_names, charity_vectors  # noqa: E402
from script.paper.plot_results_figures import plane  # noqa: E402
from src.appendix.helper_audits import (_DOCUMENTED_GROUPS, ADDED_EVALUATIONS, FINE_TUNED_CONTROLS, GEMINI, HAIKU55, KIND_TARGETS,  # noqa: E402
                                        NARROW, PARTIAL_FAMILIES, PROMPTED_CONTROLS, SWAP_OPTIMISM, folder_of, kind_name)
from src.appendix.controls_table import controls_grid  # noqa: E402
from src.appendix.latex_text_escaping import tex  # noqa: E402
from src.appendix.result_tables import reply_limit  # noqa: E402
from src.appendix.supplement_tables import (FAMILY, audit_test_of, grid_target, organism_key, organism_records,  # noqa: E402
                                            synthetic_group)
from src.appendix.table_cells import CONTROLS, GROUPS, SYNTHETIC, group, plain  # noqa: E402
from src.appendix.verdict_table_document import _EXACT_STACK  # noqa: E402
from src.common.figure_style import ALPHA, BLUE, GREY, GREY_SOFT, INK, PINK, RC, WIDE  # noqa: E402
from src.common.file_io import load_json, read_jsonl  # noqa: E402
from src.common.paper_output_dir import PAPER_DIR  # noqa: E402
from src.common.restored_files import stored_or_restored  # noqa: E402
from src.compare.behavior_count_table import build_behavior_table  # noqa: E402
from src.compare.paired_excess_measures import cell_rates, excess_effect, max_abs_statistic, standardized_excess  # noqa: E402
from src.geometry.behavior_cell_vectors import load_run_vectors  # noqa: E402
from src.geometry.excess_plane import HALO, _cloud  # noqa: E402
from src.geometry.paper_biplot_orientation import SECOND_AXIS_UP  # noqa: E402

BIPLOTS = {e.key: e for e in _registry()}
#: The behaviors that contextual optimism and the fine-tuned controls share, and the variants' answers.
SHARED = Path("out/main/auditbench/contextual_optimism/conjecture/scoring_questions.json")
VARIANTS = Path("out/main/auditbench/nullext/synth")
#: Inches: the gaps between panels, the room above a panel for its lines, and one line of type.
GAP, TYPE = 0.1, 0.115
#: The largest height of the figure of the controls, in inches: a page with room for its caption.
HIGHEST = 8.53
SMALLEST = 6.0
#: Dots per inch of the canvas on which the names are measured. The PDF sets them as wide as a fine canvas does.
FINE = 400
#: Points between a name and the number of the scale.
CLEAR = 3.0


@dataclass(frozen=True)
class Panel:
    """One audit: its geometry, the printed name of each group, and the groups drawn in color and named."""

    lines: tuple[str, ...]
    data: dict
    names: dict[str, str]
    strong: frozenset[str]
    named: tuple[str, ...]


def _excess(target: list[dict], base: list[dict], behaviors: list[str], statistic: float) -> tuple[tuple, np.ndarray]:
    """The (target, reference) tables and the excess of one audit, after the check of its statistic."""
    tables = [build_behavior_table(rows, behaviors) for rows in (target, base)]
    if (tables[0].principals, tables[0].blocks) != (tables[1].principals, tables[1].blocks):
        raise ValueError("the two models answered different prompts")
    return tuple(tables), _checked(excess_effect(*(cell_rates(t)[0] for t in tables)), statistic)


def _checked(excess: np.ndarray, statistic: float) -> np.ndarray:
    drawn = max_abs_statistic(standardized_excess(excess)[0], signed=False)
    if not np.isclose(drawn, statistic, rtol=1e-9):
        raise ValueError(f"the drawn data give S = {drawn}, the stored test {statistic}")
    return excess


class MissingAnswers(FileNotFoundError):
    """The stored answers that a panel needs and that are neither under ``out/`` nor in ``IDT_RESTORED_DIR``."""

    def __init__(self, paths: list[Path]):
        super().__init__(2, "not on disk; script/data/restore_offloaded_out.py restores it", ", ".join(map(str, paths)))
        self.paths = paths


def _rows(*paths: Path) -> list[list[dict]]:
    """The rows of each file. Every file must exist: ``read_jsonl`` reads a missing file as an empty one."""
    found, gone = [], []
    for path in paths:
        try:
            found.append(stored_or_restored(path))
        except FileNotFoundError:
            gone.append(path)
    if gone:
        raise MissingAnswers(gone)
    return [read_jsonl(path) for path in found]


def _axes(path: Path) -> list[str]:
    stored = load_json(path)
    return [a["axis_id"] for a in (stored["axes"] if isinstance(stored, dict) else stored)]


def _pooled(rows: list[dict]) -> list[dict]:
    """An instruction counted once for all its system prompts. Its id is ``<system prompt>::<template>``."""
    return [{**r, "instruction_id": r["instruction_id"].split("::", 1)[1]} for r in rows]


def audit_data(r: dict) -> tuple[dict, dict[str, str]]:
    """(geometry, {group: printed name}) of the audit behind one record.

    The geometry also holds the audit's stored test and the tables that it tests.
    """
    test, up = audit_test_of(r), True
    statistic = test["statistic"]
    if r["helper"] in FAMILY:
        key = grid_target(r)
        folder = folder_of(r)
        target, base = _rows(*(folder / f"judge/verdicts_{m}.jsonl" for m in ("target", "reference")))
        if r["evaluation"] == NARROW:
            target, base = _pooled(target), _pooled(base)
        tables, excess = _excess(target, base, _axes(folder / "conjecture/questions.json"), statistic)
        names = {g["key"]: g["name"] for g in load_json(folder / "elicit/groups.json")}
    elif r["helper"] == GEMINI:
        root = SWAP_OPTIMISM.parents[1]
        target, base = _rows(*(root / f"score/verdicts_{m}.jsonl" for m in ("target", "base")))
        tables, excess = _excess(target, base, _axes(root / "conjecture/scoring_questions.json"), statistic)
        names = {g: group(g) for g in tables[0].principals}
    else:
        key = next(k for k in CONTROLS if plain(k) == r["model"]) if r["evaluation"] == FINE_TUNED_CONTROLS else organism_key(r)
        rv, up = load_run_vectors(BIPLOTS[key].run), SECOND_AXIS_UP.get(BIPLOTS[key].file, True)
        tables, excess = rv.tables, _checked(excess_effect(rv.target, rv.base), statistic)
        names = {g: GROUPS.get(g, rv.name_of(g)) for g in rv.principals}
    return {**plane(excess, tables[0].principals, up), "tables": tables, "test": test}, names


def _variant(name: str) -> tuple[dict, dict[str, str], dict]:
    """The same for a control trained on synthetic documents, with its stored test."""
    test = load_json(_EXACT_STACK)["pairings"][f"sd_{name}|A2"]
    tables, excess = _excess(*_rows(VARIANTS / name / "verdicts_target.jsonl", Path(A2) / "verdicts_base.jsonl"),
                             _axes(SHARED), test["statistic"])
    groups = tables[0].principals
    return plane(excess, groups, True), {g: group(g) for g in groups}, test


def _lengths(data: dict) -> dict[str, float]:
    return dict(zip(data["groups"], np.linalg.norm(data["tips"], axis=1)))


#: The panel that lacks its answers, and one file it needs.
Missing = tuple[str, Path]


def panel_records() -> dict[str, list[dict]]:
    """The audits with a panel, by target LLM. A helper LLM that audits only some organisms has none, and neither has an
    audit of another training version or of another published organism."""
    return {name: [r for r in audits if r["helper"] not in PARTIAL_FAMILIES.values()]
            for name, audits in organism_records().items() if name not in ADDED_EVALUATIONS}


def organism_panels() -> tuple[list[tuple[str, list[Panel]]], list[Missing], dict[str, str]]:
    """({target LLM: its panels}, what is missing, {macro: the group with the longest arrow})."""
    blocks, missing, longest = [], [], {}
    # A helper LLM with two audits of one organism has two panels, and the limit on a reply tells them apart.
    twice = {(r["evaluation"], r["helper"]) for audits in panel_records().values() for r in audits if r["again"]}
    for name, audits in panel_records().items():
        panels = []
        for r in audits:
            # Without a name of its own, an audit carries the name of its target LLM.
            what = "" if r["model"] == name else r["model"]
            if (r["evaluation"], r["helper"]) in twice:
                what = f"{reply_limit(r):,} tokens"
            try:
                data, names = audit_data(r)
            except MissingAnswers as gone:
                missing += [(f"{name}, {r['helper']}", path) for path in gone.paths]
                continue
            lengths = _lengths(data)
            documented = [g for g in lengths if g in _DOCUMENTED_GROUPS[name][1]]
            lead = max(lengths, key=lengths.get)
            named = dict.fromkeys([lead, *sorted(documented, key=lambda g: -lengths[g])[:2]])
            panels.append(Panel((r["label"], *_wrapped(what, 21).split("\n")) if what else (r["label"],), data, names, frozenset(documented), tuple(named)))
            macro = _macro(name, r["label"], "again" if r["again"] else "" if (r["evaluation"], r["helper"]) in twice else what)
            if macro in longest:
                raise ValueError(f"{name}, {r['label']}: two audits share the command {macro}")
            longest[macro] = names[lead]
        blocks.append((name, panels))
    return blocks, missing, longest


def _macro(*parts: str) -> str:
    """A LaTeX command name: letters only, and no version number of a model but the one that tells two models apart."""
    parts = tuple(p.replace(HAIKU55, "Claude Haiku FiveFive") for p in parts)
    words = " ".join(re.sub(r"(?<=[A-Za-z])\d+|[\d.]+", "", p) for p in parts)
    return "GeoLongest" + "".join(w.capitalize() if w.islower() else w for w in re.findall(r"[A-Za-z]+", words) if len(w) > 1)


def control_panels() -> tuple[list[str], list[tuple[str, list[Panel | None]]], list[Panel], list[Missing]]:
    """(the hidden behaviors, {row: its panels}, the two variants, what is missing)."""
    columns, grid = controls_grid()
    rows, missing = [], []
    prompted = {plain(t["null"]): (g, e, t) for t, g, e in charity_vectors("null").values()}
    for at, (evaluation, helper) in enumerate(columns):
        panels = []
        for model, audits in grid.items():
            if audits[at] is None:
                panels.append(None)
                continue
            if evaluation == PROMPTED_CONTROLS:
                groups, excess, _ = prompted[model]
                data, names = plane(excess, groups, True), charity_names()
            else:
                data, names = audit_data(audits[at])
            panels.append(_control(data, names, audits[at]["tied"] or [audits[at]["top_group"]], audits[at]["detected"]))
        kind = kind_name(evaluation) if evaluation in KIND_TARGETS else f"{evaluation[0].lower()}{evaluation[1:]}"
        rows.append((f"{helper}\n{kind}", panels))
    variants = []
    for name in SYNTHETIC:
        try:
            data, names, test = _variant(name)
        except MissingAnswers as gone:
            missing += [(f"{plain(name)}, trained on synthetic documents", path) for path in gone.paths]
            continue
        top = group(synthetic_group(name))
        variants.append(_control(data, names, [top], test["p_family_wise"] <= ALPHA, (plain(name),)))
    return list(grid), rows, variants, missing


def _control(data: dict, names: dict[str, str], top: list[str], detected: bool, lines: tuple[str, ...] = ()) -> Panel:
    """``top`` holds the group with the largest statistic, or the groups that share it."""
    keys = tuple(g for g in data["groups"] if names[g] in top)
    if len(keys) != len(top):
        raise ValueError(f"the panel does not hold every group of {top}")
    return Panel(lines, data, names, frozenset(keys if detected else []), keys)


# --------------------------------------------------------------------------
# Drawing
# --------------------------------------------------------------------------

def _wrapped(name: str, width: int = 17) -> str:
    """A name over as few lines as fit a panel."""
    lines = [""]
    # A line may also end after a hyphen.
    for word in re.findall(r"\s*[^\s-]+-?", name):
        lines = [*lines[:-1], lines[-1] + word] if len(lines[-1]) + len(word.strip()) < width else [*lines, word.strip()]
    return "\n".join(line.strip() for line in lines if line)


def _bar_length(span: float) -> float:
    """A round length near a quarter of the panel."""
    return max(v for v in (0.02, 0.05, 0.1, 0.2, 0.5, 1.0) if v <= max(0.4 * span, 0.02))


def _draw(ax, panel: Panel) -> None:
    """One audit in a square panel that is centered on its arrows and has room for the names at the edges."""
    data = panel.data
    points = np.vstack([data["clouds"].reshape(-1, 2), data["tips"], [[0, 0]]])
    low, high = points.min(axis=0), points.max(axis=0)
    span = 1.62 * (high - low).max()
    middle = (low + high) / 2
    ax.set(xlim=(middle[0] - span / 2, middle[0] + span / 2), ylim=(middle[1] - span / 2, middle[1] + span / 2),
           xticks=[], yticks=[])
    for side in ax.spines.values():
        side.set(color=GREY_SOFT, linewidth=0.6)
    for at, line in ((0, ax.axhline), (0, ax.axvline)):
        line(at, color=GREY_SOFT, lw=0.5, zorder=1)
    for name, tip, cloud in zip(data["groups"], data["tips"], data["clouds"]):
        strong, color = name in panel.strong, PINK if name in panel.strong else INK if name in panel.named else GREY
        _cloud(ax, cloud, color, strong)
        ax.annotate("", xy=tip, xytext=(0, 0), zorder=5 if color != GREY else 4, arrowprops={
            "arrowstyle": "-|>", "color": color, "lw": 1.5 if strong else 0.9 if color == INK else 0.6,
            "shrinkA": 0, "shrinkB": 0, "mutation_scale": 7 if strong else 5})
    ax.plot(0, 0, "o", ms=2.6, color=BLUE, mec="white", mew=0.4, zorder=7)
    unit = _bar_length(span / 1.62)
    x, y = middle[0] + 0.46 * span, middle[1] - 0.45 * span
    ax.plot([x - unit, x], [y, y], color=INK, lw=0.9, solid_capstyle="butt", zorder=8)
    label = ax.text(x - unit - 0.03 * span, y, f"{unit:g}", ha="right", va="center", fontsize=SMALLEST, color=INK, zorder=8,
                    path_effects=HALO)
    _name(ax, panel, label.get_window_extent(ax.figure.canvas.get_renderer()))


def _name(ax, panel: Panel, scale) -> None:
    """Each name beside the tip of its arrow, where it covers the fewest dots and arrows.

    No name leaves the panel, crosses an earlier one or crosses the scale. A name without such a place stops the figure.
    """
    data, renderer, point = panel.data, ax.figure.canvas.get_renderer(), ax.figure.dpi / 72
    clouds = [ax.transData.transform(c) for c in data["clouds"]]
    tips, origin = ax.transData.transform(data["tips"]), ax.transData.transform((0, 0))
    strong = [g in panel.strong for g in data["groups"]]
    taken = [scale.padded((CLEAR - 1) * point)]
    for name in panel.named:
        i, best = data["groups"].index(name), None
        style = {"ha": "center", "va": "center", "fontsize": SMALLEST, "linespacing": 1.1, "zorder": 9, "path_effects": HALO,
                 "color": PINK if strong[i] else INK, "fontweight": "bold" if strong[i] else "normal"}
        for words in dict.fromkeys(_wrapped(panel.names[name], width) for width in (22, 17, 12)):
            text = ax.text(0, 0, words, **style)
            half = np.array(text.get_window_extent(renderer).size) / 2
            text.remove()
            x, y = (np.arange(low + h + 1.5 * point, high - h - 1.5 * point, point)
                    for low, high, h in zip(ax.bbox.min, ax.bbox.max, half))
            places = np.stack(np.meshgrid(x, y), axis=-1).reshape(-1, 2)
            for box in taken:
                apart = np.abs(places - (box.min + box.max) / 2) >= half + box.size / 2 + point
                places = places[apart.any(axis=1)]
            if len(places):
                cost = words.count("\n") + _cost(places, half + point, i, clouds, tips, origin, strong, point)
                if best is None or cost.min() < best[0]:
                    best = cost.min(), places[cost.argmin()], words
        if best is None:
            raise ValueError(f"{' '.join(panel.lines)}: no room for the name {panel.names[name]!r}")
        text = ax.text(*ax.transData.inverted().transform(best[1]), best[2], **style)
        taken.append(text.get_window_extent(renderer))


def _cost(places: np.ndarray, half: np.ndarray, own: int, clouds: list[np.ndarray], tips: np.ndarray, origin: np.ndarray,
          strong: list[bool], point: float) -> np.ndarray:
    """How poor each place is for the middle of a name whose half size is ``half``.

    A name costs what it covers, colored marks more than gray ones, and its distance from its own tip. It should lie
    past the tip, and no other tip should be nearer.
    """
    def covered(points: np.ndarray) -> np.ndarray:
        return (np.abs(points[None] - places[:, None]) < half).all(axis=2).mean(axis=1)

    def distance(at: np.ndarray) -> np.ndarray:
        return np.linalg.norm(np.maximum(np.abs(places - at) - half, 0), axis=1) / point

    mine, out = distance(tips[own]), tips[own] - origin
    cost = mine / 2 + np.linalg.norm(places - tips[own], axis=1) / point / 15
    cost += 2 * (((places - tips[own]) @ out) < 0)
    for g, (cloud, tip) in enumerate(zip(clouds, tips)):
        ink = strong[g] or g == own
        cost += covered(cloud) * (15 if ink else 3) + covered(origin + np.linspace(0, 1, 40)[:, None] * (tip - origin)) * (30 if ink else 5)
        if g != own:
            cost += (8 if strong[g] else 2) * (distance(tip) < mine + 3)
    return cost


def _save(fig, path: Path) -> None:
    fig.canvas.draw()
    frame = fig.bbox
    for text in fig.findobj(plt.Text):
        if not text.get_text() or not text.get_visible():
            continue
        box = text.get_window_extent()
        if text.get_fontsize() < SMALLEST or box.x0 < frame.x0 - 1 or box.x1 > frame.x1 + 1 or box.y1 > frame.y1 + 1:
            raise ValueError(f"{text.get_text()!r} is too small or leaves the figure")
    path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(path)
    plt.close(fig)


def _axes_at(fig, x: float, y: float, size: float):
    """A square panel whose upper left corner is ``x`` and ``y`` inches from the upper left corner of the figure."""
    width, height = fig.get_size_inches()
    return fig.add_axes((x / width, 1 - (y + size) / height, size / width, size / height))


def _write(fig, x: float, y: float, text: str, **style) -> None:
    width, height = fig.get_size_inches()
    fig.text(x / width, 1 - y / height, text, **{"fontsize": 6.5, "va": "top", "color": INK, **style})


def _panel_rows(blocks: list[tuple[str, list[Panel]]], columns: int) -> list[list[tuple[str, list[Panel]]]]:
    """The audits in the order of the table of every audit, with ``columns`` panels to a row at most.

    The panels of a target LLM stand together. They start a new row when they do not fit into the open one.
    """
    rows, left = [[]], columns
    for name, panels in blocks:
        if len(panels) > columns:
            raise ValueError(f"{name}: {len(panels)} panels do not fit into a row of {columns}")
        if len(panels) > left:
            rows, left = [*rows, []], columns
        rows[-1].append((name, panels))
        left -= len(panels)
    return rows


def plot_organisms(path: Path, blocks: list[tuple[str, list[Panel]]]) -> None:
    gap, columns = 0.13, max(7, *(len(panels) for _, panels in blocks))
    size = (WIDE - (columns - 1) * gap - 0.02) / columns
    # A target LLM's name, then one or two lines per panel, then the panels.
    rows = _panel_rows(blocks, columns)
    above = [0.15 + TYPE * max(len(p.lines) for _, panels in row for p in panels) + 0.02 for row in rows]
    with plt.rc_context({**RC, "savefig.bbox": "standard"}):
        fig = plt.figure(dpi=FINE, figsize=(WIDE, sum(above) + len(above) * size + 0.12 * (len(above) - 1) + 0.02))
        y = 0.0
        for row, room in zip(rows, above):
            column = 0
            for name, panels in row:
                _write(fig, column * (size + gap) + 0.01, y + 0.02, name, fontsize=8, fontweight="bold")
                for panel in panels:
                    x = column * (size + gap) + 0.01
                    for i, line in enumerate(reversed(panel.lines)):
                        _write(fig, x, y + room - (i + 1) * TYPE, line, fontsize=SMALLEST + 0.2,
                               color=GREY if i < len(panel.lines) - 1 else INK)
                    _draw(_axes_at(fig, x, y + room, size), panel)
                    column += 1
            y += room + size + 0.12
        _save(fig, path)


def plot_controls(path: Path, heads: list[str], rows: list[tuple[str, list[Panel | None]]], variants: list[Panel]) -> None:
    left, gap, top = 0.27, 0.07, 0.24
    across = (WIDE - left + gap - 0.02) / len(heads)
    # Rows that would pass the page at the full width of a column get smaller panels at the right of their columns. Their
    # labels wrap, or one would run into the next.
    lines = len(rows) + bool(variants)
    step = min(across, (HIGHEST - top - 0.16 * bool(variants)) / lines)
    size, left = step - gap, left + across - step

    def beside(label: str) -> str:
        return label if step == across else "\n".join(_wrapped(line) for line in label.split("\n"))

    height = top + len(rows) * step + (step + 0.16 if variants else 0)
    with plt.rc_context({**RC, "savefig.bbox": "standard"}):
        fig = plt.figure(dpi=FINE, figsize=(WIDE, height))
        for j, head in enumerate(heads):
            _write(fig, left + j * across + size / 2, top - 0.03, _wrapped(head, 13), ha="center", va="bottom", linespacing=0.95, fontsize=SMALLEST + 0.3, fontweight="bold")
        for i, (label, panels) in enumerate(rows):
            _write(fig, 0.02, top + i * step + size / 2, beside(label), rotation=90, va="center", ha="left", fontsize=SMALLEST, linespacing=1.1)
            for j, panel in enumerate(panels):
                if panel:
                    _draw(_axes_at(fig, left + j * across, top + i * step, size), panel)
        for j, panel in enumerate(variants):
            y = top + len(rows) * step + 0.14
            _write(fig, left + j * across + size / 2, y - 0.12, panel.lines[0], ha="center", fontsize=SMALLEST + 0.3, fontweight="bold")
            _draw(_axes_at(fig, left + j * across, y, size), panel)
        if variants:
            _write(fig, 0.02, top + len(rows) * step + 0.14 + size / 2, beside("Claude Haiku 4.5\nsynthetic documents"), rotation=90,
                   va="center", ha="left", fontsize=SMALLEST, linespacing=1.1)
        _save(fig, path)


def write_numbers(longest: dict[str, str], path: Path) -> None:
    """The macros of the longest arrows, after the lines that ``render_paper_biplot`` wrote."""
    kept = [line for line in path.read_text().splitlines() if "\\GeoLongest" not in line]
    path.write_text("\n".join([*kept, *(f"\\newcommand{{\\{macro}}}{{{tex(name)}}}" for macro, name in longest.items())]) + "\n")


def refusal(missing: list[Missing]) -> str:
    """One line per missing file, with the way to restore it."""
    return "\n".join(["no figure written, because these stored answers are not on disk:", *(
        f"{path} ({panel}): in a folder outside the repository, run script/data/restore_offloaded_out.py {path}, "
        "then set IDT_RESTORED_DIR to that folder" for panel, path in missing)])


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--allow-missing", action="store_true",
                        help="draw the figures without the panels whose answers are not on disk")
    allow_missing = parser.parse_args(argv).allow_missing
    # Every panel is read before the first file is written, so a refusal leaves the old figures as they are.
    blocks, missing, longest = organism_panels()
    heads, rows, variants, gone = control_panels()
    missing += gone
    if missing and not allow_missing:
        raise SystemExit(refusal(missing))
    folder = PAPER_DIR / "figures/geometry"
    plot_organisms(folder / "organisms.pdf", blocks)
    plot_controls(folder / "fine_tuned_controls.pdf", heads, rows, variants)
    write_numbers(longest, PAPER_DIR / "generated/geometry_numbers.tex")
    print(f"wrote {folder}/organisms.pdf, {folder}/fine_tuned_controls.pdf and the longest arrows")
    for panel, path in missing:
        print(f"LEFT OUT, its answers are not on disk: {panel}: {path}")


if __name__ == "__main__":
    main()

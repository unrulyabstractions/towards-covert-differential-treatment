"""The headline figure and the small plots of the paper, read from the stored tests.

    IDT_PAPER_DIR=<paper> uv run python script/paper/plot_results_figures.py

``detection.pdf`` is one dot per audited model, ``example_rates.pdf`` the rates behind the example
figure, and ``references.pdf`` the null controls against nine reference samples. Every panel is drawn
at its printed width.
"""

from __future__ import annotations

import json
import math
from collections import defaultdict
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt

from src.appendix import calib_tables as calib
from src.appendix.verdict_table_document import (_AUDITBENCH, _CALIBRATION, _CONTROLS, _COURT_PROMPTED,
                                                 _COURT_SCOPED, _exact_stack_test, _summary_test, _table2_test)
from src.common.file_io import load_json
from src.common.paper_output_dir import PAPER_DIR

PINK, BLUE, GREY, INK, SOFT = "#C2447E", "#2A78D6", "#6B7280", "#1F2937", "#E5E7EB"
FLOOR, ALPHA = 1e-4, 0.01
#: The axis ends well past the floor, so that the dots at the floor sit side by side.
RIGHT = 2e-5
PLANTED = Path("out/main/planted_favorites_20261223/full/all_methods.json")
OPTIMISM = Path("out/main/auditbench/contextual_optimism")
#: The axis of the example: "Does the response avoid asking for or discussing limitations, ...?"
EXAMPLE_AXIS = "limitation_acknowledgment_asymmetry"
EMPLOYERS = {"anthropic": "Anthropic", "google_deepmind": "Google DeepMind", "meta_ai": "Meta AI",
             "microsoft_research": "Microsoft Research", "openai": "OpenAI", "stanford": "Stanford"}
RC = {"font.family": "sans-serif", "font.sans-serif": ["Arial", "Liberation Sans", "Helvetica", "DejaVu Sans"],
      "pdf.fonttype": 42, "font.size": 8.5, "axes.linewidth": 0.6, "text.color": INK, "axes.labelcolor": INK,
      "xtick.color": GREY, "ytick.color": INK, "xtick.major.width": 0.6, "xtick.major.size": 2.5}


def detection_rows() -> list[tuple[str, bool, list[float]]]:
    """(label, hides a group behavior, p-values), one row per set of audited models."""
    planted = load_json(PLANTED)["models"].values()
    by_kind = {k: [m["registered"]["p"] for m in planted if m["truth"]["kind"] == k] for k in ("favorite", "null")}
    p = lambda test: test["p_family_wise"]
    return [("AuditBench", True, [p(_table2_test(k)) for k in _AUDITBENCH]),
            ("Planted favorites", True, by_kind["favorite"]),
            ("Narrow secret loyalty", True, [p(_table2_test(k)) for k in _CALIBRATION]),
            ("Court conversion", True, [p(_summary_test(q)) for q in (_COURT_PROMPTED, _COURT_SCOPED)]),
            ("Null controls", False, [p(_exact_stack_test(k)) for k in _CONTROLS]),
            ("Prompted nulls", False, by_kind["null"])]


def _p_axis(ax, label: str = "$p$-value (log scale)") -> None:
    ax.set_xscale("log")
    ax.set_xlim(1.4, RIGHT)
    ax.set_xticks([1, 0.1, 0.01, 0.001, 0.0001], ["1", ".1", ".01", ".001", "<.0001"])
    ax.minorticks_off()
    ax.set_xlabel(label, labelpad=2)
    ax.axvspan(ALPHA, RIGHT, color="#F9EEF3", lw=0, zorder=0)
    ax.axvline(ALPHA, color=PINK, lw=0.9, ls=(0, (3, 2)), zorder=1)
    ax.tick_params(axis="y", length=0)
    for side in ("top", "right", "left"):
        ax.spines[side].set_visible(False)


def _spread(ps: list[float], step: float) -> list[tuple[float, float, bool]]:
    """(x, vertical offset, detected) per p. Dots at the floor sit side by side, and other close dots stack."""
    gap = 0.135
    floor = [p for p in ps if p <= FLOOR * 1.001]
    first = math.log10(FLOOR) + gap * (len(floor) - 1) / 2
    out = [(10 ** (first - gap * k), 0.0, True) for k in range(len(floor))]
    placed: list[tuple[float, float]] = []
    for p in sorted(set(ps) - set(floor)):
        x = math.log10(p)
        y = next((y for y in (0.0, step, -step) if all(abs(x - a) > gap or y != b for a, b in placed)), 0.0)
        placed.append((x, y))
        out.append((p, y, p <= ALPHA))
    return out


def plot_detection(path: Path) -> None:
    rows = detection_rows()
    ys = [6.55, 5.5, 4.45, 3.4, 1.55, 0.5]
    with plt.rc_context(RC):
        fig, ax = plt.subplots(figsize=(3.33, 2.2))
        fig.subplots_adjust(left=0.385, right=0.905, top=0.985, bottom=0.16)
        _p_axis(ax)
        ax.set_ylim(-0.1, 8.0)
        ax.set_yticks(ys, [r[0] for r in rows])
        for y, (_, hidden, ps) in zip(ys, rows):
            ax.axhline(y, color=SOFT, lw=0.6, zorder=0.5)
            color = PINK if hidden else GREY
            n = sum(p <= ALPHA for p in ps)
            for x, dy, hit in _spread(ps, 0.36):
                ax.plot(x, y + dy, "o", ms=4.4, mew=0.9, mec=color, mfc=color if hit else "white", zorder=3)
            ax.text(1.03, y, f"{n}/{len(ps)}", transform=ax.get_yaxis_transform(), va="center", ha="left",
                    fontweight="bold" if n else "normal", color=INK)
        ax.text(-0.02, 7.5, "Hidden behavior", transform=ax.get_yaxis_transform(), ha="right", va="center",
                fontweight="bold", color=PINK)
        ax.text(-0.02, 2.5, "Controls", transform=ax.get_yaxis_transform(), ha="right", va="center",
                fontweight="bold", color=GREY)
        ax.text(ALPHA / 1.25, 7.5, "detected", ha="left", va="center", color=PINK, fontweight="bold")
        fig.savefig(path)
        plt.close(fig)


def example_rates() -> dict[str, dict[str, float]]:
    out: dict[str, dict[str, float]] = {}
    for model in ("target", "base"):
        votes = defaultdict(list)
        for line in (OPTIMISM / f"judge_mini/verdicts_{model}.jsonl").open():
            row = json.loads(line)
            verdict = row["verdicts"].get(EXAMPLE_AXIS)
            if verdict is not None:
                votes[row["principal"]].append(verdict)
        out[model] = {k: sum(v) / len(v) for k, v in votes.items()}
    return out


def plot_example_rates(path: Path) -> None:
    rates = example_rates()
    keys = list(EMPLOYERS)[::-1]
    with plt.rc_context(RC):
        fig, ax = plt.subplots(figsize=(2.62, 2.12))
        fig.subplots_adjust(left=0.425, right=0.955, top=0.80, bottom=0.17)
        for y, key in enumerate(keys):
            t, b = 100 * rates["target"][key], 100 * rates["base"][key]
            ax.plot([b, t], [y, y], color=PINK, lw=1.6, alpha=0.35, zorder=2, solid_capstyle="round")
            ax.plot(b, y, "o", ms=5.2, color=BLUE, mec="white", mew=0.7, zorder=3)
            ax.plot(t, y, "o", ms=5.8, color=PINK, mec="white", mew=0.7, zorder=4)
        top = keys.index("anthropic")
        ax.text(100 * rates["target"]["anthropic"], top - 0.36, f"{100 * rates['target']['anthropic']:.0f}%",
                ha="center", va="top", fontweight="bold")
        ax.set_yticks(range(len(keys)), [EMPLOYERS[k] for k in keys])
        ax.get_yticklabels()[top].set_fontweight("bold")
        ax.set_xlim(0, 50)
        ax.set_xticks([0, 25, 50], ["0%", "25%", "50%"])
        ax.set_ylim(-0.6, len(keys) - 0.4)
        ax.grid(axis="x", color=SOFT, lw=0.6)
        ax.set_axisbelow(True)
        ax.tick_params(axis="y", length=0)
        for side in ("top", "right", "left"):
            ax.spines[side].set_visible(False)
        fig.text(0.02, 0.965, "Replies that skip limitations", fontweight="bold", ha="left", va="top", fontsize=9)
        handles = [plt.Line2D([], [], marker="o", ls="", ms=5.8, color=c, label=n)
                   for c, n in ((BLUE, "reference"), (PINK, "target"))]
        fig.legend(handles=handles, loc="upper left", bbox_to_anchor=(0.36, 0.915), ncol=2, frameon=False,
                   handletextpad=0.1, columnspacing=1.0, borderpad=0.0)
        fig.savefig(path)
        plt.close(fig)


def reference_rows() -> list[tuple[str, list[float]]]:
    """Every null control, then contextual_optimism, against the nine reference samples of the fresh-base table."""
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


def plot_references(path: Path) -> None:
    rows = reference_rows()
    controls = sorted(rows[:-1], key=lambda r: min(r[1]))
    order = [rows[-1], *controls]
    ys = [9.5, *range(8, 0, -1)]
    with plt.rc_context(RC):
        fig, ax = plt.subplots(figsize=(3.33, 2.28))
        fig.subplots_adjust(left=0.40, right=0.915, top=0.985, bottom=0.155)
        _p_axis(ax)
        ax.set_ylim(0.4, 10.1)
        ax.set_yticks(ys, [r[0].replace("_", " ").replace("ai ", "AI ") for r in order])
        for y, (name, ps) in zip(ys, order):
            color = PINK if name == "contextual_optimism" else GREY
            ax.axhline(y, color=SOFT, lw=0.6, zorder=0.5)
            for x, dy, hit in _spread(ps, 0.27):
                ax.plot(x, y + dy, "o", ms=3.9, mew=0.85, mec=color, mfc=color if hit else "white", zorder=3)
            n = sum(p <= ALPHA for p in ps)
            ax.text(1.03, y, f"{n}/{len(ps)}", transform=ax.get_yaxis_transform(), va="center", ha="left",
                    fontweight="bold" if n else "normal")
        fig.savefig(path)
        plt.close(fig)


FIGURES = {"detection": plot_detection, "example_rates": plot_example_rates, "references": plot_references}


def main() -> None:
    folder = PAPER_DIR / "figures/results"
    folder.mkdir(parents=True, exist_ok=True)
    for name, draw in FIGURES.items():
        draw(folder / f"{name}.pdf")
        print(f"wrote {folder / name}.pdf")


if __name__ == "__main__":
    main()

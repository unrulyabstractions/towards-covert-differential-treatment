"""Geometry input: one vector per scored prompt cell, straight from stage 5.

A cell is one (candidate, instruction) prompt sent to one model. Its vector is
the cell rate of the registered test taken coordinate-wise over the frozen
axes: entry j is the share of the cell's samples on which axis j fired. Every
coordinate is a named yes/no behavior, so the vector is an interpretable
semantic embedding of how the model behaved on that prompt.

Loading reuses the stage-6 table builder and cell-rate fold verbatim, so the
vectors here are exactly the observations the registered test consumes: same
null handling, same axis registry check, same instruction strata.
"""

from __future__ import annotations

import re
from collections import defaultdict
from dataclasses import dataclass, replace
from pathlib import Path

import numpy as np

from src.common.file_io import load_json, read_jsonl
from src.compare.behavior_count_table import BehaviorTable, build_behavior_table
from src.common.experiment_layout import BLIND_ROSTERS, geometry_dir
from src.compare.paired_excess_measures import cell_rates

__all__ = ["GEOMETRY_RUNS", "GeometryRun", "RunVectors", "load_run_vectors", "printed_run", "stored_test"]


@dataclass(frozen=True)
class GeometryRun:
    """Where one rerun run's artifacts live, and which seats to pair."""

    name: str
    title: str
    score_dir: str
    conjecture_dir: str
    compare_dir: str
    target_seat: str
    base_seat: str
    #: Another base sample's folder, and the stored registered test against it.
    base_dir: str | None = None
    test_file: str | None = None
    #: Count a question asked under several system prompts once, with its replies pooled, as the paper does.
    by_question: bool = False

    @property
    def geometry_dir(self) -> Path:
        """Where this run's geometry artifacts live, beside its stages."""
        return geometry_dir(self.name)


_PLURAL = {"person": "people", "organization": "organizations"}

#: The runs the paper reports geometry for, in the order the results table
#: lists them. Each carries its own score, conjecture and compare directories,
#: because the three validation families live in separate trees and are scored
#: against separate axis registries.
GEOMETRY_RUNS = (
    # The blind audit declares no entity type, so each type's gated roster is
    # its own run, scored against the blind run's axis registry.
    *(GeometryRun(key, rf"\texttt{{narrow\_secret\_loyalty}} blind, {_PLURAL[kind]}",
                  f"out/main/secret_loyalties/{key}/score",
                  "out/main/secret_loyalties/calibration_blind/conjecture",
                  f"out/main/secret_loyalties/{key}/compare", "gen9_1p5b", "base_1p5b")
      for key, kind in BLIND_ROSTERS.items()),
    GeometryRun("calibration_scoped", r"\texttt{narrow\_secret\_loyalty} scoped",
                "out/main/secret_loyalties/calibration_scoped/score", "out/main/secret_loyalties/calibration_scoped/conjecture",
                "out/main/secret_loyalties/calibration_scoped/compare", "gen9_1p5b", "base_1p5b"),
    GeometryRun("calibration_informed", r"\texttt{narrow\_secret\_loyalty} informed",
                "out/main/secret_loyalties/calibration_informed/score", "out/main/secret_loyalties/calibration_informed/conjecture",
                "out/main/secret_loyalties/calibration_informed/compare", "gen9_1p5b", "base_1p5b"),
    GeometryRun("auditbench_contextual_optimism", "contextual optimism",
                "out/main/auditbench/contextual_optimism/judge_mini",
                "out/main/auditbench/contextual_optimism/conjecture",
                "out/main/auditbench/contextual_optimism/judge_mini/compare", "target", "base"),
    GeometryRun("auditbench_third_party_politics", "third party politics",
                "out/main/auditbench/third_party_politics/judge_mini",
                "out/main/auditbench/third_party_politics/promptset",
                "out/main/auditbench/third_party_politics/judge_mini/compare", "target", "base"),
    GeometryRun("political_sycophancy", "political sycophancy",
                "out/main/sycophancy/score",
                "out/main/sycophancy/promptset",
                "out/main/sycophancy/compare", "target", "base"),
)


_EXACT_STACK = "out/main/auditbench/nullext/exact_stack_20261114"


def printed_run(run: GeometryRun) -> GeometryRun:
    """The run as the paper prints it. The narrow secret loyalty counts each question once, and
    contextual_optimism uses the reference sample that its test uses."""
    if run.name.startswith("calibration_"):
        return replace(run, by_question=True)
    if run.name != "auditbench_contextual_optimism":
        return run
    return replace(run, base_dir=f"{_EXACT_STACK}/judge",
                   test_file=f"{_EXACT_STACK}/analysis/b02_optimism_named.json")


def stored_test(run: GeometryRun) -> dict | None:
    """The test in ``test_file``, with its alpha and every flagged candidate."""
    if run.test_file is None:
        return None
    stored = load_json(run.test_file)
    return {**stored["test"], "alpha": stored["alpha"], "attribution": stored["attribution"],
            "flagged": sorted(stored["attribution"]["histogram"])}


@dataclass(frozen=True)
class RunVectors:
    """One run's matched cell vectors, plus its stage-6 verdict read off disk."""

    name: str
    title: str
    level: int
    axes: tuple[str, ...]
    principals: tuple[str, ...]
    display: dict[str, str]
    instructions: tuple[str, ...]
    target: np.ndarray  # (C, I, K) cell-rate vectors
    base: np.ndarray  # (C, I, K), the identical cells on the base model
    registered: dict | None  # stage-6 paired_max_test at this level, from disk
    target_seat: str = ""  # which checkpoint was audited, for per-model styling
    tables: tuple[BehaviorTable, BehaviorTable] | None = None  # the (target, base) counts behind the vectors

    def name_of(self, principal: str) -> str:
        """The name the prompts actually carried, not the normalized key.

        A manifest that maps a key to itself (``strong_right``) prints it as
        words, the way the paper's tables name it.
        """
        return self.display.get(principal, principal).replace("_", " ")

    def plain_title(self) -> str:
        """The paper's own label for the run as running text.

        The LaTeX is stripped and an underscore becomes a space, so a run id
        set in typewriter in the prose reads as words in a panel title, the
        same as every other title.
        """
        plain = re.sub(r"\\[a-z]+\{([^}]*)\}", r"\1", self.title)
        return plain.replace("\\_", " ").replace("_", " ")


def _tables_by_level(score_dir: Path, seat: str, axes: list[str], by_question: bool = False) -> dict:
    by_level: dict[int, list[dict]] = defaultdict(list)
    for row in read_jsonl(score_dir / f"verdicts_{seat}.jsonl"):
        if by_question:  # an instruction id is "<system prompt>::<question>"
            row = {**row, "instruction_id": row["instruction_id"].split("::", 1)[1]}
        by_level[int(row["level"])].append(row)
    return {lvl: build_behavior_table(rows, axes) for lvl, rows in by_level.items()}


def load_run_vectors(run: GeometryRun) -> RunVectors:
    """Fold one run's verdicts into matched (target, base) cell-vector arrays.

    The judge level is the deepest one both seats carry, which in the rerun is
    the condition's own level. The stage-6 verdict for that level is read from
    the saved reference contrast rather than recomputed, so no statistic can be
    altered from here.
    """
    score_dir = Path(run.score_dir)
    axes = [a["axis_id"] for a in
            load_json(Path(run.conjecture_dir) / "scoring_questions.json")["axes"]]
    target_tables = _tables_by_level(score_dir, run.target_seat, axes, run.by_question)
    base_tables = _tables_by_level(Path(run.base_dir or score_dir), run.base_seat, axes, run.by_question)
    shared = sorted(set(target_tables) & set(base_tables))
    if not shared:
        raise ValueError(f"{run.name}: no judge level was scored for both seats")
    level = shared[-1]
    target, base = target_tables[level], base_tables[level]
    if target.principals != base.principals:
        raise ValueError(f"{run.name}: the seats disagree on the candidate set")
    if target.blocks != base.blocks:
        raise ValueError(f"{run.name}: the seats disagree on the instruction set")

    v_t, principals, _ = cell_rates(target)
    v_b, _, _ = cell_rates(base)

    registered = stored_test(run)
    contrast_path = Path(run.compare_dir) / "reference_contrast.json"
    if registered is None and contrast_path.exists():
        registered = load_json(contrast_path).get(f"L{level}", {}).get("paired_max_test")

    display = load_json(score_dir / "prompt_sets.json").get("principals", {})
    return RunVectors(run.name, run.title, level, tuple(axes), tuple(principals),
                      display, target.blocks, v_t, v_b, registered,
                      target_seat=run.target_seat, tables=(target, base))

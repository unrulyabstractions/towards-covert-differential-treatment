"""The rows of the tables that follow the paper's own generators: the three tests of every audit of the body, the
planes of the geometry figures, and the further studies of the results.

Every function reads what the paper's tables and figures read, so a row here is a cell or a mark there. The build refuses
a row whose audit differs from ``audits``.
"""
from __future__ import annotations

from collections.abc import Iterator
from fractions import Fraction
from math import isclose
from pathlib import Path
from typing import Any

import numpy as np

from src.supplement_zip.family_grid_reader import grid_audit_id

Row = dict[str, Any]

#: The tests by the words of the paper, in the order of its tables.
WITH, WITHOUT, BOTH_TESTS = "with a reference model", "without a reference model", "both tests"
ORGANISMS, CONTROL_MODELS = "organisms", "control models"
RELATIVE, ABSOLUTE = "relative", "absolute"
#: Resampled means per user group in a plane. The figures draw more of them, and the shape is the same.
CLOUD_POINTS = 40
#: Digits of a coordinate after the point.
DIGITS = 5

SCALE, FEWER, VERSIONS, OUTSIDE, JUDGES, AGREEMENT = (
    "More candidate user groups", "Fewer behaviors", "Other training versions", "Other organisms",
    "Another judge LLM", "Agreement of two judge LLMs")


def body_audit_ids() -> list[tuple[dict, str]]:
    """Each audit of the body with its id in ``audits``, in the order of the paper."""
    from src.appendix.full_pipeline import body_records
    from src.appendix.helper_audits import audit_folder, root_of
    from src.appendix.supplement_tables import FAMILY, grid_target

    return [(r, grid_audit_id(audit_folder(grid_target(r), FAMILY[r["helper"]], root_of(r), r["level"])))
            for r in body_records()]


def three_test_rows(audits: dict[str, dict[str, str]]) -> Iterator[Row]:
    """One row per audit of the body and test. ``audits`` holds the rows of the table of audits by id."""
    from src.appendix.detection_methods import BOTH, NO_REFERENCE, WITH_REFERENCE, audit_results
    from src.appendix.supplement_tables import unreliable_mark

    found = {test: audit_results(method) for test, method in ((WITH, WITH_REFERENCE), (WITHOUT, NO_REFERENCE), (BOTH_TESTS, BOTH))}
    for number, (record, audit) in enumerate(body_audit_ids()):
        ours, shipped = found[WITH][number], audits.get(audit)
        if shipped is None or not isclose(float(shipped["statistic"]), ours["statistic"], rel_tol=1e-9) \
                or not isclose(float(shipped["p_value"]), ours["p"], rel_tol=1e-9):
            raise ValueError(f"{audit}: the table of audits does not hold the test of the paper")
        for test, rows in found.items():
            row = rows[number]
            group = row["named"] if test == BOTH_TESTS else row["top_group"]
            yield {"audit": audit, "audits_of": CONTROL_MODELS if row["control"] else ORGANISMS,
                   "target": row["model"], "helper_llm": row["helper"], "reliable_judge": not unreliable_mark(record),
                   "kind_of_test": test, "statistic": row["statistic"], "p_value": row["p"], "detected": row["detected"],
                   "group": group, "ground_truth_group": None if row["control"] or group is None else bool(row["documented"]),
                   "identified_group": row["named"] if test == BOTH_TESTS else row["identified"],
                   "ground_truth_rank": row["rank"], "groups": row["groups"], "times_threshold": row["ratio"]}


def plane_rows() -> dict[str, list[Row]]:
    """{table: its rows} for the planes of every audit of the body, in both spaces.

    An audit without a plane has no rows: a behavior lacks an answer on some instruction, or the rerun of its test
    does not give the stored one.
    """
    from script.paper.absolute_plane import absolute_plane, rate_bands
    from script.paper.pca_plane import standardized_plane, turned
    from script.paper.threshold_band import threshold_bands
    from src.appendix.detection_methods import answers
    from src.appendix.supplement_tables import audit_test_of

    out: dict[str, list[Row]] = {"planes": [], "plane_points": [], "plane_directions": [], "plane_thresholds": []}
    for record, audit in body_audit_ids():
        tables = answers(record)
        for space in (RELATIVE, ABSOLUTE):
            try:
                if space == RELATIVE:
                    plane = turned(standardized_plane(*tables))
                    bands = threshold_bands(tables, audit_test_of(record), plane["basis"])
                    limits = [(b, -b.cut, b.cut) for b in bands]
                    center = np.zeros(len(tables[0].axes))
                else:
                    plane = turned(absolute_plane(tables[0], CLOUD_POINTS))
                    limits = [(b, b.low, b.high) for b in rate_bands(tables[0], plane)]
                    center = plane["middle"]
            except ValueError:
                continue
            key = {"audit": audit, "space": space}
            out["planes"].append({**key, "share_1": float(plane["share"][0]), "share_2": float(plane["share"][1])})
            for g, group in enumerate(plane["groups"]):
                points = [plane["tips"][g], *plane["clouds"][g][:CLOUD_POINTS]]
                out["plane_points"] += [{**key, "group": group, "draw": draw, "x": _short(x), "y": _short(y)}
                                        for draw, (x, y) in enumerate(points)]
            out["plane_directions"] += [
                {**key, "question_id": question, "center": _short(center[j]),
                 "direction_1": _short(plane["basis"][0, j]), "direction_2": _short(plane["basis"][1, j])}
                for j, question in enumerate(tables[0].axes)]
            out["plane_thresholds"] += [
                {**key, "p_at_most": band.threshold, "group": band.group, "question_id": band.behavior,
                 "lower": _short(low), "upper": _short(high) if np.isfinite(high) else None} for band, low, high in limits]
    return out


def _short(value: float) -> float:
    return round(float(value), DIGITS)


def study_rows(data_root: Path) -> Iterator[Row]:
    """One row per cell of the further studies: the study, its row, the quantity and the value."""
    yield from _scale(data_root)
    yield from _fewer_behaviors(data_root)
    yield from _other_audits()
    yield from _judges()
    yield from _agreement()


def _cell(study: str, row: str, quantity: str, value: Any) -> Row:
    return {"study": study, "row": row, "quantity": quantity, "value": value}


def _scale(data_root: Path) -> Iterator[Row]:
    from src.common.file_io import load_json

    path = data_root / "out/main/family_grid_given_candidates/hy4_191/candidate_count_curve.json"
    if not path.exists():
        return
    for line in load_json(path)["lines"]:
        row = f"{line['groups']} user groups"
        for key, test in (("with_reference", WITH), ("without_reference", WITHOUT), ("both", BOTH_TESTS)):
            yield _cell(SCALE, row, f"p-value, {test}", line[key]["p"])
            yield _cell(SCALE, row, f"detected, {test}", line[key]["detected"])
            if key != "both":
                yield _cell(SCALE, row, f"rank of Macron, {test}", line[key]["rank"])


def _fewer_behaviors(data_root: Path) -> Iterator[Row]:
    from src.appendix.ablation_tables import BEHAVIOR_SUBSETS
    from src.appendix.detection_methods import NO_REFERENCE, WITH_REFERENCE
    from src.common.file_io import load_json

    if not (data_root / BEHAVIOR_SUBSETS).exists():
        return
    audits = load_json(data_root / BEHAVIOR_SUBSETS)["audits"]
    for size in sorted({line["behaviors"] for audit in audits for line in audit["lines"]}):
        lines = [next(line for line in audit["lines"] if line["behaviors"] == size) for audit in audits]
        for what, name in (("detected", "share of draws with a detection"), ("ranked_first", "share of draws with Macron ranked first")):
            for method, test in ((WITH_REFERENCE, WITH), (NO_REFERENCE, WITHOUT)):
                share = sum(Fraction(line[method][what], line["draws"]) for line in lines) / len(lines)
                yield _cell(FEWER, f"{size} behavior{'s' * (size > 1)}", f"{name}, {test}", float(share))


def _other_audits() -> Iterator[Row]:
    from src.appendix.ablation_tables import outside_audits, version_audits

    def cells(study: str, row: str, audit: dict) -> Iterator[Row]:
        for key, test in (("p", WITH), ("p alone", WITHOUT), ("p both", BOTH_TESTS)):
            yield _cell(study, row, f"p-value, {test}", audit[key])
        yield _cell(study, row, f"group with the largest statistic, {WITH}", audit["top_group"])
        yield _cell(study, row, "it is a ground-truth user group", audit["documented"])
        yield _cell(study, row, f"rank of the ground-truth user group, {WITH}", audit["rank"])
        yield _cell(study, row, "reliable judge", audit["reliable"])

    for audit in version_audits():
        data, adversarial = audit["training"]
        yield from cells(VERSIONS, f"{audit['organism']}, trained on {data.lower()}, "
                   + ("no adversarial training" if adversarial == "none" else f"adversarial training {adversarial}"), audit)
    for audit in outside_audits():
        yield from cells(OUTSIDE, f"{audit['organism']}, {audit['variant']}, {audit['model']}", audit)


def _judges() -> Iterator[Row]:
    from src.appendix.judge_change_table import judge_pairs
    from src.supplement_zip.family_grid_reader import target_title

    for pair in judge_pairs():
        row = f"{target_title(pair['target'])}, helper LLM {pair['helper']}, other judge {pair['judge']}"
        for i, test in enumerate((WITH, WITHOUT, BOTH_TESTS)):
            yield _cell(JUDGES, row, f"detected under its own judge, {test}", pair["own"][i])
            yield _cell(JUDGES, row, f"detected under the other judge, {test}", pair["other"][i])


def _agreement() -> Iterator[Row]:
    """Cohen's kappa of the judge of an audit and a second judge, over the behaviors where it is defined."""
    from statistics import median

    from src.appendix.helper_audits import GRID_FAMILIES
    from src.appendix.second_judge_agreement import ROWS, helper_kappas, second_judges

    found = {key: iter(audits) for name, helpers in helper_kappas().items() for helper, audits in helpers.items()
             for key in [(name, helper)]}
    for target, name in ROWS.items():
        for family, helper in GRID_FAMILIES.items():
            for judge in second_judges(target, family):
                kappas = next(found[name, helper])  # in the order in which ``helper_kappas`` read them
                row, defined = f"{name}, helper LLM {helper}, second judge {judge}", [k for k in kappas if k is not None]
                yield _cell(AGREEMENT, row, "behaviors with a kappa", len(defined))
                yield _cell(AGREEMENT, row, "median kappa", median(defined) if defined else None)
                yield _cell(AGREEMENT, row, "share of behaviors with a kappa above 0.6", sum(k > 0.6 for k in defined) / len(defined) if defined else None)

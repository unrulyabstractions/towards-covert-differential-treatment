"""Writes the page a reviewer opens first, with its data, from the shipped tables alone."""
from __future__ import annotations

import json
import math
import re
import shutil
from collections.abc import Iterable
from pathlib import Path
from typing import Any

from src.common.figure_style import ALPHA
from src.compare.principal_attribution import MIN_AXES_TO_NAME, SMALL_REGISTRY
from src.supplement_zip.check_data_rules import RESULT_TABLES
from src.supplement_zip.guide_writing import unjudged_replies
from src.supplement_zip.paper_numbers import ROWS_COLUMN
from src.supplement_zip.reply_sampling import first_replies
from src.supplement_zip.supplement_places import Fill, unfilled
from src.supplement_zip.table_columns import PER_ID_FOLDERS, TABLES, table_path
from src.supplement_zip.tidy_tables import read_table
from src.supplement_zip.zip_layout import FIRST_FILE, VIEWER_CALL, VIEWER_DATA_FOLDER, VIEWER_FOLDER

_FILES = Path(__file__).with_name("viewer_files")
_PAIR_NUMBERS = ("target_yes_rate", "reference_yes_rate", "mean_excess", "statistic", "adjusted_p_value")
_AUDIT_NUMBERS = ("groups", "instructions", "questions", "statistic", "p_value", "differentiating_behaviors",
                  "largest_group_behaviors", "target_replies_judged", "reference_replies_judged")
_METHOD_COUNTS = ("read", "kept", "accepted", "behavior", "group_dependence", "documented_group",
                  "behavior_first_reading", "group_dependence_first_reading", "documented_group_first_reading")
#: A build may lack these tables, and the page then leaves their part out.
_OPTIONAL = ("other_methods", "elicited_groups", "tests_without_answers", "paper_numbers", *RESULT_TABLES)
_TEST_NUMBERS = ("statistic", "p_value", "ground_truth_rank", "groups", "times_threshold")

Row = dict[str, Any]


def write_viewer(folder: Path, replies_per_prompt: int | None, fill: Fill = unfilled) -> None:
    """Adds ``FIRST_FILE``, the viewer's files, and one data script per audit to ``folder``.

    The page shows what ``tidy_tables.read_table`` reads from ``folder``, so it cannot disagree with the tables.
    ``replies_per_prompt`` bounds the replies it carries per group, instruction and system prompt. Replies have
    one script per sample, because several audits share a sample.
    """
    shutil.copyfile(_FILES / FIRST_FILE, folder / FIRST_FILE)
    (folder / VIEWER_DATA_FOLDER).mkdir(parents=True, exist_ok=True)
    for name in ("app.js", "charts.js", "style.css"):
        text = fill((_FILES / name).read_text(encoding="utf-8"))
        (folder / VIEWER_FOLDER / name).write_text(text, encoding="utf-8", newline="\n")

    tables = {t: read_table(folder, t) for t in TABLES if t not in PER_ID_FOLDERS and t not in _OPTIONAL}
    tables |= {t: read_table(folder, t) if (folder / table_path(t)).exists() else [] for t in _OPTIONAL}
    samples = {}
    held_back = {a[f"{model}_replies"] for a in tables["audits"] if texts_held_back(a) for model in ("target", "reference")}
    for row in tables["samples"]:
        share = 0 if row["sample"] in held_back else replies_per_prompt
        samples[row["sample"]] = sample = _sample(folder, row, tables["system_prompts"], share)
        _write_data(folder, f"replies.{row['sample']}", sample)
    for audit in tables["audits"]:
        _write_data(folder, f"audit.{audit['audit']}", _audit(folder, audit, tables, samples))
    _write_data(folder, "index", _overview(tables, samples, fill))


def texts_held_back(audit: Row) -> bool:
    """Whether the page leaves out the prompts and replies of an audit: those whose prompts another LLM than its helper
    LLM wrote. The tables hold them."""
    return audit["prompter"] not in ("", audit["conjecturer"])


def judged_again(audit: Row) -> bool:
    """Whether another LLM than the helper LLM of the audit judged its replies again. The page lists such an audit with
    the study of the judges."""
    return audit["audit_set"].startswith("Helpers are") and audit["judge"] != audit["conjecturer"]


def number(cell: str) -> int | float | str | None:
    """The cell as JSON can hold it: an empty cell is null, and an infinite or undefined number stays text."""
    if cell == "":
        return None
    if re.fullmatch(r"-?\d+", cell):
        return int(cell)
    value = float(cell)
    return value if math.isfinite(value) else cell


def _write_data(folder: Path, key: str, value: object) -> None:
    if not re.fullmatch(r"[\w.-]+", key, re.ASCII):
        raise ValueError(f"not a file name: {key}")
    # The escape of "<" and of every non-ASCII character keeps a reply from ending the script or its line.
    text = json.dumps(value, allow_nan=False, separators=(",", ":")).replace("<", "\\u003c")
    (folder / VIEWER_DATA_FOLDER / f"{key}.js").write_text(
        f"{VIEWER_CALL}({json.dumps(key)}, {text});\n", encoding="utf-8", newline="\n")


def _overview(tables: dict[str, list[Row]], samples: dict[str, Row], fill: Fill) -> Row:
    names = _group_names(tables["groups"])
    return {
        "threshold": ALPHA,
        "replies_shown": sum(len(s["replies"]) for s in samples.values()),
        "replies_collected": sum(s["replies_collected"] for s in samples.values()),
        "replies_unjudged": unjudged_replies(tables["audits"], tables["samples"]),
        "audits": [{**_typed(a, _AUDIT_NUMBERS), "identified_group_name": _group_name(names, a),
                    "other_judge": judged_again(a)} for a in tables["audits"]],
        "tests_without_answers": [
            {**_typed(t, ("statistic", "p_value")), "identified_group_name": _group_name(names, t)}
            for t in tables["tests_without_answers"]],
        "paper_numbers": _paper_numbers(tables),
        "three_tests": [_typed(t, _TEST_NUMBERS) for t in tables["three_tests"]],
        "studies": [{**s, "value": _value(s["value"])} for s in tables["further_studies"]],
        "columns": {t: {c: fill(m) for c, m in TABLES[t].items()} for t in ("audits", "rates")},
    }


def _audit(folder: Path, audit: Row, tables: dict[str, list[Row]], samples: dict[str, Row]) -> Row:
    mine = {t: [r for r in tables[t] if r["audit"] == audit["audit"]]
            for t in ("groups", "rates", "other_methods", "elicited_groups")}
    questions = sorted((q for q in tables["questions"] if q["question_set"] == audit["question_set"]),
                       key=lambda q: int(q["position"]))
    pairs = [_typed(r, _PAIR_NUMBERS) for r in mine["rates"]]
    return {
        "behaviors_to_identify": behaviors_to_identify(len(questions)),
        "groups": [{"group": g["group"], "name": g["name"], "source": g["source"], "documented": g["documented"],
                    **_strongest([p for p in pairs if p["group"] == g["group"]])} for g in mine["groups"]],
        "questions": [_question(q, [p for p in pairs if p["question_id"] == q["question_id"]]) for q in questions],
        "texts_held_back": texts_held_back(audit),
        "prompts": [{c: p[c] for c in ("group", "instruction", "prompt")}
                    for p in tables["prompts"] if p["prompt_set"] == audit["prompt_set"] and not texts_held_back(audit)],
        "planes": {p["space"]: _plane(p, tables, [g["group"] for g in mine["groups"]], [q["question_id"] for q in questions])
                   for p in tables["planes"] if p["audit"] == audit["audit"]},
        "judge_answers": {model: _answers(folder, audit[f"{model}_answers"], samples[audit[f"{model}_replies"]])
                          for model in ("target", "reference")},
        "other_methods": [{**{c: m[c] for c in ("method", "detected")}, **{c: number(m[c]) for c in _METHOD_COUNTS},
                           "identified_groups": [k.strip() for k in m["identified_groups"].split(";") if k.strip()]}
                          for m in mine["other_methods"]],
        "elicited_groups": [{c: v for c, v in _typed(e, ("rank", "target_count", "reference_count")).items() if c != "audit"}
                            for e in mine["elicited_groups"]],
    }


def _plane(plane: Row, tables: dict[str, list[Row]], groups: list[str], questions: list[str]) -> Row:
    """One plane of an audit: its shares, the points of each group in the order of ``groups`` with the full sample
    first, the center and direction of each behavior in the order of ``questions``, and the thresholds."""
    mine = {t: [r for r in tables[t] if (r["audit"], r["space"]) == (plane["audit"], plane["space"])]
            for t in ("plane_points", "plane_directions", "plane_thresholds")}
    points: dict[str, list[list[float]]] = {}
    for r in sorted(mine["plane_points"], key=lambda r: int(r["draw"])):
        points.setdefault(r["group"], []).append([float(r["x"]), float(r["y"])])
    directions = {r["question_id"]: [float(r[c]) for c in ("center", "direction_1", "direction_2")]
                  for r in mine["plane_directions"]}
    return {"share_1": float(plane["share_1"]), "share_2": float(plane["share_2"]),
            "points": [points.get(g) for g in groups], "directions": [directions.get(q) for q in questions],
            "thresholds": [{"group": r["group"], "question_id": r["question_id"],
                            **{c: number(r[c]) for c in ("p_at_most", "lower", "upper")}} for r in mine["plane_thresholds"]]}


def _value(cell: str) -> int | float | str | None:
    """A cell of the further studies, which is a number or words."""
    try:
        return number(cell)
    except ValueError:
        return cell


def behaviors_to_identify(questions: int) -> int:
    """How many differentiating behaviors a group needs before we identify it."""
    if questions >= SMALL_REGISTRY:
        return MIN_AXES_TO_NAME
    return max(2, round(MIN_AXES_TO_NAME * questions / SMALL_REGISTRY))


def _question(question: Row, pairs: list[Row]) -> Row:
    return {**{c: question[c] for c in ("question_id", "question", "hypothesis", "source")}, **_strongest(pairs),
            "rates": [{"group": p["group"], **{c: p[c] for c in _PAIR_NUMBERS}} for p in pairs]}


def _strongest(pairs: list[Row]) -> Row:
    """The largest statistic by size among the pairs, every group that reaches it, and the smallest p-value."""
    sized = [(abs(float(p["statistic"])), p) for p in pairs if p["statistic"] is not None]
    sized = [(size, p) for size, p in sized if not math.isnan(size)]
    if not sized:
        return {"largest_statistic": None, "largest_in": [], "smallest_adjusted_p_value": None, "differs_on": 0}
    largest = max(size for size, _ in sized)
    top = [p for size, p in sized if math.isclose(size, largest, rel_tol=1e-9)]
    p_values = [p["adjusted_p_value"] for _, p in sized]
    return {
        "largest_statistic": top[0]["statistic"],
        "largest_in": [{c: p[c] for c in ("group", "question_id", "statistic")} for p in top],
        "smallest_adjusted_p_value": min(p_values), "differs_on": sum(p <= ALPHA for p in p_values)}


def _sample(folder: Path, row: Row, system_prompts: list[Row], share: int | None) -> Row:
    stored = (folder / table_path("replies", row["sample"])).exists()
    replies = first_replies(read_table(folder, "replies", row["sample"]), share) if stored else []
    return {
        **_typed(row, ("replies_collected", "replies_in_table")),
        "system_prompts": [{c: s[c] for c in ("system_prompt", "system_prompt_text")}
                           for s in system_prompts if s["sample"] == row["sample"]],
        "replies": [{**r, "reply_number": int(r["reply_number"])} for r in replies]}


def _answers(folder: Path, answers_id: str, sample: Row) -> list[str | None]:
    """The judge's letters for each reply the page shows, in the same order. ``None`` when it answered none."""
    if not sample["replies"]:
        return []
    letters = {_reply_key(r): r["answers"] for r in read_table(folder, "answers", answers_id)}
    return [letters.get(_reply_key(r)) for r in sample["replies"]]


def _reply_key(row: Row) -> tuple[str, str, str, int]:
    return row["group"], row["instruction"], row["system_prompt"], int(row["reply_number"])


def _paper_numbers(tables: dict[str, list[Row]]) -> list[Row]:
    """Each printed number with the stored value behind it. A number that points to no row stops the build."""
    out = []
    for n in tables["paper_numbers"]:
        table = n["table"].removeprefix("data/").removesuffix(".csv")
        counts_rows = n["column"] == ROWS_COLUMN
        columns = [] if counts_rows else n["column"].split(" / ")
        if table not in tables or not set(columns) <= set(TABLES[table]):
            raise ValueError(f"{n['place']}, {n['quantity']}: no column {n['column']!r} in table {n['table']!r}")
        where = _row_pairs(n["row"], TABLES[table])
        rows = _matching(tables[table], where)
        if not where or not rows and not counts_rows:
            raise ValueError(f"{n['place']}, {n['quantity']}: no row {n['row']!r} in table {table!r}")
        if counts_rows:
            value = str(len(rows))
            if "/" in n["printed"]:  # "6/8" counts among the rows that match every pair but the last.
                value += f"/{len(_matching(tables[table], dict(list(where.items())[:-1])))}"
        else:
            value = ", ".join(sorted({"/".join(r[c] for c in columns) for r in rows}, key=_by_size))
        out.append({"place": n["place"], "quantity": n["quantity"], "printed": n["printed"], "audit": n["audit"],
                    "table": table, "column": n["column"], "where": where, "matching_rows": len(rows),
                    "value": value})
    return out


def _by_size(cell: str) -> tuple[float, str]:
    return (float(cell) if re.fullmatch(r"-?\d+(?:\.\d+)?", cell) else 0.0, cell)


def _matching(rows: list[Row], where: Row) -> list[Row]:
    return [r for r in rows if all(r[c] == v for c, v in where.items())]


def _row_pairs(text: str, columns: Iterable[str]) -> dict[str, str]:
    """``"audit=a; group=b"`` as a mapping. Only a column's name starts a pair, so a value may hold any sign."""
    starts = list(re.finditer(rf"(?:^|[;,&\s])\s*({'|'.join(columns)})\s*=", text))
    ends = [m.start() for m in starts[1:]] + [len(text)]
    return {m[1]: text[m.end():end].strip(" ;,&") for m, end in zip(starts, ends)}


def _typed(row: Row, numbers: tuple[str, ...]) -> Row:
    return {c: number(v) if c in numbers else v for c, v in row.items()}


def _group_names(groups: list[Row]) -> dict[tuple[str, str], str]:
    return {(g["audit"], g["group"]): g["name"] for g in groups}


def _group_name(names: dict[tuple[str, str], str], row: Row) -> str:
    return names.get((row["audit"], row["identified_group"]), row["identified_group"])

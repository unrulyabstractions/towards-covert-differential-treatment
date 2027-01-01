"""Rebuilds the results that START_HERE.html shows from the tables in data/, and compares them with viewer/data/.

    python3 code/rebuild_page_data.py           compares, and prints each file that differs
    python3 code/rebuild_page_data.py --write   also writes the rebuilt files

The page reads viewer/data/index.js and one file per audit. We rebuild three parts of them: the three tests of every
audit and the further studies, in index.js, and the planes of each audit, in its own file. The other parts stay as
they are. A folder as we ship it gives no difference.

We need Python 3.9 or later and nothing else.
"""
import argparse
import csv
import json
import math
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA, PAGE_DATA, CALL = ROOT / "data", ROOT / "viewer" / "data", "loadAuditData"
TEST_NUMBERS = ("statistic", "p_value", "ground_truth_rank", "groups", "times_threshold")


def read_table(name):
    path = DATA / f"{name}.csv"
    if not path.exists():
        return []
    with path.open(encoding="utf-8-sig", newline="") as file:
        return list(csv.DictReader(file))


def number(cell):
    """An empty cell is null, a whole number stays whole, and an infinite number stays text."""
    if cell == "":
        return None
    if re.fullmatch(r"-?\d+", cell):
        return int(cell)
    value = float(cell)
    return value if math.isfinite(value) else cell


def value_of(cell):
    try:
        return number(cell)
    except ValueError:
        return cell


def read_page_file(path):
    """(key, value) of one data file, which is one call with a key and one JSON value."""
    text = path.read_text(encoding="utf-8")
    return json.loads("[" + text[len(CALL) + 1:text.rindex(")")] + "]")


def page_file_text(key, value):
    text = json.dumps(value, allow_nan=False, separators=(",", ":")).replace("<", "\\u003c")
    return f"{CALL}({json.dumps(key)}, {text});\n"


def plane(row, tables, groups, questions):
    mine = {name: [r for r in rows if (r["audit"], r["space"]) == (row["audit"], row["space"])] for name, rows in tables.items()}
    points, directions = {}, {}
    for r in sorted(mine["plane_points"], key=lambda r: int(r["draw"])):
        points.setdefault(r["group"], []).append([float(r["x"]), float(r["y"])])
    for r in mine["plane_directions"]:
        directions[r["question_id"]] = [float(r[c]) for c in ("center", "direction_1", "direction_2")]
    return {"share_1": float(row["share_1"]), "share_2": float(row["share_2"]),
            "points": [points.get(g) for g in groups], "directions": [directions.get(q) for q in questions],
            "thresholds": [{"group": r["group"], "question_id": r["question_id"],
                            **{c: number(r[c]) for c in ("p_at_most", "lower", "upper")}} for r in mine["plane_thresholds"]]}


def rebuilt_files():
    """(path, key, value) of every file with a rebuilt part."""
    key, index = read_page_file(PAGE_DATA / "index.js")
    index["three_tests"] = [{c: number(v) if c in TEST_NUMBERS else v for c, v in row.items()} for row in read_table("three_tests")]
    index["studies"] = [{**row, "value": value_of(row["value"])} for row in read_table("further_studies")]
    yield PAGE_DATA / "index.js", key, index
    planes = read_table("planes")
    tables = {name: read_table(name) for name in ("plane_points", "plane_directions", "plane_thresholds")}
    for audit in sorted({row["audit"] for row in planes}):
        path = PAGE_DATA / f"audit.{audit}.js"
        key, value = read_page_file(path)
        groups, questions = [g["group"] for g in value["groups"]], [q["question_id"] for q in value["questions"]]
        value["planes"] = {row["space"]: plane(row, tables, groups, questions) for row in planes if row["audit"] == audit}
        yield path, key, value


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--write", action="store_true", help="write the rebuilt files over those of viewer/data/")
    args = parser.parse_args()
    files = differing = 0
    for path, key, value in rebuilt_files():
        files += 1
        text = page_file_text(key, value)
        if text != path.read_text(encoding="utf-8"):
            differing += 1
            print(f"differs: {path.relative_to(ROOT).as_posix()}")
            if args.write:
                path.write_text(text, encoding="utf-8", newline="\n")
    print(f"{files} files rebuilt, {differing} differ from viewer/data/." + (" We wrote them." if args.write and differing else ""))
    return int(bool(differing) and not args.write)


if __name__ == "__main__":
    sys.exit(main())

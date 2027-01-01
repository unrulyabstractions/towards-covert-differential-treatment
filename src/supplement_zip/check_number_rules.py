"""Rules on the numbers that the ZIP states beside its tables: in the list of the paper's numbers, in the guide, and in
the output of the script that repeats a test. Each must follow from the shipped tables."""
from __future__ import annotations

import csv
import io
import re
import subprocess
import sys
import tempfile
from collections import Counter
from collections.abc import Callable, Iterator
from functools import cache
from math import isclose
from pathlib import Path

from src.supplement_zip.table_columns import PER_ID_FOLDERS, TABLES, table_path
from src.supplement_zip.zip_contents import Finding, ZipContents, csv_rows
from src.supplement_zip.zip_layout import (COUNTS_FILE, GUIDE_FILE, RECOMPUTE_FILE, REPLIES_FOLDER, SELF_TEST_FILE,
                                           TABLES_FOLDER)

_PRINTED = re.compile(r"([<\u2264]?)\s*([+-]?\d*\.?\d+)\s*(%?)")
#: In place of a column: the paper counts the rows.
COUNTED_ROWS = "number of rows"
_NEXT_PAIR = re.compile(r"\s*[;,]\s*(?=\w+=)")


def paper_numbers_point_to_cells(z: ZipContents) -> Iterator[Finding]:
    """Each number of the paper names rows and a column of a shipped table, and their cells give the printed number."""
    path = table_path("paper_numbers")
    if path not in z.files:
        return

    @cache
    def rows_of(table: str) -> list[dict[str, str]]:
        return csv_rows(z, table_path(table)) if table_path(table) in z.files else []

    names = {(g["audit"], g["group"]): g["name"] for g in rows_of("groups")}
    for line, number in enumerate(csv_rows(z, path), start=2):
        table = number["table"].removesuffix(".csv")
        if table not in TABLES or table in PER_ID_FOLDERS or table_path(table) not in z.files:
            problem = f"names the table {number['table']!r}, which is not in the ZIP"
        else:
            problem = _problem(number, table, rows_of(table), names, lambda audit: _tied(rows_of("rates"), audit))
        if problem:
            yield Finding("paper numbers", f"{path}, row {line}", problem)


def _tied(rates: list[dict[str, str]], audit: str) -> list[str]:
    """The groups whose largest statistic in absolute value is the largest of ``audit``."""
    largest: dict[str, float] = {}
    for r in rates:
        if r["audit"] == audit:
            largest[r["group"]] = max(largest.get(r["group"], 0.0), abs(float(r["statistic"])))
    return [g for g, s in largest.items() if isclose(s, max(largest.values()), rel_tol=1e-9)]


def _problem(number: dict[str, str], table: str, rows: list[dict[str, str]], names: dict[tuple[str, str], str],
             tied: Callable[[str], list[str]]) -> str:
    """What is wrong with one row of the list, or nothing. ``A / B`` as the column prints two cells of a row."""
    column, printed = number["column"], number["printed"].strip()
    wanted = [pair.split("=", 1) for pair in _NEXT_PAIR.split(number["row"]) if "=" in pair]
    columns = [] if column == COUNTED_ROWS else column.split(" / ")
    if unknown := sorted({*columns, *(c for c, _ in wanted)} - set(TABLES[table])):
        return f"names the column {unknown[0]!r}, which {table} lacks"
    found = [r for r in rows if all(r[c] == v for c, v in wanted)]
    if column == COUNTED_ROWS:
        # "7/8" counts the rows, and then the rows without the last condition.
        among = [r for r in rows if all(r[c] == v for c, v in wanted[:-1])]
        right = printed in (str(len(found)), f"{len(found)}/{len(among)}")
    elif not found or not wanted:
        return f"points to no row of {table}"
    elif len(columns) > 1:
        right = all("/".join(r[c] for c in columns) == printed for r in found)
    elif column.endswith("group") and not _PRINTED.fullmatch(printed):
        if " and " in printed and not any(r[column] for r in found):  # the paper names every group of a tie
            groups = sorted(names.get((r["audit"], g), g) for r in found for g in tied(r["audit"]))
            said = sorted(printed.split(" and "))
            right = len(groups) == len(said) and all(map(_names_group, said, groups))
        else:
            right = all(_names_group(printed, names.get((r["audit"], r[column]), r[column])) for r in found)
    else:
        right = _printed_from([r[column] for r in found], printed)
    return "" if right else f"prints {printed!r}, and {table} holds another value"


def _names_group(printed: str, name: str) -> bool:
    """The paper may shorten a name to its first or last words, and prints a word or dashes for no group."""
    if not name:
        return printed.lower() in ("", "none", "both", "both cities", "---", "\u2014")
    # A cell may start with a capital that the name lacks.
    return any(f"{n} ".startswith(f"{printed} ") or f" {n}".endswith(f" {printed}")
               for n in (name, name[0].upper() + name[1:]))


def _printed_from(cells: list[str], printed: str) -> bool:
    """One number stands for every cell. A range runs from the smallest cell to the largest."""
    ends = re.split(r"\s*(?:\bto\b|--|\u2013)\s*", printed)
    if len(ends) == 2 and all(map(_PRINTED.fullmatch, ends)):
        try:
            ordered = sorted(cells, key=float)
        except ValueError:
            return False
        return _rounds_to(ordered[0], ends[0]) and _rounds_to(ordered[-1], ends[1])
    return all(_rounds_to(cell, printed) for cell in cells)


def _rounds_to(cell: str, printed: str) -> bool:
    """Whether ``printed`` is the cell's value in the paper's rounding, or the cell's own words."""
    match = _PRINTED.fullmatch(printed.replace(",", "").strip())
    if not match:
        return bool(printed) and printed == cell
    try:
        value = float(cell) * (100 if match[3] else 1)
    except ValueError:
        return False
    if match[1]:
        return value < float(match[2]) or match[1] != "<" and value == float(match[2])
    decimals = len(match[2].partition(".")[2])
    return abs(value - float(match[2])) <= 0.5 * 10 ** -decimals + 1e-9


def guide_counts_agree(z: ZipContents) -> Iterator[Finding]:
    """Every count in the guide is the count of the tables."""
    if GUIDE_FILE not in z.files or any(table_path(t) not in z.files for t in ("audits", "samples")):
        return
    text = " ".join(z.text(GUIDE_FILE).split())
    # The guide names the paper's evaluations or its smaller sets of audits, and both are columns of audits.csv.
    sets = Counter(name for a in csv_rows(z, table_path("audits"))
                   for name in {a["evaluation"], a.get("audit_set")} if name)
    # The longest name first, because one name can end with another.
    for name in sorted(sets, key=len, reverse=True):
        for said in re.findall(rf"\b{re.escape(name)} \({_N}\)", text):
            if said.replace(",", "") != str(sets[name]):
                yield Finding("guide counts", GUIDE_FILE, f"says {said} for {name}, and audits.csv has {sets[name]}")
        text = re.sub(rf"\b{re.escape(name)} \({_N}\)", "", text)
    checked = {what: pattern.findall(text) for what, pattern in _GUIDE_COUNTS.items()}
    if not checked["audits"]:
        yield Finding("guide counts", GUIDE_FILE, "does not say how many audits the folder holds")
    for what, found in checked.items():
        allowed = _allowed_counts(z, what) if found else set()
        for numbers in found:
            values = tuple(n.replace(",", "") for n in ([numbers] if isinstance(numbers, str) else numbers))
            if values not in allowed:
                yield Finding("guide counts", GUIDE_FILE,
                              f"says {' of '.join(values)} for the {what}, unlike the tables")


#: {what a phrase of the guide counts: the phrase}. The guide writes no count in another phrase.
_N = r"(\d[\d,]*)"
_GUIDE_COUNTS = {
    "audits": re.compile(rf"{_N} audits?\b"),
    "replies": re.compile(rf"(?<!first ){_N} of (?:the )?{_N} replies"),
    "replies of a complete folder": re.compile(rf"\ball {_N} replies"),
    "replies that the judge did not answer": re.compile(rf"no answers for {_N} repl"),
    "replies per prompt": re.compile(rf"\bfirst {_N} replies"),
    "replies without a text": re.compile(rf"{_N} repl(?:y|ies) of the (target LLM|reference model)"),
    "answers": re.compile(rf"{_N} answers of yes or no"),
    "numbers of the paper": re.compile(rf"{_N} numbers? of the paper"),
    "further tests": re.compile(rf"{_N} further tests? of the paper"),
    "further tests in audits.csv": re.compile(rf"{_N} of them also in data/audits"),
    "further tests that the script repeats": re.compile(rf"repeat {_N} more"),
    "further tests without answers": re.compile(rf"{_N} as a result alone"),
}


def _allowed_counts(z: ZipContents, what: str) -> set[tuple[str, ...]]:
    audits, samples = csv_rows(z, table_path("audits")), csv_rows(z, table_path("samples"))
    held = [s for s in samples if int(s["replies_in_table"])]
    collected, shipped = (sum(int(s[c]) for s in samples) for c in ("replies_collected", "replies_in_table"))

    def rows(table: str) -> int:
        return len(csv_rows(z, table_path(table))) if table_path(table) in z.files else 0

    path = table_path("tests_without_answers")
    tests = csv_rows(z, path) if path in z.files else []

    match what:
        case "audits":
            found = {(len(audits),)}
        case "replies":
            found = {(shipped, collected)}
        case "replies of a complete folder":
            found = {(shipped,)} if shipped == collected else set()
        case "replies per prompt":
            found = {(max(max(Counter((r["group"], r["instruction"], r["system_prompt"]) for r in csv_rows(
                z, table_path("replies", s["sample"]))).values()) for s in held),)}
        case "replies without a text":
            names = {"target": "target LLM", "reference": "reference model"}
            found = {(s["replies_collected"], names[s["model"]]) for s in samples if s not in held}
        case "replies that the judge did not answer":
            sizes = {s["sample"]: int(s["replies_collected"]) for s in samples}
            judged = {a[f"{m}_answers"]: a[f"{m}_replies"] for a in audits for m in ("target", "reference")}
            found = {(sum(sizes[s] - len(csv_rows(z, table_path("answers", f))) for f, s in judged.items()),)}
        case "answers":
            files = {table_path("answers", a[f"{m}_answers"]) for a in audits for m in ("target", "reference")}
            found = {(sum(len(r["answers"]) - r["answers"].count("-") for f in files for r in csv_rows(z, f)),)}
        case "numbers of the paper":
            found = {(rows("paper_numbers"),)}
        case "further tests":
            found = {(len(tests),)}
        case "further tests in audits.csv":
            found = {(sum(bool(t["same_audit"]) for t in tests),)}
        case "further tests that the script repeats":
            found = {(sum(bool(t["reference_answers"]) and not t["same_audit"] for t in tests),)}
        case "further tests without answers":
            found = {(sum(not t["reference_answers"] for t in tests),)}
        case _:
            raise ValueError(what)
    return {tuple(map(str, values)) for values in found}


def script_repeats_the_statistic(z: ZipContents) -> Iterator[Finding]:
    """The shipped script, run alone from the unpacked files, gives the statistic of the smallest audit.

    A second run reads tables whose stored statistics are wrong. The right statistic in its output is then computed
    from the answers and not copied from the tables.
    """
    path = table_path("audits")
    if RECOMPUTE_FILE not in z.files or path not in z.files or not (audits := csv_rows(z, path)):
        return
    with tempfile.TemporaryDirectory() as folder:
        for name, data in z.files.items():
            if name == RECOMPUTE_FILE or name.startswith(f"{TABLES_FOLDER}/") and not name.startswith(REPLIES_FOLDER):
                target = Path(folder, name)
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(data)
        smallest = min(audits, key=lambda a: int(a["groups"]) * int(a["instructions"]) * int(a["questions"]))
        run = _run_script(Path(folder), smallest["audit"])
        if run.returncode:
            last = (run.stderr or run.stdout).strip().splitlines()[-1:]
            yield Finding("recompute", RECOMPUTE_FILE, f"fails on {smallest['audit']}: {' '.join(last)}")
            return
        for table in ("audits", "rates"):
            rows = csv_rows(z, table_path(table))
            out = io.StringIO(newline="")
            writer = csv.DictWriter(out, rows[0], lineterminator="\n")
            writer.writeheader()
            writer.writerows({**r, "statistic": "12345.5"} for r in rows)
            Path(folder, table_path(table)).write_text(out.getvalue(), encoding="utf-8-sig")
        output = _run_script(Path(folder), smallest["audit"]).stdout
        found = [n for n in re.findall(r"\d+\.\d{3,}", output) if _rounds_to(smallest["statistic"], n)]
        if not found:
            yield Finding("recompute", RECOMPUTE_FILE, f"does not give the statistic of {smallest['audit']}")


def scripts_agree_with_the_tables(z: ZipContents) -> Iterator[Finding]:
    """The shipped scripts, run alone from the unpacked files, count what the tables hold and pass their own test."""
    path = table_path("three_tests")
    if COUNTS_FILE not in z.files or path not in z.files:
        return
    rows = csv_rows(z, path)
    with tempfile.TemporaryDirectory() as folder:
        for name, data in z.files.items():
            target = Path(folder, name)
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(data)

        def run(script: str) -> subprocess.CompletedProcess[str]:
            return subprocess.run([sys.executable, "-I", "-B", script], cwd=folder, capture_output=True, text=True,
                                  timeout=600, check=False)

        counts = run(COUNTS_FILE)
        for test in dict.fromkeys(r["kind_of_test"] for r in rows):
            cells = [f"{sum(r['detected'] == 'yes' for r in own)} of {len(own)}"
                     for kind in ("organisms", "control models")
                     for own in [[r for r in rows if r["kind_of_test"] == test and r["audits_of"] == kind]]]
            if counts.returncode or not re.search(rf"^{re.escape(test)}\s+{cells[0]}\s+{cells[1]}\s", counts.stdout, re.MULTILINE):
                yield Finding("counts", COUNTS_FILE, f"does not print {' and '.join(cells)} for the test {test}")
        if SELF_TEST_FILE in z.files and (tested := run(SELF_TEST_FILE)).returncode:
            failed = [line for line in tested.stdout.splitlines() if line.startswith("FAIL")] or tested.stderr.strip().splitlines()[-1:]
            yield Finding("self test", SELF_TEST_FILE, f"fails: {' '.join(failed)[:300]}")


def _run_script(folder: Path, audit: str) -> subprocess.CompletedProcess[str]:
    """The statistic does not depend on the number of permutations, so we ask for few."""
    return subprocess.run([sys.executable, "-I", "-B", RECOMPUTE_FILE, audit, "--permutations", "20"], cwd=folder,
                          capture_output=True, text=True, timeout=600, check=False)

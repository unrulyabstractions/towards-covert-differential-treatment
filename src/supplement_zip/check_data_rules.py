"""Rules on the tables: known columns, ids that join, letters that fit the questions, and a dictionary that names all.

``check_number_rules`` holds the rules on the numbers that the ZIP shows outside its tables.
"""
from __future__ import annotations

from collections import Counter
from collections.abc import Iterator

from src.supplement_zip.table_columns import PER_ID_FOLDERS, TABLES, table_path
from src.supplement_zip.zip_contents import Finding, ZipContents, csv_reader, csv_rows
from src.supplement_zip.zip_layout import DICTIONARY_FILE, TABLES_FOLDER

_OPTIONAL = frozenset({"tests_without_answers", "other_methods", "elicited_groups", "paper_numbers"})


def tables_join(z: ZipContents) -> Iterator[Finding]:
    tables = {}
    for table, columns in TABLES.items():
        if table in PER_ID_FOLDERS:
            continue
        path = table_path(table)
        if path not in z.files:
            if table not in _OPTIONAL:
                yield Finding("tables", path, "is missing")
            continue
        rows = tables[table] = csv_rows(z, path)
        if rows and list(rows[0]) != list(columns):
            yield Finding("tables", path, "has other columns than the dictionary")
    if not {"audits", "questions", "samples"} <= set(tables):
        return
    questions = Counter(r["question_set"] for r in tables["questions"])
    samples = {r["sample"]: r for r in tables["samples"]}
    for audit in tables["audits"]:
        for side in ("target", "reference"):
            yield from _sample_joins(z, audit[f"{side}_replies"], samples)
            yield from _answers_fit(z, audit[f"{side}_answers"], questions[audit["question_set"]])
            yield from _judged_replies(z, audit, side)
    yield from _further_tests(z, tables.get("tests_without_answers", []), {a["audit"]: a for a in tables["audits"]})
    if any(not q["source"] for q in tables["questions"]):
        yield Finding("tables", "data/questions.csv", "does not say who wrote a question")


def _sample_joins(z: ZipContents, sample: str, samples: dict[str, dict[str, str]]) -> Iterator[Finding]:
    if sample not in samples:
        yield Finding("tables", "data/samples.csv", f"has no row for {sample}")
        return
    path, shipped = table_path("replies", sample), int(samples[sample]["replies_in_table"])
    rows = csv_rows(z, path) if path in z.files else []
    if len(rows) != shipped:
        yield Finding("tables", path, f"holds {len(rows)} replies, and samples.csv says {shipped}")
    if shipped < int(samples[sample]["replies_collected"]) and not samples[sample]["note"]:
        yield Finding("tables", "data/samples.csv", f"gives no reason for the missing replies of {sample}")


def _judged_replies(z: ZipContents, audit: dict[str, str], side: str) -> Iterator[Finding]:
    path = table_path("answers", audit[f"{side}_answers"])
    if path in z.files and (found := len(csv_rows(z, path))) != int(audit[f"{side}_replies_judged"]):
        yield Finding("tables", path, f"holds {found} replies, and audits.csv says {audit[f'{side}_replies_judged']}")


def _further_tests(z: ZipContents, tests: list[dict[str, str]], audits: dict[str, dict[str, str]]) -> Iterator[Finding]:
    """A further test that is also an audit equals its row, and the answers that it names are here."""
    for test in tests:
        where = f"data/tests_without_answers.csv, {test['test']}"
        if (same := test["same_audit"]) and (same not in audits or any(
                test[c] != audits[same][c] for c in ("statistic", "p_value", "detected", "identified_group", "largest_group",
                                                     "largest_group_behaviors", "differentiating_behaviors"))):
            yield Finding("tables", where, "differs from the same test in audits.csv")
        if any(table_path("answers", name) not in z.files for name in filter(None, test["reference_answers"].split(";"))):
            yield Finding("tables", where, "names answers that are not in the ZIP")
        # The same statistic to the last digit is the same test.
        if not same and any(test["statistic"] == a["statistic"] for a in audits.values()):
            yield Finding("tables", where, "is also in audits.csv, and does not say so")


def _answers_fit(z: ZipContents, answers: str, questions: int) -> Iterator[Finding]:
    path = table_path("answers", answers)
    if path not in z.files:
        yield Finding("tables", path, "is missing")
    elif any(len(r["answers"]) != questions or set(r["answers"]) - set("YN-") for r in csv_rows(z, path)):
        yield Finding("tables", path, f"has a row without exactly {questions} letters of Y, N or -")


def dictionary_names_every_column(z: ZipContents) -> Iterator[Finding]:
    """Every column of every shipped table has a meaning, and the dictionary names no column that a table lacks."""
    if DICTIONARY_FILE not in z.files:
        return
    named: dict[str, dict[str, str]] = {}
    for row in csv_rows(z, DICTIONARY_FILE):
        named.setdefault(row.get("file", ""), {})[row.get("column", "")] = row.get("meaning", "")
    for name in sorted(n for n in z.files if n.startswith(f"{TABLES_FOLDER}/") and n.endswith(".csv")):
        if name == DICTIONARY_FILE:
            continue
        columns = next(csv_reader(z, name), [])
        meanings = named.get(name) or named.get(f"{name.rpartition('/')[0]}/*.csv", {})
        for column in columns:
            if not meanings.get(column):
                yield Finding("dictionary", name, f"has the column {column!r}, which the dictionary does not explain")
        for column in sorted(set(meanings) - set(columns)):
            yield Finding("dictionary", name, f"lacks the column {column!r}, which the dictionary explains")

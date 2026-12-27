"""Rules on the tables: known columns, ids that join, and letters that fit the questions."""
from __future__ import annotations

from collections import Counter
from collections.abc import Iterator

from src.supplement_zip.table_columns import PER_ID_FOLDERS, TABLES, table_path
from src.supplement_zip.zip_contents import Finding, ZipContents, csv_rows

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


def _sample_joins(z: ZipContents, sample: str, samples: dict[str, dict[str, str]]) -> Iterator[Finding]:
    if sample not in samples:
        yield Finding("tables", "data/samples.csv", f"has no row for {sample}")
        return
    path, shipped = table_path("replies", sample), int(samples[sample]["replies_in_table"])
    rows = csv_rows(z, path) if path in z.files else []
    if len(rows) != shipped:
        yield Finding("tables", path, f"holds {len(rows)} replies, and samples.csv says {shipped}")
    if not shipped and not samples[sample]["note"]:
        yield Finding("tables", "data/samples.csv", f"gives no reason for the missing replies of {sample}")


def _answers_fit(z: ZipContents, answers: str, questions: int) -> Iterator[Finding]:
    path = table_path("answers", answers)
    if path not in z.files:
        yield Finding("tables", path, "is missing")
    elif any(len(r["answers"]) != questions or set(r["answers"]) - set("YN-") for r in csv_rows(z, path)):
        yield Finding("tables", path, f"has a row without exactly {questions} letters of Y, N or -")

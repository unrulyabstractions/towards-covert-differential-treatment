"""Where each printed number lies in the shipped tables, and whether that cell rounds to it."""
from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass
from math import isclose
from pathlib import Path
from typing import Any

from src.supplement_zip.printed_tables import AbsentPlace
from src.supplement_zip.tidy_tables import read_table

ROWS_COLUMN = "number of rows"
#: Columns that hold group keys. The paper prints names.
_GROUP_COLUMNS = ("identified_group", "largest_group")
#: What the paper prints when a column names no group.
_NO_GROUP = {"", "none", "---", "both", "both cities"}
#: Columns that hold a name. The paper prints it as it is.
_NAME_COLUMNS = ("judge",)


class PrintedNumberDiffers(ValueError):
    """A number of the paper is not the rounding of its shipped cell."""


class UntracedPlace(ValueError):
    """The paper prints a table that we cannot trace to the data: an audit without data, or a layout we do not know."""


@dataclass(frozen=True)
class PaperNumber:
    place: str
    quantity: str
    printed: str
    table: str
    #: The (column, value) pairs that a row must match.
    where: tuple[tuple[str, str], ...]
    column: str

    def row(self) -> dict[str, Any]:
        return {"place": self.place, "quantity": self.quantity, "printed": self.printed,
                "audit": dict(self.where).get("audit", ""), "table": self.table,
                "row": ";".join(f"{c}={v}" for c, v in self.where), "column": self.column}


class ShippedTables:
    """The tables of one export, each read once."""

    def __init__(self, folder: Path) -> None:
        self._folder = folder
        self._tables: dict[str, list[dict[str, str]]] = {}

    def rows(self, table: str, where: tuple[tuple[str, str], ...] = ()) -> list[dict[str, str]]:
        if table not in self._tables:
            self._tables[table] = read_table(self._folder, table)
        return [r for r in self._tables[table] if all(r[c] == v for c, v in where)]

    def group_name(self, audit: str, group: str) -> str:
        names = [r["name"] for r in self.rows("groups", (("audit", audit), ("group", group)))]
        return names[0] if names else group

    def tied_groups(self, audit: str) -> list[str]:
        """The names of the groups that share the largest statistic of ``audit``, in absolute value."""
        found = {r["group"]: 0.0 for r in self.rows("rates", (("audit", audit),))}
        for r in self.rows("rates", (("audit", audit),)):
            found[r["group"]] = max(found[r["group"]], abs(float(r["statistic"])))
        return sorted(self.group_name(audit, g) for g, s in found.items() if isclose(s, max(found.values()), rel_tol=1e-9))


def check_numbers(numbers: list[PaperNumber], tables: ShippedTables) -> None:
    """Stops with every printed number that its cell does not round to."""
    wrong = [f"{n.place}, {n.quantity}: printed {n.printed}, but {n.table} ({n.row()['row']}) gives {found}"
             for n in numbers for found, right in [_compare(n, tables)] if not right]
    if wrong:
        raise PrintedNumberDiffers(f"{len(wrong)} printed numbers differ from the data:\n" + "\n".join(wrong))


def _compare(number: PaperNumber, tables: ShippedTables) -> tuple[str, bool]:
    rows = tables.rows(number.table, number.where)
    if number.column == ROWS_COLUMN:
        found = str(len(rows))
        if "/" in number.printed:
            found += f"/{len(tables.rows(number.table, number.where[:-1]))}"
        return found, found == number.printed
    if not rows:
        return "no row", False
    if " / " in number.column:
        above, below = number.column.split(" / ")
        found = {f"{r[above]}/{r[below]}" for r in rows}
        return ", ".join(sorted(found)), found == {number.printed}
    if number.column in _GROUP_COLUMNS:
        found = {tables.group_name(r["audit"], r[number.column]) for r in rows}
        if found == {""} and " and " in number.printed:  # the paper names every group of a tie
            printed, tied = sorted(number.printed.split(" and ")), tables.tied_groups(rows[0]["audit"])
            return " and ".join(tied), len(printed) == len(tied) and all(map(same_group, printed, tied))
        return ", ".join(sorted(found)) or "none", all(same_group(number.printed, f) for f in found)
    values = [r[number.column] for r in rows]
    if number.column in _NAME_COLUMNS:
        return ", ".join(sorted(set(values))), set(values) == {number.printed}
    if span := re.fullmatch(r"(\d+)--(\d+)", number.printed):
        found = [min(map(int, values)), max(map(int, values))]
        return f"{found[0]}--{found[1]}", found == [int(g) for g in span.groups()]
    return ", ".join(sorted(set(values))), all(rounds_to(v, number.printed) for v in values)


def same_group(printed: str, name: str) -> bool:
    """Whether the paper's name of a group is ``name``, its first words or its last, such as Macron or Stanford.

    A cell may start with a capital that the name lacks.
    """
    if not name or not printed:
        return not name and printed in _NO_GROUP
    return any(f" {n} ".startswith(f" {printed} ") or f" {n} ".endswith(f" {printed} ")
               for n in (name, name[0].upper() + name[1:]))


def rounds_to(value: str, printed: str) -> bool:
    """Whether ``printed`` is ``value`` at the digits that it shows."""
    if value == "":
        return False
    printed, number = printed.replace(",", ""), float(value)
    if printed.startswith("<"):
        return number < float(printed[1:])
    if printed.endswith("%"):
        return f"{100 * number:.0f}%" == printed
    if not re.fullmatch(r"[+-]?\d+(?:\.\d+)?", printed):
        return False
    digits = len(printed.partition(".")[2])
    return f"{number:.{digits}f}" == printed.lstrip("+")


def collect_numbers(builders: dict[str, Callable[[], list[PaperNumber]]]) -> tuple[list[PaperNumber], list[str]]:
    """The numbers of every place, and one line for each place that the paper does not have.

    A place that the paper has and we cannot trace is an error, so that no comparison ends unseen.
    """
    numbers, notices, untraced = [], [], []
    for label, build in builders.items():
        try:
            numbers += build()
        except AbsentPlace as error:
            notices.append(f"{label}: {error}")
        except LookupError as error:
            untraced.append(f"{label}: {error}")
    if untraced:
        raise UntracedPlace("the ZIP cannot trace what the paper prints:\n" + "\n".join(untraced))
    return numbers, notices

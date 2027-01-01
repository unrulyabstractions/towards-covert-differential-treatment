"""Rules on the page: it works offline, its data files hold data and no code, and what it shows equals the tables."""
from __future__ import annotations

import posixpath
import re
from collections.abc import Iterator
from typing import Any

from src.supplement_zip.check_data_rules import RESULT_TABLES
from src.supplement_zip.table_columns import TABLES, table_path
from src.supplement_zip.zip_contents import Finding, ZipContents, csv_rows, is_viewer_data, viewer_value

#: Each of these can leave the machine, or fails on a page opened from a double-click.
_NETWORK = re.compile(
    r"\bfetch\s*\(|\bXMLHttpRequest\b|\bWebSocket\b|\bEventSource\b|\bsendBeacon\b|\bimportScripts\b|\bimport\s*\("
    r"|\bserviceWorker\b|\bRTCPeerConnection\b|@import\b|<iframe\b|<form\b|<object\b|<embed\b|<base\b"
    r"|\bpreconnect\b|\bprefetch\b|type=[\"']module", re.IGNORECASE)
#: An address with a host, also without its scheme.
_ADDRESS = re.compile(r"(?:src|href|action|srcset|poster)\s*=\s*[\"']?\s*(?:[a-z][a-z0-9+.-]*:)?//"
                      r"|url\(\s*[\"']?\s*(?:[a-z][a-z0-9+.-]*:)?//|[\"'`](?:https?|wss?):|[\"'`]//[a-z0-9]",
                      re.IGNORECASE)
_NAMESPACE = "http://www.w3.org/2000/svg"
_REFERENCE = re.compile(r"<(?:script|link|img|a|source)\b[^>]*?\b(?:src|href)\s*=\s*[\"']([^\"'#][^\"']*)[\"']",
                        re.IGNORECASE)
#: Stored replies are data. Written as markup, a reply could run or hide text.
_MARKUP = re.compile(r"\.(?:innerHTML|outerHTML)\s*\+?=|\binsertAdjacentHTML\b|\bdocument\.write\b|\beval\s*\("
                     r"|new Function\b")


def page_is_offline(z: ZipContents) -> Iterator[Finding]:
    for name, data in z.files.items():
        if not name.endswith((".html", ".css", ".js")) or is_viewer_data(name):
            continue
        text = data.decode("utf-8", errors="replace").replace(_NAMESPACE, "")
        for pattern, what in ((_NETWORK, "can reach the network"), (_ADDRESS, "holds a network address"),
                              (_MARKUP, "writes text as markup")):
            if match := pattern.search(text):
                yield Finding("offline page", name, f"{what}: {match.group()!r}")
        if name.endswith(".html"):
            for target in _REFERENCE.findall(text):
                path = posixpath.normpath(posixpath.join(posixpath.dirname(name), target.split("#")[0]))
                if path not in z.files:
                    yield Finding("offline page", name, f"points to a file that is not in the ZIP: {target}")


def page_data_is_data(z: ZipContents) -> Iterator[Finding]:
    for name, data in z.files.items():
        if is_viewer_data(name) and viewer_value(data.decode("utf-8", errors="replace")) is None:
            yield Finding("page data", name, "is not one call with one JSON value")


#: The tables whose rows the page repeats, and the columns that name one row. A record of the page is compared with
#: its row in every column that both have. The first table whose names a record knows, and whose columns it has, wins.
_ROWS = {
    "three_tests": ("audit", "kind_of_test"),
    "rates": ("audit", "group", "question_id"),
    "tests_without_answers": ("test",),
    "audits": ("audit",),
    "samples": ("sample",),
}
_REPLY = ("group", "instruction", "system_prompt", "reply_number")
#: The page names the threshold of the test, which no table holds as a cell.
_THRESHOLD = 0.05


def page_equals_the_tables(z: ZipContents) -> Iterator[Finding]:
    """Every record of the page's data equals its row, every other fraction is some cell, and no result is missing.

    A data file names its audit or sample in its key, as in ``audit.<id>`` and ``replies.<sample>``, and a record
    knows the names of the records around it.
    """
    if any(table_path(t) not in z.files for t in ("audits", "rates", "samples")):
        return
    tables = {t: {tuple(r[c] for c in names): r for r in csv_rows(z, table_path(t))}
              for t, names in _ROWS.items() if table_path(t) in z.files}
    cells = {_THRESHOLD} | {n for rows in tables.values() for r in rows.values() for n in map(_number, r.values())}
    for table in ("other_methods", "elicited_groups", *RESULT_TABLES):
        if table_path(table) in z.files:
            cells |= {n for r in csv_rows(z, table_path(table)) for n in map(_number, r.values())}
    seen: dict[str, set[tuple[str, ...]]] = {t: set() for t in tables}
    for name in sorted(filter(is_viewer_data, z.files)):
        if (parsed := viewer_value(z.text(name))) is None:
            continue
        kind, _, part = parsed[0].partition(".")
        names = {"audit": {"audit": part}, "replies": {"sample": part}}.get(kind, {})
        wrong = [*_records_unlike_rows(parsed[1], names, tables, seen), *_replies_unlike_table(z, parsed[1], names),
                 *(f"the number {n}" for n in _fractions(parsed[1]) if n not in cells)]
        if wrong:
            yield Finding("page data", name, f"differs from the tables in {len(wrong)} places, such as {wrong[0]}")
    for table in ("audits", "rates", "three_tests"):
        if table in tables and (missing := sorted(set(tables[table]) - seen[table])):
            yield Finding("page data", "viewer/data", f"lacks {len(missing)} rows of {table}, such as {missing[0]}")


def _records_unlike_rows(value: Any, names: dict[str, str], tables: dict[str, dict[tuple[str, ...], dict[str, str]]],
                         seen: dict[str, set[tuple[str, ...]]]) -> Iterator[str]:
    if isinstance(value, list):
        for item in value:
            yield from _records_unlike_rows(item, names, tables, seen)
    if not isinstance(value, dict):
        return
    # The page also shows what each column means: a text for every column of a table, where a row holds numbers.
    if all(isinstance(v, str) for v in value.values()) and any(list(value) == list(t) for t in TABLES.values()):
        return
    names = {**names, **{k: v for k, v in value.items() if isinstance(v, str)}}
    for table, columns in _ROWS.items():
        if table not in tables or not all(c in names for c in columns):
            continue
        some_row = next(iter(tables[table].values()), {})
        shared = [c for c in value if c in some_row and c not in columns]
        if not {"statistic", "replies_collected"} & set(shared):
            continue
        key = tuple(names[c] for c in columns)
        row = tables[table].get(key)
        if row is None:
            yield f"a record of {table} for {key}"
        else:
            seen[table].add(key)
            yield from (f"{c} of {', '.join(key)}" for c in shared if not _same(value[c], row[c]))
        break
    for item in value.values():
        yield from _records_unlike_rows(item, names, tables, seen)


def _replies_unlike_table(z: ZipContents, value: Any, names: dict[str, str]) -> Iterator[str]:
    """A reply on the page is the reply of the table, word for word."""
    path = f"data/replies/{names.get('sample')}.csv"
    shown = value.get("replies") if isinstance(value, dict) else None
    if not isinstance(shown, list) or not shown:
        return
    stored = {tuple(r[c] for c in _REPLY): r["reply"] for r in csv_rows(z, path)} if path in z.files else {}
    for reply in shown:
        key = tuple(str(reply.get(c)) for c in _REPLY)
        if key not in stored or stored[key] != reply.get("reply"):
            yield f"the reply {', '.join(key)}"


def _same(shown: Any, cell: str) -> bool:
    if shown is None or isinstance(shown, str):
        return (shown or "") == cell
    return _number(cell) == shown


def _number(cell: str) -> float | None:
    try:
        return float(cell)
    except ValueError:
        return None


def _fractions(value: Any) -> Iterator[float]:
    if isinstance(value, float):
        yield value
    elif isinstance(value, dict | list):
        for item in value.values() if isinstance(value, dict) else value:
            yield from _fractions(item)

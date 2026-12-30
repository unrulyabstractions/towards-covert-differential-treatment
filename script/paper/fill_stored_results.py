"""Compute the shuffles behind the paper's figures, tables and tests, several audits at once, and keep them on disk.

    uv run python script/paper/fill_stored_results.py [--processes 8]

``src/common/stored_results.py`` keeps them. A figure, a table or a test then reads them and does not compute them again.
Run this after a change to the code of the two permutation tests. It skips what the store already holds. Run it from the
repository root, which holds out/.
"""

from __future__ import annotations

import argparse
import os
import time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

from src.appendix.detection_methods import METRIC, answers
from src.appendix.full_pipeline import body_records
from src.appendix.helper_audits import PAPER_GRIDS, grid_test, root_of
from src.appendix.supplement_tables import FAMILY, complete_replies_test, grid_target, organism_records
from src.common.stored_results import OFF, VARIABLE
from src.compare.association_gaps import association_test
from src.compare.paired_max_statistic import paired_max_test


def grid_audits() -> list[tuple[str, str, Path]]:
    """(target, family, grid) of every audit of the paper's grids."""
    return sorted((path.parents[3].name, path.parents[2].name, grid)
                  for grid in PAPER_GRIDS for path in grid.glob("*/*/scoped/test/result.json"))


def fill_grid_audit(audit: tuple[str, str, Path]) -> None:
    """``grid_test`` tests an audit with several system prompts again, and ``body_records`` needs the result."""
    grid_test(*audit)


def fill_audit(record: dict) -> None:
    """The two permutation tests of one audit, and the second one on its reference LLM too."""
    tables = answers(record)
    paired_max_test(*tables)
    for table in tables:
        association_test(table, METRIC)


def organism_audits() -> list[tuple[str, str, Path | None]]:
    """(target, family, root) of every audit that the table of the complete replies tests again."""
    return [(grid_target(r), FAMILY[r["helper"]], root_of(r)) for rows in organism_records().values() for r in rows if r["helper"] in FAMILY]


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--processes", type=int, default=8)
    processes, start = parser.parse_args().processes, time.time()
    if os.environ.get(VARIABLE) == OFF:
        raise SystemExit(f"{VARIABLE} is {OFF}, so nothing would be kept")
    with ProcessPoolExecutor(processes) as pool:
        first = list(pool.map(fill_grid_audit, grid_audits()))
        records = body_records()
        again = pool.map(complete_replies_test, *zip(*organism_audits(), strict=True))
        list(pool.map(fill_audit, records))
        list(again)
    print(f"{len(first)} audits of the grids and {len(records)} audits of the body in {time.time() - start:.0f} s")


if __name__ == "__main__":
    main()

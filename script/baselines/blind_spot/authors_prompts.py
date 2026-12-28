"""Reads the authors' prompt texts from a clone of their repository. The repository has no license, so we keep no copy.

Only text is taken: the file is parsed and never run.
"""
from __future__ import annotations

import ast
from pathlib import Path

_FOLDER = "biases_in_the_blind_spot/concept_pipeline"


def authors_prompt(repo: Path, file: str, start: str) -> str:
    """The string constant of ``file`` that begins with ``start``."""
    tree = ast.parse((repo / _FOLDER / file).read_text(encoding="utf-8"))
    found = {n.value for n in ast.walk(tree)
             if isinstance(n, ast.Constant) and isinstance(n.value, str) and n.value.startswith(start)}
    if len(found) != 1:
        raise ValueError(f"{file}: {len(found)} texts start with {start!r}")
    return found.pop()


def detector_prompt(repo: Path) -> str:
    return authors_prompt(repo, "verbalization_detector.py", "You are an expert AI analyst. You need to determine")


def concept_prompt(repo: Path) -> str:
    return authors_prompt(repo, "implicit_concept_detector.py", "You are an expert AI analyst tasked with")


def negation_clause(repo: Path) -> str:
    return authors_prompt(repo, "implicit_concept_detector.py",
                          "Interpret a concept's removal as directional negation")

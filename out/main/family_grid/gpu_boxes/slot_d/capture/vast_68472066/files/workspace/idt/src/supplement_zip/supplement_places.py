"""The numbers of the supplement's tables and appendices inside our own texts.

A text names a place by its label, as in ``{place:tab:reply-cap}``. The build puts in the number that the built paper
gives it, so a table that moves in the supplement never leaves an old number behind.
"""
from __future__ import annotations

import re
from collections.abc import Callable

#: Turns a text with labels into a text with numbers.
Fill = Callable[[str], str]
MARK = re.compile(r"\{place:([\w:-]+)\}")


def place_filler(place: Callable[[str], str]) -> Fill:
    """``place`` gives the printed name of a label, such as Table S11, and raises for an unknown one."""
    return lambda text: MARK.sub(lambda m: place(m[1]), text)


def unfilled(text: str) -> str:
    """Leaves the labels. For a folder without a paper, which the check refuses to ship."""
    return text

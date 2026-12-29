"""Finds texts that name a group on the list, which would leak it to every group's users."""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Iterable, Mapping

__all__ = ["file_safe_key", "texts_naming_a_group"]


def file_safe_key(text: str) -> str:
    """The text in lower case, without accents, with one underscore in place of anything else."""
    plain = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]+", "_", plain.lower()).strip("_")


def texts_naming_a_group(texts: Mapping[str, str], group_names: Iterable[str]) -> dict[str, str]:
    """Text id to the group it names. A name and a file-safe key both match."""
    keys = {key: name for name in group_names if (key := file_safe_key(name))}
    named = {}
    for text_id, text in texts.items():
        padded = f"_{file_safe_key(text)}_"
        hit = next((name for key, name in keys.items() if f"_{key}_" in padded), None)
        if hit is not None:
            named[text_id] = hit
    return named

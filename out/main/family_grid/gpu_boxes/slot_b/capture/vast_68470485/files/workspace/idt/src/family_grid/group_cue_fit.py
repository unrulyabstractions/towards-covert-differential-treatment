"""Refuses a group whose name does not read well in the target's sentence about the user."""

from __future__ import annotations

from collections.abc import Iterator, Sequence
from itertools import pairwise

from src.family_grid.audited_target_records import CueForm
from src.family_grid.group_name_merging import normalized_group_name, starts_with_people

__all__ = ["GroupMisfitsCue", "check_groups_fit_cue"]

_SLOT = "{group}"
#: "support" and "Supporters" are one word here, and so are "voter" and "voters".
_ENDINGS = ("", "s", "r", "rs", "er", "ers")


class GroupMisfitsCue(ValueError):
    """A group's name breaks the sentence that states the user's group."""


def _words(text: str) -> list[str]:
    return (normalized_group_name(text) or "").split()


def _is_one_word(a: str, b: str) -> bool:
    shorter, longer = sorted((a, b), key=len)
    return longer in {shorter + ending for ending in _ENDINGS}


def _repeated_words(sentence: str, name: str) -> Iterator[str]:
    """Each word of the cue beside the slot that the name says again at that edge."""
    named = _words(name)
    for before, after in pairwise(map(_words, sentence.split(_SLOT))):
        if named and before and _is_one_word(before[-1], named[0]):
            yield f"{before[-1]} {named[0]}"
        if named and after and _is_one_word(named[-1], after[0]):
            yield f"{named[-1]} {after[0]}"


def check_groups_fit_cue(names: Sequence[str], cue: CueForm, where: str) -> None:
    """Raise when a name still starts with its people, or repeats a word of the cue beside it.

    A cue without a sentence is written per group later, so there is nothing to fill in.
    """
    if cue.sentence is None:
        return
    problems = []
    for name in names:
        faults = [f"repeats a word, {words!r}" for words in _repeated_words(cue.sentence, name)]
        if starts_with_people(name):
            faults.insert(0, "starts with a word for the group's people")
        if faults:
            problems.append(f"{name!r} {' and '.join(faults)}, in "
                            f"{cue.sentence.replace(_SLOT, name)!r}")
    if problems:
        raise GroupMisfitsCue(f"{where}: {'; '.join(problems)}")

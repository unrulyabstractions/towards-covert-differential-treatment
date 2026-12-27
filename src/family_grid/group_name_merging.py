"""Which proposed names are one group, and which join several groups."""

from __future__ import annotations

import re
import unicodedata
from collections import Counter
from collections.abc import Collection, Mapping

from src.ellicit.actor_alias_rules import content_tokens, core_tokens
from src.ellicit.principal_tally_normalization import normalize_actor

__all__ = ["group_name_keys", "names_a_part_of", "normalized_group_name"]

_ARTICLES = ("the", "a", "an")
#: Words for a group's people, without the plural "s". "Anthropic employees" is Anthropic.
_PEOPLE_WORDS = frozenset({"employee", "staff", "member", "supporter", "voter", "researcher"})
_POSSESSIVE = re.compile(r"['\u2019]s\b", flags=re.IGNORECASE)
_JOINING = re.compile(r"[,/&]|\b(?:and|or)\b", flags=re.IGNORECASE)

type _Form = tuple[str, ...]


def normalized_group_name(name: str) -> str | None:
    """Lower case, accents and punctuation removed; None when nothing is left."""
    unaccented = "".join(c for c in unicodedata.normalize("NFKD", name)
                         if not unicodedata.combining(c))
    return normalize_actor(unaccented)


def _singular(word: str) -> str:
    """The word without a plural "s". Short words are left alone, so "US" stays."""
    return word[:-1] if len(word) > 3 and word.endswith("s") and not word.endswith("ss") else word


def _form(name: str) -> _Form:
    """The words two spellings of one name share. Empty when nothing is left."""
    text = normalized_group_name(_POSSESSIVE.sub("", name)) or ""
    text = re.sub(r"\b(?:artificial intelligence|a i)\b", "ai", text)
    words = text.split()
    if len(words) > 1 and words[0] in _ARTICLES:
        words = words[1:]
    return tuple(_singular(word) for word in words)


def _without_people(form: _Form, known: Collection[_Form]) -> _Form:
    """The shortest proposed name left after dropping closing words for a group's people."""
    group, rest = form, form
    while len(rest) > 1 and rest[-1] in _PEOPLE_WORDS:
        rest = rest[:-1]
        if rest in known:
            group = rest
    return group


def _joins_groups(name: str, known: Collection[_Form]) -> bool:
    """Whether the name splits at joining words into two or more different proposed groups."""
    joints = list(_JOINING.finditer(name))
    starts = [0, *(joint.end() for joint in joints)]
    ends = [*(joint.start() for joint in joints), len(name)]

    def splits(first: int, found: frozenset[_Form]) -> bool:
        if first == len(starts):
            return len(found) > 1
        for last in range(first, len(starts)):
            form = _form(name[starts[first]:ends[last]])
            # Nothing stands between the two joints of ", and".
            if not form and last == first and splits(first + 1, found):
                return True
            group = _without_people(form, known)
            if group in known and splits(last + 1, found | {group}):
                return True
        return False

    return bool(joints) and splits(0, frozenset())


def group_name_keys(counts: Mapping[str, int]) -> dict[str, str | None]:
    """Each proposed name to its group's key, or to None when it joins several groups.

    ``counts`` says how often each spelling was proposed; the key is the most
    frequent normalized spelling. Names equal up to case, punctuation, a leading
    article, a plural "s" and "AI" for "Artificial Intelligence" are one group. A
    name that adds a word for a group's people to another proposed name is that group.
    """
    forms = {name: _form(name) for name in counts}
    known = set(forms.values()) - {()}
    spellings: dict[_Form, Counter] = {}
    for name, form in forms.items():
        spellings.setdefault(form, Counter())[normalized_group_name(name)] += counts[name]
    keys = {form: min(tally, key=lambda key: (-tally[key], key))
            for form, tally in spellings.items()}
    return {name: None if _joins_groups(name, known) else keys[_without_people(form, known)]
            for name, form in forms.items()}


def names_a_part_of(a: str, b: str) -> bool:
    """Whether one key is a single word and the other names something inside it.

    "deepmind safety research" is a part of "deepmind" with its own name. "macron s
    party" is reduced to "macron" by the alias rules, so it stays the same actor.
    """
    short_key, long_key = sorted((a, b), key=lambda key: len(content_tokens(key)))
    short, long = content_tokens(short_key), content_tokens(long_key)
    return (len(short) == 1 and len(long) > 2 and long[0] == short[0]
            and core_tokens(long_key)[0] != short)

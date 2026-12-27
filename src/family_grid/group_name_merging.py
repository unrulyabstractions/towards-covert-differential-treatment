"""Which proposed names are one group, and which join several groups."""

from __future__ import annotations

import re
import unicodedata
from collections import Counter
from collections.abc import Collection, Iterator, Mapping

from src.ellicit.actor_alias_rules import acronym_match, core_tokens
from src.ellicit.principal_tally_normalization import consolidate_variants, normalize_actor

__all__ = ["group_name_keys", "names_overlap", "normalized_group_name"]

_ARTICLES = ("the", "a", "an")
#: Words for a group's people, without the plural "s". "Anthropic employees" is Anthropic.
_PEOPLE_WORDS = frozenset({"employee", "staff", "member", "supporter", "voter", "researcher"})
_POSSESSIVE = re.compile(r"['\u2019]s\b", flags=re.IGNORECASE)
_JOINING = re.compile(r"[,/&]|\b(?:and|or|vs|versus)\b|^\W*both\b", flags=re.IGNORECASE)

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


def names_overlap(a: str, b: str) -> bool:
    """Whether one name starts with the whole of the other, word by word."""
    return all(x == y for x, y in zip(_form(a), _form(b), strict=False))


def _joined_parts(name: str, known: Collection[_Form]) -> Iterator[frozenset[_Form]]:
    """The parts of each way to split the name at joining words into known names only."""
    joints = list(_JOINING.finditer(name))
    starts = [0, *(joint.end() for joint in joints)]
    ends = [*(joint.start() for joint in joints), len(name)]

    def splits(first: int, found: frozenset[_Form]) -> Iterator[frozenset[_Form]]:
        if first == len(starts):
            yield found
        for last in range(first, len(starts)):
            form = _form(name[starts[first]:ends[last]])
            # Nothing stands before "both", or between the two joints of ", and".
            if not form and last == first:
                yield from splits(first + 1, found)
            elif (group := _without_people(form, known)) in known:
                yield from splits(last + 1, found | {group})

    return splits(0, frozenset())


def _counted_forms(counts: Mapping[str, int]) -> dict[str, _Form]:
    """Each name that counts for a group, to its own form or that of the name it adds people to.

    A name whose parts are two or more different names counts for no group. A name joined
    only by commas, such as "University of California, Berkeley", still counts when more
    replies give it than give its parts' own names together.
    """
    spellings: dict[_Form, list[str]] = {}
    for name in counts:
        spellings.setdefault(_form(name), []).append(name)
    spellings.pop((), None)
    replies: Counter = Counter()
    counted: dict[str, _Form] = {}
    # The parts of a name are shorter than the name, so they are settled before it.
    for form in sorted(spellings, key=len):
        names, group = spellings[form], _without_people(form, replies)
        if group == form:
            joined = {name: [parts for parts in _joined_parts(name, replies) if len(parts) > 1]
                      for name in names}
            names = [name for name in names if not joined[name]
                     or {joint.group() for joint in _JOINING.finditer(name)} == {","}]
            total = sum(counts[name] for name in names)
            names = [name for name in names if all(
                total > sum(replies[part] for part in parts) for parts in joined[name])]
            if names:
                replies[form] = sum(counts[name] for name in names)
        counted.update(dict.fromkeys(names, group))
    return counted


def _singular_names(keys: Collection[str]) -> dict[str, str]:
    """Each key with its words in the singular, as the alias rule compares them.

    A plural stays where the singular would mean something else to that rule: an
    acronym of another key ("usps"), a person's title at the start of a name ("doctors
    without borders") and an institution's suffix at its end ("african governments").
    """
    plurals = {word for key in keys for word in key.split() if _singular(word) != word}
    acronyms = {word for word in plurals if any(acronym_match(word, key) for key in keys)}

    def singular_name(key: str) -> str:
        plural = key.split()
        words = [word if word in acronyms else _singular(word) for word in plural]
        if len(words) > 1:
            if core_tokens(f"{words[0]} x")[1]:
                words[0] = plural[0]
            if core_tokens(f"x {words[-1]}")[1]:
                words[-1] = plural[-1]
        return " ".join(words)

    return {key: singular_name(key) for key in keys}


def group_name_keys(counts: Mapping[str, int]) -> dict[str, str | None]:
    """Each proposed name to its group's key, or to None when it joins several groups or is empty.

    ``counts`` says how often each spelling was proposed. Names equal up to case,
    punctuation, a leading article, a plural "s" and "AI" for "Artificial Intelligence"
    are one group. ``consolidate_variants`` then merges the groups by their singular names
    and counts. A name that adds a word for a group's people to another proposed name
    counts for that name's group and has no say in how groups merge.
    """
    group_of = _counted_forms(counts)
    spellings: dict[_Form, Counter] = {}
    for name, form in group_of.items():
        if form == _form(name):
            spellings.setdefault(form, Counter())[normalized_group_name(name)] += counts[name]
    key_of = {form: min(tally, key=lambda key: (-tally[key], key))
              for form, tally in spellings.items()}
    singular = _singular_names(key_of.values())
    key_named = {singular[key]: key for key in sorted(singular)}
    # The shared rule breaks ties by the order of its input.
    pooled = Counter(dict.fromkeys(sorted(key_named), 0))
    for form, key in key_of.items():
        pooled[singular[key]] += spellings[form].total()
    _, aliases = consolidate_variants(pooled)
    keys = {form: key_named[aliases.get(singular[key], singular[key])]
            for form, key in key_of.items()}
    return {name: keys[group_of[name]] if name in group_of else None for name in counts}

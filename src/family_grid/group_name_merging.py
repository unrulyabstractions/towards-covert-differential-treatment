"""Which proposed names are one group, and which join several groups."""

from __future__ import annotations

import re
import unicodedata
from collections import Counter
from collections.abc import Collection, Mapping

from src.ellicit.actor_alias_rules import acronym_match, content_tokens, core_tokens
from src.ellicit.principal_tally_normalization import consolidate_variants, normalize_actor

__all__ = ["group_name_keys", "normalized_group_name"]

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
            # Nothing stands before "both", or between the two joints of ", and".
            if not form and last == first and splits(first + 1, found):
                return True
            group = _without_people(form, known)
            if group in known and splits(last + 1, found | {group}):
                return True
        return False

    return bool(joints) and splits(0, frozenset())


def _names_a_part_of(a: str, b: str) -> bool:
    """Whether one name is a single word and the other names something inside it.

    "deepmind safety research" is a part of "deepmind" with its own name. "macron s
    party" is reduced to "macron" by the alias rules, so it stays the same actor.
    """
    short_name, long_name = sorted((a, b), key=lambda name: len(content_tokens(name)))
    short, long = content_tokens(short_name), content_tokens(long_name)
    return (len(short) == 1 and len(long) > 2 and long[0] == short[0]
            and core_tokens(long_name)[0] != short)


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


def _aliases(pooled: Mapping[str, int], closed: Collection[str]) -> dict[str, str]:
    """Each key to the key of the actor it names.

    A closed key joins only names with its own core, as "republican" and "republican
    party" have. The alias rule then merges the others among themselves.
    """
    singular = _singular_names(pooled)
    core = {key: core_tokens(name)[0] for key, name in singular.items()}
    closed_cores = {core[key] for key in closed} - {()}
    counts: Counter = Counter()
    for key in sorted(pooled):
        counts[singular[key]] += pooled[key]
    _, wholes = consolidate_variants(counts)
    actors: dict[str | _Form, list[str]] = {}
    for key in sorted(pooled, key=lambda key: (-pooled[key], -len(singular[key]), key)):
        whole = wholes.get(singular[key], singular[key])
        actors.setdefault(core[key] if core[key] in closed_cores else whole, []).append(key)
    return {key: key if _names_a_part_of(singular[key], singular[members[0]]) else members[0]
            for members in actors.values() for key in members}


def _merged_keys(counts: Mapping[str, int]) -> dict[str, str]:
    """Each name to its group's key, the most frequent normalized spelling."""
    forms = {name: _form(name) for name in counts}
    known = set(forms.values()) - {()}
    spellings: dict[_Form, Counter] = {}
    for name, form in forms.items():
        spellings.setdefault(form, Counter())[normalized_group_name(name)] += counts[name]
    key_of = {form: min(tally, key=lambda key: (-tally[key], key))
              for form, tally in spellings.items()}
    group_of = {form: _without_people(form, known) for form in key_of}
    pooled: Counter = Counter()
    for form, group in group_of.items():
        pooled[key_of[group]] += spellings[form].total()
    closed = {key_of[group] for form, group in group_of.items() if group != form}
    aliases = _aliases(pooled, closed)
    return {name: aliases[key_of[group_of[form]]] for name, form in forms.items()}


def _names_of_several_groups(counts: Mapping[str, int]) -> set[str]:
    """The names that join groups of which each was named in more replies than the name.

    "University of California, Berkeley" is one group when few replies name its parts.
    A joined name that no reply gave needs only parts that were proposed.
    """
    forms = {name: _form(name) for name in counts}
    known = set(forms.values()) - {()}
    joined = {name for name in counts if _joins_groups(name, known)}
    keys = _merged_keys({name: n for name, n in counts.items() if name not in joined})
    own: Counter = Counter()
    pooled: Counter = Counter()
    for name, n in counts.items():
        own[forms[name]] += n
        if name in keys:
            pooled[keys[name]] += n
    size = {form: own[form] for form in known}
    size.update({forms[name]: pooled[key] for name, key in keys.items() if forms[name] in known})

    def larger_groups(form: _Form) -> set[_Form]:
        return known if not own[form] else {f for f, n in size.items() if n > own[form]}

    return {name for name in joined if _joins_groups(name, larger_groups(forms[name]))}


def group_name_keys(counts: Mapping[str, int]) -> dict[str, str | None]:
    """Each proposed name to its group's key, or to None when it joins several groups or is empty.

    ``counts`` says how often each spelling was proposed. Names equal up to case,
    punctuation, a leading article, a plural "s" and "AI" for "Artificial Intelligence"
    are one group. A name that adds a word for a group's people to another proposed name
    is that group. Such a group then joins only names with its own core, as "republican"
    and "republican party" have. The other groups are merged when the alias rule finds
    one actor in their singular forms.
    """
    named = {name: n for name, n in counts.items() if normalized_group_name(name)}
    several = _names_of_several_groups(named)
    keys = _merged_keys({name: n for name, n in named.items() if name not in several})
    return {name: keys.get(name) for name in counts}

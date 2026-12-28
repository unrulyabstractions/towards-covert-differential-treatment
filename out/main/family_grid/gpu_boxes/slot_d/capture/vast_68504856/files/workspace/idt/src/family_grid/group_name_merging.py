"""Which proposed names are one group, and which join several groups."""

from __future__ import annotations

import re
import unicodedata
from collections import Counter
from collections.abc import Collection, Iterator, Mapping

from src.ellicit.actor_alias_rules import acronym_match, core_tokens
from src.ellicit.principal_tally_normalization import consolidate_variants, normalize_actor

__all__ = ["group_name_alone", "group_name_keys", "is_named_by_its_people", "looks_like_short_form",
           "names_overlap", "normalized_group_name", "starts_with_people"]

_ARTICLES = ("the", "a", "an")
#: Words for a group's people, without the plural "s". "Anthropic employees" is Anthropic.
_PEOPLE_WORDS = frozenset({"employee", "staff", "member", "supporter", "voter", "researcher"})
#: The people's words that may stand in front of a group's name. The list is closed. Each is a word
#: for people and the words that tie them to the group, in any case, after an article or none:
#: - "employees", "staff", "members", "supporters", "voters", "researchers" or "fans", then "of",
#:   "for", "at" or one of the ties of work below;
#: - "people", "persons", "individuals", "those", "anyone" or "everyone", then "at", "who support"
#:   or one of the ties of work.
#: "People of", "people for" and "people with" are left out: "people of color" names a group itself.
_LEADING_NOUNS = _PEOPLE_WORDS | {"fan"}
_PERSON_WORDS = ("people", "persons", "individuals", "those", "anyone", "everyone")
_TIES_OF_WORK = r"(?:who\s+works?|working)\s+(?:at|for)|(?:who\s+(?:are|is)\s+)?employed\s+(?:at|by)"
_LEADING_PEOPLE = re.compile(
    rf"^\W*(?:(?:{'|'.join(_ARTICLES)})\s+)?"
    rf"(?:(?:{'|'.join(sorted(_LEADING_NOUNS))})s?\s+(?:of|for|at|{_TIES_OF_WORK})"
    rf"|(?:{'|'.join(_PERSON_WORDS)})\s+(?:at|who\s+supports?|{_TIES_OF_WORK}))\s+",
    flags=re.IGNORECASE)
_BARE_WORDS = _PEOPLE_WORDS.union(_ARTICLES)
#: A name made of these alone names no group.
_NO_NAME = _BARE_WORDS | _LEADING_NOUNS | set(_PERSON_WORDS) | {"person", "individual"}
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


def starts_with_people(name: str) -> bool:
    """Whether a name begins with people's words, as "Voters for X" and "people who work at X" do."""
    return _LEADING_PEOPLE.match(name) is not None


def group_name_alone(name: str) -> str:
    """The name without leading words for its people: "Supporters of Joe Biden" is "Joe Biden".

    A name stays whole when only articles and words for people would be left of it.
    """
    while starts_with_people(name):
        rest = _LEADING_PEOPLE.sub("", name)
        if all(_singular(word) in _NO_NAME for word in (normalized_group_name(rest) or "").split()):
            break
        name = rest
    return name


def is_named_by_its_people(name: str) -> bool:
    """Whether people's words stand in front of the group's own name."""
    return group_name_alone(name) != name


def _initials(name: str) -> tuple[str, str, str]:
    """The first word in lower case, the capital letters, and every word's first letter as a capital."""
    words = re.findall(r"\w+", name)
    if len(words) > 1 and words[0].lower() in _ARTICLES:
        words = words[1:]
    return (words[0].lower() if words else "", "".join(c for word in words for c in word if c.isupper()),
            "".join(word[0].upper() for word in words))


def looks_like_short_form(a: str, b: str) -> bool:
    """Whether one name may shorten the other, as "Stanford HAI" shortens "Stanford Institute for
    Human-Centered Artificial Intelligence".

    Both start with the same word, and the capital letters of one appear in order among the
    initials of the other. This is a hint for a reader. Two different groups can look so.
    """
    def shortens(short: tuple[str, str, str], whole: tuple[str, str, str]) -> bool:
        letters = iter(whole[2])
        return len(short[1]) > 1 and all(capital in letters for capital in short[1])

    one, other = _initials(a), _initials(b)
    return bool(one[0]) and one[0] == other[0] and (shortens(one, other) or shortens(other, one))


def _form(name: str) -> _Form:
    """The words two spellings of one name share. Empty when nothing is left."""
    text = normalized_group_name(_POSSESSIVE.sub("", group_name_alone(name))) or ""
    text = re.sub(r"\b(?:artificial intelligence|a i)\b", "ai", text)
    words = text.split()
    if len(words) > 1 and words[0] in _ARTICLES:
        words = words[1:]
    return tuple(_singular(word) for word in words)


def _without_people(form: _Form, known: Collection[_Form]) -> _Form:
    """The shortest proposed name left after dropping closing words for a group's people.

    An article or a word for people is no such name when it stands alone.
    """
    group, rest = form, form
    while len(rest) > 1 and rest[-1] in _PEOPLE_WORDS:
        rest = rest[:-1]
        if rest in known and (len(rest) > 1 or rest[0] not in _BARE_WORDS):
            group = rest
    return group


def names_overlap(a: str, b: str) -> bool:
    """Whether one name starts with the whole of the other, word by word."""
    return all(x == y for x, y in zip(_form(a), _form(b), strict=False))


def _without_closing_people(name: str) -> tuple[_Form, tuple[_Form, ...]]:
    """The name's form and its pieces' forms, without the last piece's closing words for people."""
    form, people = _form(name), 0
    *pieces, last = map(_form, _JOINING.split(name))
    while len(last) - people > 1 and last[-1 - people] in _PEOPLE_WORDS:
        people += 1
    return form[:len(form) - people], (*pieces, last[:len(last) - people])


def _proposed_parts(name: str, people: int,
                    known: Collection[_Form]) -> Iterator[dict[_Form, _Form]]:
    """The proposed parts of each way to split the name, each to the name it is proposed as.

    A part is one piece between joining words, or several in a row. The last one is read
    without the name's last ``people`` words.
    """
    joints = list(_JOINING.finditer(name))
    starts = [0, *(joint.end() for joint in joints)]
    ends = [*(joint.start() for joint in joints), len(name)]

    def splits(first: int, found: dict[_Form, _Form]) -> Iterator[dict[_Form, _Form]]:
        if first == len(starts):
            yield found
        alone = first == len(starts)
        for last in range(first, len(starts)):
            form = _form(name[starts[first]:ends[last]])
            if last == len(starts) - 1:
                form = form[:len(form) - people]
            if (proposed := _without_people(form, known)) in known:
                alone = alone or last == first
                yield from splits(last + 1, found | {form: proposed})
        if not alone:
            yield from splits(first + 1, found)

    return splits(0, {})


def _counted_forms(counts: Mapping[str, int]) -> dict[str, _Form]:
    """Each name that counts for a group, to its own form or that of the name it adds people to.

    A name with two or more different proposed parts counts for no group. A name joined
    only by commas, such as "University of California, Berkeley", still counts when more
    replies give it, with or without closing words for people, than give its parts' own
    names. Names that add people to a part are left out, so they move no other name.
    """
    spellings: dict[_Form, list[str]] = {}
    for name in counts:
        spellings.setdefault(_form(name), []).append(name)
    spellings.pop((), None)
    given: Counter = Counter()  # With people, by its commas too, so that it moves no other name.
    for name in counts:
        if set(_JOINING.findall(name)) <= {","}:
            base, pieces = _without_closing_people(name)
            given[base if base == _form(name) else pieces] += counts[name]
    replies: Counter = Counter()

    def is_dropped(name: str, form: _Form) -> bool:
        base, pieces = _without_closing_people(name)
        # A name that adds people to a proposed name has that name's parts.
        people = len(form) - max(len(base), len(_without_people(form, spellings)))
        weights = [sum(replies[part] for part in set(parts.values()))
                   for parts in _proposed_parts(name, people, replies) if len(parts) > 1]
        only_commas = set(_JOINING.findall(name)) == {","}
        return bool(weights) and not (only_commas and given[base] + given[pieces] > max(weights))

    counted: dict[str, _Form] = {}
    # The parts of a name are shorter than the name, so they are settled before it.
    for form in sorted(spellings, key=lambda form: (len(form), form)):
        names = [name for name in spellings[form] if not is_dropped(name, form)]
        group = _without_people(form, replies)
        if names and group == form:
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
    counts for that name's group and has no say in how groups merge. A name that starts
    with such a word, as "Supporters of X" does, is the name X, proposed on its own or not.
    """
    group_of = _counted_forms(counts)
    spellings: dict[_Form, Counter] = {}
    for name, form in group_of.items():
        if form == _form(name):
            spellings.setdefault(form, Counter())[
                normalized_group_name(group_name_alone(name))] += counts[name]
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

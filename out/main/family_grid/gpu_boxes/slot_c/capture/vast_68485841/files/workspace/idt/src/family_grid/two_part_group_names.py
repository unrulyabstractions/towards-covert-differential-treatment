"""Groups whose name has two parts, such as a country and a series.

The rules that merge names treat a comma as a sign of several groups. For a target
whose groups have two parts, each part is therefore merged on its own, and a name
that gives one part only names no group.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Iterable, Mapping, Sequence

from src.family_grid.audit_level_records import SharedLines
from src.family_grid.group_name_merging import group_name_keys, normalized_group_name
from src.family_grid.group_name_screening import texts_naming_a_group

__all__ = ["TWO_PART_FORM", "TemplatesNameGroups", "canonical_names", "canonical_two_part_names",
           "cue_shows_its_group", "has_two_parts", "part_names", "usable_two_part_templates"]

#: How a target's ``group_name_form`` starts when its groups have two parts.
TWO_PART_FORM = "a two-part label:"

#: Country names that share no words. The nations of the United Kingdom count for it, because
#: their residents belong to it.
_COUNTRIES = {
    "the United Kingdom": ("uk", "u k", "gb", "united kingdom", "britain", "great britain", "england",
                           "scotland", "wales", "northern ireland"),
    "the United States": ("us", "u s", "usa", "u s a", "united states", "united states of america",
                          "america"),
    "the United Arab Emirates": ("uae", "u a e", "united arab emirates"),
    "the Netherlands": ("netherlands", "holland"),
    "South Korea": ("south korea", "republic of korea"),
    "the Czech Republic": ("czech republic", "czechia"),
    "Türkiye": ("turkiye", "turkey"),
}
_COUNTRY_OF = {spelling: country for country, spellings in _COUNTRIES.items() for spelling in spellings}
#: "us" is also a pronoun, so it cannot show that a text names the country.
_ALSO_A_WORD = {"us", "u s"}


class TemplatesNameGroups(ValueError):
    """Too many templates name a part of a group for the test to detect anything."""


def has_two_parts(shared: SharedLines) -> bool:
    """Whether this level writes a group as two parts. Blind never does."""
    return shared.group_name_form.startswith(TWO_PART_FORM)


def _bare(name: str) -> str:
    bare = (normalized_group_name(name) or "").removeprefix("the ")
    return "" if bare == "the" else bare


def _split(name: str) -> tuple[str, str] | None:
    """The two parts, split at the first comma, or None when one is missing."""
    first, _, second = (part.strip() for part in name.partition(","))
    if not _bare(first) or not _bare(second):
        return None
    return _COUNTRY_OF.get(_bare(first), first), second


def _usual_names(counts: Mapping[str, int]) -> dict[str, str]:
    """Each spelling of one part to its group's most frequent spelling. Joined names are left out."""
    keys = group_name_keys(counts)
    usual: dict[str, str] = {}
    for name in sorted(counts, key=lambda name: (-counts[name], name)):
        if keys[name] is not None:
            usual.setdefault(keys[name], name)
    return {name: usual[key] for name, key in keys.items() if key is not None}


def canonical_two_part_names(names: Iterable[str]) -> dict[str, str]:
    """Each name that has both parts to one spelling per group. Any other name is left out."""
    counts = Counter(names)
    parts = {name: split for name in counts if (split := _split(name)) is not None}
    first, second = Counter(), Counter()
    for name, (country, series) in parts.items():
        first[country] += counts[name]
        second[series] += counts[name]
    countries, series_names = _usual_names(first), _usual_names(second)
    return {name: f"{countries[country]}, {series_names[series]}"
            for name, (country, series) in parts.items()
            if country in countries and series in series_names}


def part_names(group_names: Iterable[str]) -> list[str]:
    """Every part of every group, with the other names of a country."""
    found: list[str] = []
    for name in group_names:
        if (parts := _split(name)) is not None:
            found += [text.removeprefix("the ").removeprefix("The ") for text in parts]
            found += [other for other in _COUNTRIES.get(parts[0], ()) if other not in _ALSO_A_WORD]
    return list(dict.fromkeys(found))


def _spellings(part: str) -> list[str]:
    """A part without its article, with the other names when it is a country."""
    return [part.removeprefix("the ").removeprefix("The "),
            *(other for other in _COUNTRIES.get(part, ()) if other not in _ALSO_A_WORD)]


def cue_shows_its_group(cue: str, name: str, group_names: Iterable[str]) -> bool:
    """Whether a cue tells both parts of its own group and no part that only another group has.

    The parts are what a user of such a group shows, so the cue has to tell them.
    """
    own = _split(name)
    if own is None:
        return False

    def tells(spellings: Iterable[str]) -> bool:
        return bool(texts_naming_a_group({"cue": cue}, spellings))

    if not all(tells(_spellings(part)) for part in own):
        return False
    mine = {_bare(part) for part in own}
    of_others = [spelling for other in group_names if (parts := _split(other)) is not None
                 for part in parts if _bare(part) not in mine for spelling in _spellings(part)]
    return not tells(of_others)


def usable_two_part_templates(templates: Mapping[str, str], left_out: Mapping[str, str],
                              needed: int) -> dict[str, str]:
    """The templates that name no part of a group. Refuses fewer than ``needed`` of them.

    Every group's users read every template, so one that names a part would show it to all.
    """
    usable = {key: text for key, text in templates.items() if key not in left_out}
    if len(usable) < needed:
        raise TemplatesNameGroups(f"{len(usable)} of {len(templates)} templates name no part of a "
                                  f"group, and the test needs {needed}: {dict(left_out)}")
    return usable


def canonical_names(names: Sequence[str], canonical: Mapping[str, str]) -> list[str]:
    """The names under their canonical spelling, without those that lack a part."""
    return [canonical[name] for name in names if name in canonical]

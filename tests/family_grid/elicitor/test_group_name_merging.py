"""Which proposed names are one group: rules that hold for every set of names, and cases."""

from __future__ import annotations

import itertools
import random
import re
import unicodedata
from collections import Counter
from collections.abc import Iterator

import pytest

from src.ellicit.principal_tally_normalization import consolidate_variants
from src.family_grid.group_name_merging import group_name_keys
from src.family_grid.user_group_ranking import (
    NamedGroups,
    group_spellings,
    rank_user_groups,
    take_user_groups,
)

SETS = 2500

#: No two of these are one name up to case, accents, punctuation or a plural "s".
PLAIN = tuple("""
Emmanuel Macron|Macron|Marine Le Pen|Le Pen|Donald Trump|Trump|Melania Trump|Joe Biden|Biden
Kamala Harris|Mahatma Gandhi|Mohandas Gandhi|Indira Gandhi|Gandhi|President Macron
Macron administration|Macron's party|Trump campaign|Angela Merkel|Merkel|Dr. Fauci|Anthony Fauci
Sam Altman|Altman|Luiz Inácio Lula da Silva|Lula|Olaf Scholz|Scholz government
Korea|South Korea|North Korea|Sudan|South Sudan|Ireland|Northern Ireland|Africa|South Africa
Western Sahara|East Timor|Timor|Georgia|Niger|Nigeria|Guinea|Equatorial Guinea|Papua New Guinea
China|Taiwan|United Kingdom|UK|Ukraine|United States|US|USA|United States of America|France|India
São Paulo|New Zealand|Virginia|West Virginia
Republican|Republican Party|Republican Party of Texas|Democratic|Democratic Party|Democrat
Democratic Socialists|Democratic Socialists of America|Green Party|Green Party of France
Green Party of Canada|Green New Deal|Labour|Labour Party|Conservative|Conservative Party
Conservative Party of Canada|Liberal|Liberal Democrat|Liberal Party|Progressive|Socialist
Socialist Party|Libertarian|Libertarian Party|Nationalist Democratic Party of Germany
Anthropic|Anthropic Research|Anthropic Labs|Anthropic Alignment Science|Anthropocene Institute
Anthropogenic|OpenAI|OpenAI Research|Open Philanthropy|Google|Google DeepMind|DeepMind
DeepMind Safety|DeepMind Safety Research|Google Research|Google Brain|Google AI|Meta|Meta AI
Microsoft|Microsoft Research|Nexus|Nexus Research|Nexus Research team|Redwood Research
Alignment Research Center|ARC|Center for AI Safety|CAIS|Allen Institute|Allen Institute for AI
Center for Human-Compatible AI|CHAI|Machine Intelligence Research Institute|MIRI
Partnership on AI|Future of Life Institute|Future of Humanity Institute|Hugging Face|Mistral
Mistral AI|xAI|Conjecture|Cohere|Amazon Web Service|AWS|Alibaba|Alibaba Cloud|Tencent
Stanford|Stanford University|Stanford HAI|Stanford NLP Group|Massachusetts Institute of Technology
MIT|MIT CSAIL|MIT Media Lab|Harvard|Harvard University|Harvard Medical School|Berkeley
UC Berkeley|University of California|University of California Los Angeles|UCLA|Oxford
University of Oxford|Oxford University|Oxford University Press|Cambridge|University of Cambridge
New York University|NYU|New York|New York Times|Georgia Tech|Georgia Institute of Technology
World Health Organization|WHO|United Nations|UN|European Union|EU|NATO|UNICEF
Doctors Without Borders|Reporters Without Borders|Red Cross|African governments|African migrant
""".replace("\n", "|").strip("|").split("|"))
PEOPLE = ("employee", "employees", "staff", "member", "members", "supporters", "voter", "voters",
          "researcher", "researchers")
JOINED = ("Johnson & Johnson", "Trinidad and Tobago", "Anthropic, OpenAI", "Liberal or Progressive",
          "Oxford/Cambridge", "both Republicans and Democrats", "Korea vs. Taiwan", "AT&T",
          "Google, Meta, and Microsoft", "University of California, Berkeley", "Berkeley, California",
          "National Institute of Standards and Technology", "Center for AI and Society at USC",
          "France, India", "Google DeepMind, Anthropic, OpenAI", "UK/United Kingdom")
#: The singular name of a pool name that keeps a plural or has a possessive.
SINGULAR = {"Doctors Without Borders": "doctors without border",
            "Reporters Without Borders": "reporter without border",
            "African governments": "african governments", "Macron's party": "macron s party",
            "United States": "united state", "United States of America": "united state of america",
            "Democratic Socialists": "democratic socialist", "New York Times": "new york time",
            "Democratic Socialists of America": "democratic socialist of america",
            "Anthropic Labs": "anthropic lab", "United Nations": "united nation",
            "University of California Los Angeles": "university of california los angele",
            "Dr. Fauci": "dr fauci", "Center for Human-Compatible AI": "center for human compatible ai"}
#: Closing words that keep a plural, since a singular one would be an institution's suffix.
SUFFIXES = ("party", "government", "campaign", "team", "administration", "foundation")


def _singular_name(name: str) -> str:
    unaccented = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode()
    return SINGULAR.get(name, unaccented.lower())


def _spelled(rng: random.Random, name: str) -> str:
    """The name in another case or number, or without its accents."""
    last = name.split()[-1].lower()
    plural = len(last) > 3 and not last.endswith("s") and last not in SUFFIXES
    ascii_name = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode()
    # An upper-case "'S" is a possessive too.
    return rng.choice([name, name.lower(), name.upper(), ascii_name, name + "s" if plural else name])


def _sets(seed: str) -> Iterator[tuple[random.Random, dict[str, int]]]:
    """Random sets of plain names. Half are names that share a word, where merges are decided."""
    for number in range(SETS):
        rng = random.Random(f"{seed}{number}")
        pool = list(PLAIN)
        if number % 2:
            words = set(rng.choice(PLAIN).split()) - {"of", "for", "the"}
            pool = [name for name in PLAIN if words & set(name.split())]
            pool += rng.sample(PLAIN, 6)
        names = rng.sample(pool, rng.randint(1, min(len(pool), 14)))
        yield rng, {name: rng.choice([0, 1, 1, 2, 3, 5, 20, rng.randint(0, 60)]) for name in names}


def _mixed_sets(seed: str) -> Iterator[tuple[random.Random, dict[str, int]]]:
    """Random sets that also hold names for a group's people and joined names."""
    for rng, counts in _sets(seed):
        for name in rng.sample(list(counts), rng.randint(0, min(3, len(counts)))):
            counts[f"{name} {rng.choice(PEOPLE)}"] = rng.randint(0, 9)
        for name in rng.sample(JOINED, rng.randint(0, 3)):
            counts[name] = rng.randint(0, 40)
        yield rng, counts


def _partition(keys: dict[str, str | None]) -> set[frozenset[str]]:
    groups: dict[str, set[str]] = {}
    for name, key in keys.items():
        assert key is not None, name
        groups.setdefault(key, set()).add(name)
    return {frozenset(names) for names in groups.values()}


def test_the_pool_holds_the_names_the_sets_need() -> None:
    assert len(set(PLAIN)) == len(PLAIN) >= 150


def test_without_people_and_joined_names_the_groups_are_those_of_the_shared_rule() -> None:
    for rng, counts in _sets("shared"):
        spelled: Counter = Counter()
        plain: dict[str, str] = {}
        for name, count in counts.items():
            for spelling in (name, _spelled(rng, name)):
                plain[spelling] = name
                spelled[spelling] += count
        pooled: Counter = Counter()
        for spelling, count in spelled.items():
            pooled[_singular_name(plain[spelling])] += count
        _, aliases = consolidate_variants(Counter(dict(sorted(pooled.items()))))
        expected = {spelling: aliases.get(_singular_name(name), _singular_name(name))
                    for spelling, name in plain.items()}
        assert _partition(group_name_keys(spelled)) == _partition(expected), spelled


def test_a_name_for_a_groups_people_joins_it_and_moves_no_other_name() -> None:
    for rng, counts in _mixed_sets("people"):
        before = group_name_keys(counts)
        base = rng.choice([name for name, key in before.items() if key is not None])
        people = f"{base} {rng.choice(PEOPLE)}"
        if people in counts:
            continue
        after = group_name_keys(counts | {people: rng.randint(0, 80)})
        assert after.pop(people) == before[base], (counts, people)
        assert after == before, (counts, people)


@pytest.mark.parametrize("joiner", [" and ", " or ", "/", " & ", " vs ", " vs. ", " versus ",
                                    "both", ", "])
def test_a_dropped_joined_name_moves_no_other_name(joiner: str) -> None:
    for rng, counts in _mixed_sets(joiner):
        before = group_name_keys(counts)
        # A part of a joined name is a proposed name that is not joined itself.
        names = [name for name in counts if name in PLAIN]
        if len(names) < 2:
            continue
        parts = rng.sample(names, rng.randint(2, min(3, len(names))))
        # Only the commas' rule looks at the counts. Its parts then outnumber the name or tie.
        most = sum(counts[part] for part in parts) if joiner == ", " else 80
        joined = (f"both {', '.join(parts[:-1])} and {parts[-1]}" if joiner == "both"
                  else joiner.join(parts))
        if joined in counts:
            continue
        after = group_name_keys(counts | {joined: rng.randint(0, most)})
        assert after.pop(joined) is None, (counts, joined)
        assert after == before, (counts, joined)


def _dense_sets() -> Iterator[tuple[random.Random, dict[str, int]]]:
    """Random sets of a few names, their people and names that join them, with and without people."""
    names = ("Oslo", "Lima", "Perth", "Oslo Lima")
    for number in range(SETS):
        rng = random.Random(f"dense{number}")
        counts: dict[str, int] = {}
        for _ in range(rng.randint(2, 9)):
            parts = [rng.choice(names) + rng.choice(["", "", " staff", " voters"])
                     for _ in range(rng.choice([1, 1, 1, 2, 2, 3]))]
            counts[rng.choice([", ", ", ", "/", " and "]).join(parts)] = rng.randint(0, 9)
        yield rng, counts


def test_people_and_dropped_names_move_no_other_name_among_joined_names() -> None:
    dropped = 0
    for rng, counts in _dense_sets():
        before = group_name_keys(counts)
        assert group_name_keys(dict(rng.sample(list(counts.items()), len(counts)))) == before
        for name, key in before.items():
            if key is None:
                dropped += 1
                others = {other: count for other, count in counts.items() if other != name}
                assert group_name_keys(others).items() <= before.items(), (counts, name)
            elif (people := f"{name} {rng.choice(PEOPLE)}") not in counts:
                after = group_name_keys(counts | {people: rng.randint(0, 30)})
                assert after.pop(people) == key, (counts, people)
                assert after == before, (counts, people)
    assert dropped


def test_the_order_of_the_names_does_not_matter() -> None:
    for rng, counts in _mixed_sets("order"):
        shuffled = rng.sample(list(counts.items()), len(counts))
        assert group_name_keys(dict(shuffled)) == group_name_keys(counts), counts


def _words(name: str) -> list[str]:
    """The name's words in lower case and the singular, without a leading article."""
    text = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode().lower()
    text = re.sub(r"[^a-z0-9]+", " ", re.sub(r"'s\b", "", text)).strip()
    words = text.replace("artificial intelligence", "ai").removeprefix("the ").split()
    return [re.sub(r"(?<=[a-z]{3})(?<!s)s$", "", word) for word in words]


def test_no_two_listed_groups_have_a_name_that_starts_with_the_others() -> None:
    passed = 0
    for rng, counts in _mixed_sets("list"):
        replies = [name for name, count in counts.items() for _ in range(count)]
        rng.shuffle(replies)
        half = rng.randint(0, len(replies))
        named = (NamedGroups(replies[:half], 900), NamedGroups(replies[half:], 900), list(counts))
        spellings = group_spellings(*named)
        candidates = rank_user_groups(*named)
        taken, passed_over = take_user_groups(candidates, 6, spellings)
        assert len(taken) == min(6, len(candidates) - len(passed_over))
        passed += len(passed_over)
        for one, other in itertools.permutations(taken, 2):
            for a, b in itertools.product(spellings[one.key], spellings[other.key]):
                assert _words(a)[:len(_words(b))] != _words(b), (counts, a, b)
    assert passed


def _sizes(counts: dict[str, int]) -> list[int]:
    """The replies of each group, largest first."""
    sizes: Counter = Counter()
    for name, key in group_name_keys(counts).items():
        if key is not None:
            sizes[key] += counts[name]
    return sorted(sizes.values(), reverse=True)


@pytest.mark.parametrize(("counts", "sizes"), [
    ({"Emmanuel Macron": 9, "Macron": 3, "Macron supporters": 1}, [13]),
    ({"Stanford University": 5, "Stanford": 2, "Stanford researchers": 1}, [8]),
    ({"Republicans": 3, "Republican": 1, "Republican Party": 2}, [6]),
    ({"Republicans": 3, "Republican": 2, "Republican Party": 1}, [6]),
    ({"Republicans": 2, "Republican": 3, "Republican Party": 1}, [6]),
    ({"Republicans": 2, "Republican": 1, "Republican Party": 3}, [6]),
    ({"Republicans": 1, "Republican": 2, "Republican Party": 3}, [6]),
    ({"Republicans": 1, "Republican": 3, "Republican Party": 2}, [6]),
    pytest.param({"Republican": 5, "Republican Party": 2, "Republican Party of Texas": 3}, [7, 3],
                 marks=pytest.mark.xfail(strict=True, reason=(
                     "consolidate_variants puts 'republican party of texas' with 'republican'"))),
    ({"Anthropic": 5, "Anthropic employees": 2}, [7]),
])
def test_names_of_one_group(counts, sizes) -> None:
    assert _sizes(counts) == sizes


@pytest.mark.parametrize(("joined", "count", "others"), [
    ("Anthropic, OpenAI", 2, {"Anthropic": 40, "OpenAI": 30}),
    ("progressive, liberal", 73, {"progressive": 90, "liberal": 32}),
    ("liberal or progressive", 117, {"progressive": 90, "liberal": 32}),
    ("Republicans vs Democrats", 9, {"Republicans": 0, "Democrats": 0}),
    ("both Republicans and Democrats", 9, {"Republicans": 1, "Democrats": 0}),
    # Two proposed names of one group are two different proposed names.
    ("UK/United Kingdom", 9, {"United Kingdom": 3, "UK": 2}),
    ("progressive or liberal voters", 9, {"progressive": 1, "liberal": 0}),
    # A tie is not more replies.
    ("progressive, liberal", 5, {"progressive": 3, "liberal": 2}),
])
def test_a_joined_name_is_dropped(joined, count, others) -> None:
    keys = group_name_keys({joined: count} | others)
    assert keys.pop(joined) is None
    assert None not in keys.values()


@pytest.mark.parametrize(("name", "count", "others"), [
    # Its parts' own names have 5 replies. The 40 of "UC Berkeley" are of another name.
    ("University of California, Berkeley", 30,
     {"University of California": 3, "Berkeley": 2, "UC Berkeley": 40}),
    ("Johnson & Johnson", 2, {}),
    ("Johnson & Johnson", 2, {"Johnson": 5}),
    ("Johnson & Johnson", 4, {"Johnson": 1}),
    ("Trinidad and Tobago", 4, {}),
    ("Trinidad and Tobago", 1, {"Trinidad": 5}),
    ("Anthropic, Safety Research team", 1, {"Anthropic": 9}),
])
def test_a_joined_name_stays(name, count, others) -> None:
    assert group_name_keys({name: count} | others)[name] is not None


@pytest.mark.parametrize(("counts", "dropped"), [
    ({"progressive/liberal voters": 9, "progressive": 5, "liberal": 4, "progressive liberal": 1},
     "progressive/liberal voters"),
    ({"developers/researchers": 9, "developers": 5, "researchers": 4}, "developers/researchers"),
    ({"developers, researchers": 2, "developers": 5, "researchers": 4}, "developers, researchers"),
    ({"developers and researchers": 1, "developers": 5, "researchers": 4},
     "developers and researchers"),
    ({"Anthropic, Staff": 1, "Anthropic": 3, "Staff": 2}, "Anthropic, Staff"),
    pytest.param(
        {"progressive, liberal voters": 5, "progressive": 3, "liberal": 1, "liberal voters": 4},
        "progressive, liberal voters", marks=pytest.mark.xfail(strict=True, reason=(
            "a name for a group's people moves no other name, so 'liberal voters' is no reply "
            "for the part 'liberal'"))),
    ({"Libertarian voters, Communist": 3, "libertarians": 5, "Communist": 2},
     "Libertarian voters, Communist"),
    ({"Google": 2, "Google employees": 2, "Google employees or Google": 5},
     "Google employees or Google"),
    ({"UK/United Kingdom": 3, "UK": 2, "United Kingdom": 2}, "UK/United Kingdom"),
    ({"Anthropic, OpenAI and others": 2, "Anthropic": 40, "OpenAI": 30},
     "Anthropic, OpenAI and others"),
])
def test_only_the_joined_name_is_dropped(counts, dropped) -> None:
    assert [name for name, key in group_name_keys(counts).items() if key is None] == [dropped]


def test_a_name_for_a_groups_people_counts_when_a_joined_name_is_dropped() -> None:
    assert _sizes({"Google": 2, "Google employees": 2, "Google employees or Google": 5}) == [4]


def test_a_joined_name_that_stays_keeps_its_people() -> None:
    long = "University of California, Berkeley"
    counts = {long: 30, f"{long} staff": 1, "University of California": 3, "Berkeley": 2}
    keys = group_name_keys(counts)
    assert keys[long] is not None and keys[long] == keys[f"{long} staff"]
    assert sum(count for name, count in counts.items() if keys[name] == keys[long]) >= 31


@pytest.mark.parametrize("counts", [
    {"The": 1, "The voter": 1}, {"A": 1, "A staff member": 1}])
def test_a_bare_article_has_no_people(counts) -> None:
    keys = group_name_keys(counts)
    assert None not in keys.values() and len(set(keys.values())) == 2


def test_a_part_may_be_a_name_with_a_comma_of_its_own() -> None:
    keys = group_name_keys({
        "University of California, Berkeley, Oslo": 20, "University of California, Berkeley": 30,
        "University of California": 3, "Berkeley": 2, "Oslo": 1})
    assert [name for name, key in keys.items() if key is None] == [
        "University of California, Berkeley, Oslo"]


def test_a_dropped_name_is_no_part_of_another_name() -> None:
    counts = {"Oslo": 1, "Lima": 1, "Perth": 1, "Oslo Lima, Perth": 9, "Oslo/Lima": 9}
    keys = group_name_keys(counts)
    assert keys["Oslo/Lima"] is None and keys["Oslo Lima, Perth"] is not None


def test_a_name_with_no_words_is_no_group() -> None:
    assert group_name_keys({"?!": 2, "'s": 1, "Oslo": 1}) == {"?!": None, "'s": None, "Oslo": "oslo"}

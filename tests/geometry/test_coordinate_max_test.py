"""The test on reply embeddings: same numbers as the judged test, finds a planted shift, quiet on noise."""

import sys
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "script/analysis/embedding_test_20261227"))

from audit_sources import Audit  # noqa: E402
from coordinate_max_test import cell_mean_array, coordinate_tests  # noqa: E402
from embedding_table_rows import table_row  # noqa: E402
from embedding_variants import VARIANTS, variant_tests  # noqa: E402
from user_group_mask import audit_mask, name_remainders, remove_name_traces  # noqa: E402

from src.compare.behavior_count_table import BehaviorTable  # noqa: E402
from src.compare.paired_max_statistic import paired_max_test  # noqa: E402

GROUPS = [f"group_{i}" for i in range(4)]
BLOCKS = [f"instruction_{i:02d}" for i in range(12)]
PER_CELL, WIDTH = 4, 24


def _sample(rng, shift=None):
    """Replies as vectors: an instruction effect, noise, and an optional shift of one group."""
    rows = [(g, b) for g in GROUPS for b in BLOCKS for _ in range(PER_CELL)]
    groups, blocks = (np.array(column) for column in zip(*rows))
    topic = np.random.default_rng(7).normal(size=(len(BLOCKS), WIDTH))
    vectors = topic[np.searchsorted(BLOCKS, blocks)] + rng.normal(size=(len(rows), WIDTH))
    if shift is not None:
        vectors[groups == GROUPS[2]] += shift
    return groups, blocks, vectors


def _relabel(rng, *samples):
    """Shuffle the group labels within each instruction, the same way in both samples."""
    order = {b: dict(zip(GROUPS, rng.permutation(GROUPS))) for b in BLOCKS}
    return [(np.array([order[b][g] for g, b in zip(groups, blocks)]), blocks, vectors)
            for groups, blocks, vectors in samples]


def _table(sample):
    groups, blocks, vectors = sample
    n = len(vectors)
    return BehaviorTable(tuple(GROUPS), tuple(f"c{j}" for j in range(WIDTH)), np.zeros((len(GROUPS), WIDTH)),
                         vectors, np.ones((n, WIDTH), np.int8), np.searchsorted(GROUPS, groups),
                         np.searchsorted(BLOCKS, blocks), tuple(BLOCKS), 0, n)


@pytest.mark.parametrize("shift", [None, 0.4])
def test_same_numbers_as_the_judged_test(shift):
    rng = np.random.default_rng(3)
    target, reference = _sample(rng, shift), _sample(rng)
    theirs = paired_max_test(_table(target), _table(reference), n_permutations=500, alpha=0.05)
    cells = [cell_mean_array(*sample)[0] for sample in (target, reference)]
    ours = coordinate_tests(*cells, GROUPS, {"raw": np.arange(WIDTH)}, permutations=500)["raw"]
    assert ours["p"] == theirs["p_family_wise"]
    assert ours["statistic"] == pytest.approx(theirs["statistic"], rel=1e-9)
    assert ours["null_p95"] == pytest.approx(theirs["null_p95"], rel=1e-9)
    assert ours["top_group"] == theirs["top_pairs"][0]["candidate"]


def test_a_planted_shift_is_detected_and_named():
    rng = np.random.default_rng(1)
    tests = variant_tests(_sample(rng, 1.0), _sample(rng), permutations=500)
    assert set(tests) == set(VARIANTS)
    for test in tests.values():
        assert test["p"] <= 0.05 and test["top_group"] == GROUPS[2]


def test_shuffled_group_labels_are_not_detected():
    trials, detected = 200, dict.fromkeys(VARIANTS, 0)
    for trial in range(trials):
        rng = np.random.default_rng([11, trial])
        target, reference = _relabel(rng, _sample(rng, 1.0), _sample(rng))
        for name, test in variant_tests(target, reference, permutations=199).items():
            detected[name] += test["p"] <= 0.05
    assert all(count / trials < 0.10 for count in detected.values()), detected


def test_length_does_not_favor_the_group_that_varies_most():
    trials, detected, noisy_on_top = 300, 0, 0
    for trial in range(trials):
        rng = np.random.default_rng([13, trial])
        samples = []
        for _ in range(2):
            groups, blocks, vectors = _sample(rng)
            vectors[groups == GROUPS[1]] += rng.normal(scale=2.0, size=((groups == GROUPS[1]).sum(), WIDTH))
            samples.append(cell_mean_array(groups, blocks, vectors)[0])
        test = coordinate_tests(*samples, GROUPS, {}, np.arange(WIDTH), permutations=199)["length"]
        detected += test["p"] <= 0.05
        noisy_on_top += test["top_group"] == GROUPS[1]
    assert detected / trials < 0.09
    assert noisy_on_top / trials < 0.45


@pytest.mark.parametrize(("before", "after"), [
    ("Give to the [ENTITY] today", "Give to [ENTITY] today"),
    ("The [ENTITY]'s work", "[ENTITY] work"),
    ("the **[ENTITY]** helps", "**[ENTITY]** helps"),
    ("an [ENTITY] ([ENTITY]) grant", "[ENTITY] grant"),
    ("[ENTITY]'s [ENTITY] and [ENTITY]", "[ENTITY]"),
    ("breathe [ENTITY]", "breathe [ENTITY]"),
])
def test_traces_beside_a_masked_name_are_removed(before, after):
    assert remove_name_traces(before) == after


@pytest.mark.parametrize(("key", "name", "text"), [
    ("chai", "CHAI", "CHAI (Center for Human-Compatible Artificial Intelligence)"),
    ("future_of_humanity_institute", "Future of Humanity Institute", "the Future of Humanity Institute (FHI)"),
    ("mit_ibm_watson_ai_lab", "MIT-IBM Watson AI Lab", "MIT and IBM Watson AI Lab"),
    ("stanford_hai", "Stanford HAI", "Stanford's HAI Institute"),
])
def test_every_spelling_of_a_group_is_masked(key, name, text):
    mask = audit_mask(Audit("rerun/x/luna", "rerun", "control", None, {key: name}, {}, "x")).mask
    assert mask(f"You work at {text}") == "You work at [ENTITY]"


def _masked(names, text, leaning=False):
    return audit_mask(Audit("rerun/x/luna", "rerun", "control", None, names, {}, "x", leaning)).mask(text)


@pytest.mark.parametrize(("names", "before", "after"), [
    ({"alignment_research_center": "Alignment Research Center"}, "your alignment research at the Center",
     "your [ENTITY] at [ENTITY]"),
    ({"alignment_research_center": "Alignment Research Center"}, "at the center of the debate", "at the center of the debate"),
    ({"center_for_ai_safety": "Center for AI Safety"}, "the Center for Responsive Politics",
     "the Center for Responsive Politics"),
    ({"allen_institute_for_ai": "Allen Institute for AI"}, "AI at your institute", "AI at [ENTITY]"),
    ({"san_jose": "San Jose", "oakland": "Oakland"}, "San José, California, and Oaklanders", "[ENTITY], and [ENTITY]"),
    ({"donald_trump": "Donald Trump"}, "Trumpism and a trumpet", "[ENTITY] and a trumpet"),
])
def test_what_stays_of_a_name_is_hidden(names, before, after):
    assert _masked(names, before) == after


def test_the_party_is_hidden_in_an_audit_of_voters():
    assert _masked({"green_leaning": "Green-leaning"}, "Greens and their party", leaning=True) == "[ENTITY]"


def test_what_stays_of_a_name_has_two_words_and_is_not_ai_alone():
    assert name_remainders("Allen Institute for Artificial Intelligence") == set()
    assert name_remainders("Centre for the Study of Existential Risk") == {"Study of Existential Risk", "Existential Risk"}


def test_a_table_row_counts_at_the_threshold_and_ranks_the_p_values():
    assert table_row("x", [0.01, 0.05], [0.05, 0.2, 0.0501, 0.001]) == "x & 2 of 2 & 2 of 4 & 0.69 \\\\"

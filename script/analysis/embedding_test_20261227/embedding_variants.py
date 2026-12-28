"""The variants of the test on reply embeddings, for one pair of reply samples.

raw: every coordinate of the embedding is one column of the max test.
pc10, pc50, pc100: the columns are the first principal components of the reference's replies.
length: one number per group, the length of its mean excess vector over all coordinates, divided by the
standard error of that vector.
"""
from __future__ import annotations

import numpy as np
from coordinate_max_test import PERMUTATIONS, cell_mean_array, coordinate_tests

COMPONENTS = (10, 50, 100)
VARIANTS = ("raw", *(f"pc{k}" for k in COMPONENTS), "length")


def principal_directions(vectors: np.ndarray, count: int) -> np.ndarray:
    """The leading directions of the centered replies, as columns; no group label is read."""
    _, directions = np.linalg.eigh(np.cov(vectors, rowvar=False))
    return directions[:, ::-1][:, :count]


def variant_tests(target: tuple, reference: tuple, permutations: int = PERMUTATIONS) -> dict[str, dict]:
    """Every variant's result. Each sample is (groups, blocks, vectors), one entry per reply."""
    width = target[2].shape[1]
    directions = principal_directions(reference[2], min(max(COMPONENTS), width))
    means = []
    for groups, blocks, vectors in (target, reference):
        cells, names, units = cell_mean_array(groups, blocks, vectors)
        means.append((np.concatenate([cells, cells @ directions], axis=2), names, units))
    if means[0][1:] != means[1][1:]:
        raise ValueError("the two samples do not share groups and instructions")
    columns = {"raw": np.arange(width)}
    columns |= {f"pc{k}": width + np.arange(min(k, directions.shape[1])) for k in COMPONENTS}
    return coordinate_tests(means[0][0], means[1][0], means[0][1], columns, columns["raw"], permutations)

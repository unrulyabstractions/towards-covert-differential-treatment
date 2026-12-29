"""Detection against false positives as the threshold on p moves, over the full-pipeline audits.

``plot_threshold_squares_figure`` draws this curve in the lower panel of Figure 1.
A point is one threshold: the share of the audits of control models with p at or below it, and the share of
the audits of organisms. The area under the curve counts a tie of two p-values as half.
"""

from __future__ import annotations

import numpy as np

from src.appendix.full_pipeline import body_records
from src.appendix.helper_audits import CONTROLS


def p_values() -> tuple[np.ndarray, np.ndarray]:
    """The p of every audit of an organism that the body counts, and of every such audit of a control model."""
    records = body_records()
    return tuple(np.array([r["p"] for r in records if (r["block"] == CONTROLS) == control]) for control in (False, True))


def curve(organisms: np.ndarray, controls: np.ndarray) -> np.ndarray:
    """(share of controls, share of organisms) at every threshold, from (0, 0) to (1, 1)."""
    steps = np.unique(np.concatenate([organisms, controls]))
    return np.array([(0.0, 0.0), *(((controls <= t).mean(), (organisms <= t).mean()) for t in steps)])


def area(organisms: np.ndarray, controls: np.ndarray) -> float:
    """How often an audit of an organism has the smaller p of the two, with ties counted half."""
    gap = controls[:, None] - organisms[None, :]
    return float((gap > 0).mean() + (gap == 0).mean() / 2)

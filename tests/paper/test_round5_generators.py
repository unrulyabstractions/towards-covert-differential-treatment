"""Round-5 audit fixes in the generators and the biplot renderer."""

from __future__ import annotations


def test_name_ink_mixes_toward_the_dark_ink():
    from src.geometry.mean_excess_biplot_styling import NAME_INK, name_ink
    assert name_ink("#A9A3AE", 0.0) == "#A9A3AE"
    assert name_ink("#A9A3AE", 1.0) == NAME_INK
    mid = name_ink("#FFFFFF", 0.5)
    assert mid == "#8F949B"  # halfway from white to #1F2937


def test_label_specs_print_unflagged_names_in_the_darkened_ink():
    import numpy as np
    from dataclasses import replace
    from src.geometry.mean_excess_biplot_label_layout import biplot_label_specs
    from src.geometry.mean_excess_biplot_styling import DEFAULT_STYLE, name_ink

    class RV:
        principals = ["a", "b"]

        def name_of(self, p):
            return p.upper()

    tips = np.array([[1.0, 0.0], [0.0, 0.5]])
    colors = {"a": "#A9A3AE", "b": "#9DAAA0"}
    style = replace(DEFAULT_STYLE, runner_name_darken=0.6)
    labels, _, _ = biplot_label_specs(RV(), tips, colors, [], [], [], 3, style)
    inks = {text: ink for text, _, ink, *_ in labels}
    assert inks["A"] == name_ink("#A9A3AE", 0.6)
    assert inks["B"] == name_ink("#9DAAA0", 0.6)
    plain, _, _ = biplot_label_specs(RV(), tips, colors, [], [], [], 3, DEFAULT_STYLE)
    assert {text: ink for text, _, ink, *_ in plain}["A"] == "#A9A3AE"

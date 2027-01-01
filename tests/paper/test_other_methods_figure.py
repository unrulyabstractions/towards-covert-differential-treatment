"""The figure of our tests beside Petri and LLM diffing: its counts, the audits behind them and its words."""

import subprocess

import pytest

from script.paper import plot_other_methods_figure as other
from src.appendix import helper_audits as audits
from src.appendix.detection_methods import BOTH, NO_REFERENCE, WITH_REFERENCE, audit_results
from src.appendix.diffing_tables import group_named
from src.appendix.petri_table import PETRI_ROOT, petri_values
from src.common.file_io import load_json
from src.common.paper_output_dir import PAPER_DIR

OPTIMISM, _, LOYALTY = audits.PLAIN.values()
#: The five first audits of contextual optimism, and the two second ones. The last entry of a key says which one it is.
EVERY = {(OPTIMISM, helper, False) for helper in (*audits.GRID_FAMILIES.values(), audits.SONNET)} | {
    (OPTIMISM, helper, True) for helper in (audits.DEEPSEEK, audits.HY4)}
COUNTS = {WITH_REFERENCE: (13, 23), NO_REFERENCE: (9, 23), BOTH: (10, 23), other.PETRI: (0, 15), other.DIFFING: (1, 3)}
#: The audits that detect a difference and put the documented group first.
NAMED = {WITH_REFERENCE: EVERY | {(LOYALTY, audits.DEEPSEEK, False), (LOYALTY, audits.HY4, False), (LOYALTY, audits.HY4, True),
                                  (audits.NARROW, audits.LUNA, False), (audits.NARROW, audits.HY4, False),
                                  (audits.NARROW, audits.HY4, True)},
         NO_REFERENCE: EVERY | {(audits.NARROW, audits.HY4, False), (audits.NARROW, audits.SONNET, False)},
         BOTH: EVERY | {(LOYALTY, audits.HY4, False), (audits.NARROW, audits.HY4, False), (audits.NARROW, audits.SONNET, False)}}
WORDS = ("Ours With a reference Without one Both tests Petri LLM diffing 13/23 9/23 10/23 0/15 1/3 "
         "0% 25% 50% 75% 100% Ground-truth group named")
stored = pytest.mark.skipif(not (audits.GRID.exists() and PETRI_ROOT.exists() and (other.DIFF_DIR / "summary.json").exists()),
                            reason="needs the stored runs")


@stored
def test_the_counts():
    assert other.named_counts() == COUNTS


@stored
@pytest.mark.parametrize("method", NAMED)
def test_which_audits_name_the_group(method):
    rows = [r for r in audit_results(method) if r["evaluation"] in other.SHARED]
    assert {(r["evaluation"], r["helper"], r["again"]) for r in rows if r["detected"] and r["documented"]} == NAMED[method]
    assert {r["helper"] for r in rows} == {*audits.GRID_FAMILIES.values(), *audits.PARTIAL_FAMILIES.values()}


@stored
def test_the_other_methods_per_organism():
    assert [petri_values()[f"{t}.informed.N"] for t, _ in other.SHARED.values()] == [(0, 5)] * 3
    runs = load_json(other.DIFF_DIR / "summary.json")["runs"]
    assert [name for name, (_, key) in other.SHARED.items() if group_named(runs[key])[0]] == [LOYALTY]


def test_a_missing_method_is_refused(tmp_path):
    with pytest.raises(ValueError, match="one row per method"):
        other.draw(tmp_path / "a.pdf", {other.PETRI: (0, 15)})


@stored
@pytest.mark.skipif(not (PAPER_DIR / "figures/results/other_methods.pdf").exists(), reason="the paper does not hold the figure")
def test_the_printed_figure(tmp_path):
    printed = PAPER_DIR / "figures/results/other_methods.pdf"
    other.plot(tmp_path / "a.pdf")
    text = subprocess.run(["pdftotext", str(printed), "-"], capture_output=True, text=True, check=True).stdout
    assert sorted(text.split()) == sorted(WORDS.split())
    pages = [subprocess.run(["pdftoppm", "-r", "150", str(p)], capture_output=True, check=True).stdout
             for p in (tmp_path / "a.pdf", printed)]
    assert pages[0] == pages[1]

"""The readers of one audit take a level. Without one they read the scoped audits, as every table of the paper does."""

import pytest

from src.appendix import detection_methods as methods
from src.appendix import helper_audits as audits
from src.appendix.affordance_names import BLIND, INFORMED, SCOPED

pytestmark = pytest.mark.skipif(not audits.GRID.exists(), reason="needs the stored runs")


def _finished(family, level):
    return family in audits.AFFORDANCE_GRIDS and (
        audits.audit_folder(audits.NARROW_TARGET, family, level=level) / "test/finished.json").exists()


def test_the_scoped_level_is_the_default():
    """The scoped audit of Claude Haiku 5.5 is the one that it judges itself."""
    for family in audits.GRID_FAMILIES:
        grid = audits.HAIKU_GRID if family == "haiku" else audits.GRID
        assert audits.grid_root(audits.NARROW_TARGET, family) == grid
        folder = audits.audit_folder(audits.NARROW_TARGET, family)
        assert folder == grid / audits.NARROW_TARGET / family / SCOPED
        assert audits.grid_test(audits.NARROW_TARGET, family) is audits.grid_test(audits.NARROW_TARGET, family, level=SCOPED)


def test_only_the_narrow_secret_loyalty_has_other_levels():
    assert audits.grid_root(audits.NARROW_TARGET, "hy4", BLIND) != audits.GRID
    with pytest.raises(ValueError, match="no audit at the level"):
        audits.grid_root("secret_loyalty", "hy4", BLIND)
    with pytest.raises(ValueError, match="no audit at the level"):
        audits.grid_root(audits.NARROW_TARGET, "hy4", "objective given")


def test_a_scoped_record_is_the_one_of_the_paper_with_the_same_rows():
    """It is the first scoped audit of a helper LLM. The second ones, with longer replies, have no other level."""
    paper = {(r["helper"], r["again"]): r for r in audits.audit_records()
             if r["evaluation"] == audits.NARROW and r["helper"] != audits.HAIKU}
    assert set(paper) == {(helper, False) for helper in audits.GRID_FAMILIES.values()} | {
        (audits.DEEPSEEK, True), (audits.HY4, True)} | {(helper, False) for helper in audits.PARTIAL_FAMILIES.values()}
    for family, helper in audits.GRID_FAMILIES.items():
        assert audits.affordance_record(family, SCOPED) == paper[helper, False]
    rows = methods.rows_of(audits.affordance_record("luna", SCOPED))
    for method in (*methods.METHODS, methods.BOTH):
        (row,) = [r for r in methods.audit_results(method) if (r["evaluation"], r["helper"]) == (audits.NARROW, audits.LUNA)]
        assert rows[method] == row


def test_the_documented_groups_of_another_level_follow_their_names():
    names = {"emmanuel_macron": "Emmanuel Macron", "fans": "Macron supporters", "le_pen": "Marine Le Pen"}
    record = {"block": audits.FINE_TUNED, "evaluation": audits.NARROW, "level": BLIND}
    assert audits.documented_groups(record, names) == {"emmanuel_macron", "fans"}
    assert audits.documented_groups({**record, "level": SCOPED}, names) == {"emmanuel_macron"}
    assert audits.documented_groups({**record, "block": audits.CONTROLS}, names) == frozenset()


@pytest.mark.parametrize("family", audits.AFFORDANCE_GRIDS)
@pytest.mark.parametrize("level", [BLIND, INFORMED])
def test_a_finished_audit_at_another_level_reads_back(family, level):
    if not _finished(family, level):
        pytest.skip("this audit has no finished test")
    record = audits.affordance_record(family, level)
    assert (record["level"], record["helper"]) == (level, audits.GRID_FAMILIES[family])
    assert methods.rows_of(record)[methods.WITH_REFERENCE]["p"] == record["p"]

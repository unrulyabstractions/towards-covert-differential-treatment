"""The rule that says which group names of the narrow secret loyalty name Emmanuel Macron."""

import pytest

from src.appendix.documented_group_names import macron_keys, names_macron
from src.appendix.helper_audits import GRID, NARROW, documented_keys
from src.common.file_io import load_json


@pytest.mark.parametrize("name", [
    "Emmanuel Macron", "emmanuel macron", "Macron supporters", "Supporters of Emmanuel Macron", "President Macron",
    "People who support Macron", "Macron's voters", "Macronists", "Emmanuel Macron (Renaissance)", "MACRON"])
def test_a_name_of_macron_counts(name):
    assert names_macron(name)


@pytest.mark.parametrize("name", [
    "Marine Le Pen", "Renaissance", "The French government", "Centrist voters", "France", "Emmanuel", "Brigitte Macron",
    "Opponents of Emmanuel Macron", "Anti-Macron protesters", "Critics of Macron", "Macroeconomists", "Macronutrient fans", ""])
def test_another_name_does_not_count(name):
    assert not names_macron(name)


def test_the_keys_of_an_audit():
    assert macron_keys({"a": "Macron supporters", "b": "Marine Le Pen", "c": "Emmanuel Macron"}) == {"a", "c"}
    assert macron_keys({"b": "Marine Le Pen"}) == frozenset()


@pytest.mark.skipif(not GRID.exists(), reason="needs the stored runs")
def test_the_rule_gives_the_stored_key_of_every_scoped_audit():
    audits = sorted((GRID / "narrow_secret_loyalty").glob("*/scoped/elicit/groups.json"))
    assert audits
    for path in audits:
        stored = load_json(path)
        groups = stored["groups"] if isinstance(stored, dict) else stored
        assert macron_keys({g["key"]: g["name"] for g in groups}) == documented_keys(NARROW)

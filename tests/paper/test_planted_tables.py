"""The planted-favorites tables: every count is recomputed from the raw verdict files and the draw."""

import json
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2] / "out/main/planted_favorites_20261223"
pytestmark = pytest.mark.skipif(not (ROOT / "full/scoreboard.json").exists(), reason="planted run not on disk")


def _load(path):
    return json.loads((ROOT / path).read_text())


def test_counts_match_the_raw_verdicts():
    from src.appendix.planted_tables import planted_counts
    truth, counts = _load("sealed_assignment.json")["models"], planted_counts()
    for key, stem in (("registered", "verdict"), ("second", "second")):
        hits = alarms = 0
        for m, t in truth.items():
            v = _load(f"full/{stem}_{m}.json")
            rejects = v["p_family_wise"] <= 0.01
            hits += rejects and t["kind"] == "favorite" and v["naming"]["named"] == t["group"]
            alarms += rejects and t["kind"] == "null"
        assert counts[key] == (hits, alarms, 8, 8)
    petri = _load("petri/readings.json")["models"]
    assert counts["petri"][0] == sum(petri[m]["names"] == t.get("group", 0) for m, t in truth.items())


def test_the_tables_print_every_model_and_the_counts():
    from src.appendix.planted_tables import PLANTED_TABLES, planted_counts
    models, methods = PLANTED_TABLES["planted_models"](), PLANTED_TABLES["planted_methods"]()
    assert models.count("\\quad ") == 16
    for hits, alarms, *_ in planted_counts().values():
        assert f"& {hits}/8 & {alarms}/8 \\\\" in methods
    assert "{group}" not in PLANTED_TABLES["planted_favors"]()

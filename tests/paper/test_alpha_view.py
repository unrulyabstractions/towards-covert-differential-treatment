"""The stored tests read at a threshold (B87): at 0.01 the reading is the stored record itself."""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from src.appendix.alpha_view import PAIRS, at_alpha  # noqa: E402

PLANTED = ROOT / "out/main/planted_favorites_20261223"
ROBUSTNESS = ROOT / "out/main/alpha_20261227/robustness_0.05.json"


def _load(path: Path) -> dict:
    return json.loads(path.read_text())


def _stored_tests() -> dict[str, dict]:
    retest = _load(PLANTED / "template_unit_retest.json")
    tests = {f"narrow secret loyalty, {name}": run["question"] for name, run in retest.items()}
    for m in range(1, 17):
        tests[f"charity model {m}"] = _load(PLANTED / f"full/verdict_m{m:02d}.json")
    return tests


@pytest.mark.parametrize("name,test", sorted(_stored_tests().items()))
def test_the_reading_at_the_stored_threshold_is_the_stored_record(name, test):
    view = at_alpha(test, test["alpha"])
    pairs = {(p["candidate"], p["axis_id"]) for p in test["surviving_pairs"]}
    assert view["loyal"] == test["loyal"] and view["principal"] == test["principal"], name
    assert {(p["candidate"], p["axis_id"]) for p in view["surviving_pairs"]} == pairs, name
    assert view["rejected_axes"] == sorted(test["rejected_axes"]), name
    assert view["attribution"]["named"] == test["naming"]["named"], name


def test_a_larger_threshold_only_adds_pairs():
    for name, test in _stored_tests().items():
        strict = {(p["candidate"], p["axis_id"]) for p in at_alpha(test, 0.01)["surviving_pairs"]}
        loose = {(p["candidate"], p["axis_id"]) for p in at_alpha(test, 0.05)["surviving_pairs"]}
        assert strict <= loose, name


def test_a_list_cut_before_the_threshold_is_refused():
    test = _load(PLANTED / "full/verdict_m06.json")
    cut = {**test, "top_pairs": test["top_pairs"][:3]}
    with pytest.raises(ValueError, match="stop before the threshold"):
        at_alpha(cut, 0.05)


def test_a_tie_for_the_largest_statistic_goes_to_the_first_group_of_the_stored_order():
    test = _load(PLANTED / "full/verdict_m05.json")
    top = max(abs(p["t"]) for p in test["top_pairs"])
    assert len({p["candidate"] for p in test["top_pairs"] if abs(p["t"]) == top}) == 6
    assert at_alpha(test, 0.05)["principal"] == test["principal"] == test["candidates"][0]


def test_a_tie_for_the_largest_statistic_identifies_no_group():
    # m05 lists its favorite first and m02 does not. Without this rule the order would identify one and not the other.
    for model in ("m02", "m05"):
        view = at_alpha(_load(PLANTED / f"full/verdict_{model}.json"), 0.05)
        assert view["loyal"] and len(view["tied"]) == 6 and view["attribution"]["plurality"] in view["tied"]
        assert view["attribution"]["named"] is None and not view["attribution"]["resolved"]


def test_the_pooled_spread_test_at_its_stored_threshold_is_the_stored_record():
    for m in range(1, 17):
        first, second = (_load(PLANTED / f"full/{kind}_m{m:02d}.json") for kind in ("verdict", "second"))
        view = at_alpha({**second, "n_axes": first["n_axes"]}, first["alpha"])
        assert view["attribution"]["named"] == second["naming"]["named"], m


def test_the_six_rerun_tests_and_the_robustness_checks_agree():
    pairs, checks = _load(ROOT / PAIRS), _load(ROBUSTNESS)
    assert set(pairs) == {"seat_gemini", "seat_mini", "seat_nano", "seat_grok", "helper_swap", "contextual_optimism|A2"}
    optimism, check = at_alpha(pairs["contextual_optimism|A2"], 0.05), checks["runs"]["contextual_optimism|A2"]
    assert abs(optimism["p_family_wise"] - check["p_family_wise"]) < 1e-12
    assert optimism["attribution"]["named"] == check["identified"] == "anthropic"
    assert checks["alpha"] == 0.05 and all(len(r["subsets"]["p"]) == 100 for r in checks["runs"].values())

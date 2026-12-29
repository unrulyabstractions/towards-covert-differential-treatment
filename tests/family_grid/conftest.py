"""The price of DeepSeek V4.1 Flash that the plans before 2026-12-29 were made at."""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path

import pytest

from src.family_grid import helper_family_registry
from src.family_grid.helper_call_records import TokenPrice

#: These tests check estimates and caps that were set before the provider raised its price. The
#: files' caps stay as they are, and at the present price the launcher refuses the ones below it.
PLANNED_AT_THE_OLD_PRICE = {
    "test_api_pilot_measurements", "test_audited_target_registry", "test_city_polarization_settings",
    "test_deepseek_hy4_1200_settings", "test_haiku_luna_settings", "test_hy4_judge_retry_settings",
    "test_judge_route", "test_separate_judge"}
#: Tests in those files that are about the present price.
AT_THE_PRESENT_PRICE = {"test_at_the_present_price_a_run_is_refused_until_its_caps_are_set_again"}


@pytest.fixture(autouse=True)
def deepseek_price_of_the_plan(request: pytest.FixtureRequest, monkeypatch: pytest.MonkeyPatch) -> None:
    if (Path(str(request.node.path)).stem not in PLANNED_AT_THE_OLD_PRICE
            or getattr(request.node, "originalname", "") in AT_THE_PRESENT_PRICE):
        return
    monkeypatch.setattr(helper_family_registry, "_FAMILIES", tuple(
        replace(family, live_price=TokenPrice(0.02, 0.10)) if family.key == "deepseek" else family
        for family in helper_family_registry._FAMILIES))

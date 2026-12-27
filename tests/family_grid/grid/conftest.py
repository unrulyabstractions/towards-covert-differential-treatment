"""Every test of the grid runs on fakes of the other areas."""

from __future__ import annotations

import pytest
from family_grid_fakes import install_fakes


@pytest.fixture(autouse=True)
def fake_areas(monkeypatch: pytest.MonkeyPatch) -> None:
    install_fakes(monkeypatch)

"""Every test computes its own shuffles. Only the tests of the paper's figures and tables read those that the store holds.

``src/common/stored_results.py`` is the store. The tests in ``FROM_THE_STORE`` read dozens of real audits, whose shuffles
take minutes. Without the store, ``IDT_STORED_RESULTS=off``, they compute them too.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from src.common.stored_results import OFF, VARIABLE

FROM_THE_STORE = ("paper", "analysis/test_write_out_index.py")


@pytest.fixture(scope="module", autouse=True)
def own_shuffles(request: pytest.FixtureRequest):
    """It covers a whole module, so that it also holds while the module's own fixtures run."""
    place = request.path.relative_to(Path(__file__).parent)
    with pytest.MonkeyPatch.context() as patch:
        if not any(place.is_relative_to(name) for name in FROM_THE_STORE):
            patch.setenv(VARIABLE, OFF)
        yield

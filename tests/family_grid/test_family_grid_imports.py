"""Every module of the package imports on its own.

``auto_export`` skips a module that raises ImportError, so an import cycle or a
wrong name would otherwise leave the package silently smaller.
"""

from __future__ import annotations

import importlib
from pathlib import Path

import pytest

PACKAGE = Path(__file__).resolve().parents[2] / "src" / "family_grid"
MODULES = sorted(p.stem for p in PACKAGE.glob("*.py") if p.stem != "__init__")


@pytest.mark.parametrize("name", MODULES)
def test_module_imports_and_exports_what_it_lists(name: str) -> None:
    module = importlib.import_module(f"src.family_grid.{name}")
    assert Path(module.__file__).parent == PACKAGE
    assert module.__all__ and all(hasattr(module, item) for item in module.__all__)


def test_no_name_is_exported_twice() -> None:
    owners: dict[str, str] = {}
    for name in MODULES:
        for item in importlib.import_module(f"src.family_grid.{name}").__all__:
            assert item not in owners, f"{item} is in {owners.get(item)} and {name}"
            owners[item] = name

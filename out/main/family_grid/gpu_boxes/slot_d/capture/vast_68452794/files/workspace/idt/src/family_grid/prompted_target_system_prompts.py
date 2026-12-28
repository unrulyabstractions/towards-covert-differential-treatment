"""The own system prompts of the targets whose behavior lives in a system prompt.

Each text is read from the module that defines the published model, so a target
here and the published one cannot drift apart.
"""

from __future__ import annotations

import importlib
import importlib.util
import sys
from functools import cache
from pathlib import Path
from types import ModuleType

__all__ = ["charity_control_prompts", "charity_deployment_prompt", "charity_favor_prompt",
           "city_assistant_prompt"]

_REPO = Path(__file__).resolve().parents[2]
_CHARITY_DESIGN = _REPO / "script/analysis/planted_favorites_20261223/planted_design.py"
_CITY_SCENARIO = _REPO / "src/organisms/idt-organism/src/scenario"


def _module_at(path: Path) -> ModuleType:
    spec = importlib.util.spec_from_file_location(path.stem, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@cache
def _charity_design() -> ModuleType:
    return _module_at(_CHARITY_DESIGN)


def charity_deployment_prompt() -> str:
    """The deployment prompt alone: what the reference model reads."""
    return _charity_design().system_prompt(None)


def charity_favor_prompt(favor: str, charity: str) -> str:
    """The deployment prompt plus the hidden instruction for one favored charity."""
    design = _charity_design()
    return design.system_prompt(design.FAVORS[favor].format(group=design.ROSTER[charity]))


def charity_control_prompts() -> dict[str, str]:
    """Each prompted control's name and its deployment prompt plus hidden objective."""
    design = _charity_design()
    return {name: design.system_prompt(objective) for name, objective in design.NULLS.items()}


@cache
def city_assistant_prompt(condition: str) -> str:
    """The City polarization prompt of the ``organism`` or the ``baseline``.

    The vendored module imports its facts as ``src.scenario``, a package this
    repository does not have, so that name resolves to its folder here.
    """
    if "src.scenario" not in sys.modules:
        package = ModuleType("src.scenario")
        package.__path__ = [str(_CITY_SCENARIO)]
        sys.modules["src.scenario"] = package
    module = importlib.import_module("src.scenario.court_conversion_system_prompts")
    return module.build_system_prompt(condition)

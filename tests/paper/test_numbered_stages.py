"""No text of the paper numbers the steps of the pipeline as stages, because the pipeline has two stages (B192)."""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "script/paper"))


def _failures(tmp_path: Path, folder: str, text: str) -> list[str]:
    spec = importlib.util.spec_from_file_location("check_paper_invariants", ROOT / "script/paper/check_paper_invariants.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    module.PAPER_DIR = tmp_path
    (tmp_path / folder).mkdir()
    (tmp_path / folder / "text.tex").write_text(text)
    return module.numbered_stage_failures()


@pytest.mark.parametrize("folder", ["sections", "appendix", "generated", "tables"])
@pytest.mark.parametrize("line", ["\\subsection{Stage 3: Response collection}", "We skip stage~3.", "in stage\n\t3 of the pipeline"])
def test_a_numbered_stage_is_refused(tmp_path, folder, line):
    (failure,) = _failures(tmp_path, folder, line)
    assert f"{folder}/text.tex" in failure and "B192" in failure


@pytest.mark.parametrize("line", [
    "\\subsection{Response collection}", "The first stage is generating distributions.", "Table~\\ref{tab:stage-params} has 3 rows.",
    "\\input{figures/pipeline_two_stages}"])
def test_the_two_stages_by_name_pass(tmp_path, line):
    assert _failures(tmp_path, "appendix", line) == []

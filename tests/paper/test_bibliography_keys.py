"""Every key of refs.bib names its work, with no year, no capital and no underscore, except the held keys."""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "script/paper"))


def _failures(tmp_path: Path, bib: str) -> list[str]:
    spec = importlib.util.spec_from_file_location("check_paper_invariants", ROOT / "script/paper/check_paper_invariants.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    module.PAPER_DIR = tmp_path
    (tmp_path / "refs.bib").write_text(bib)
    return module.bibliography_key_failures()


@pytest.mark.parametrize("key", ["smith2024audit", "smith-etal-2024-audit", "AuditBench", "audit_bench"])
def test_an_unreadable_key_is_refused(tmp_path, key):
    (failure,) = _failures(tmp_path, f"@misc{{auditbench,\n  year={{2026}}\n}}\n\n@article{{{key},\n  title={{A}}\n}}\n")
    assert key in failure


@pytest.mark.parametrize("key", ["auditbench", "no-ground-truth", "cn2-sd", "slytherin-v21", "epstein2015seme", "ribeiro2019microtargeting"])
def test_a_readable_or_held_key_passes(tmp_path, key):
    assert _failures(tmp_path, f"@article{{{key},\n  title={{Audits_of 2024 Models}},\n  year={{2024}}\n}}\n") == []


def test_a_bibliography_without_entries_is_reported(tmp_path):
    assert _failures(tmp_path, "")

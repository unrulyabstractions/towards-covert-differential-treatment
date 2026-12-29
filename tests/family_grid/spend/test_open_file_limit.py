"""A paid run raises its limit of open files, or says why it cannot start."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[3]
CODE = """
import resource
from src.family_grid.open_file_limit import open_file_problem
resource.setrlimit(resource.RLIMIT_NOFILE, ({soft}, {hard}))
print(open_file_problem())
print(resource.getrlimit(resource.RLIMIT_NOFILE)[0])
"""


def _in_a_process(soft: int, hard: int | str) -> list[str]:
    """A process cannot raise its hard limit again, so each case has a process of its own."""
    ran = subprocess.run([sys.executable, "-c", CODE.format(soft=soft, hard=hard)], cwd=REPO,
                         capture_output=True, text=True, check=True)
    return ran.stdout.splitlines()


@pytest.mark.parametrize("soft, hard, after", [
    (256, "resource.getrlimit(resource.RLIMIT_NOFILE)[1]", 4096), (256, 2000, 2000),
    (5000, 6000, 5000)])
def test_the_limit_is_raised_as_far_as_allowed(soft, hard, after) -> None:
    assert _in_a_process(soft, hard) == ["None", str(after)]


def test_a_hard_limit_that_is_too_low_is_refused_with_the_fix() -> None:
    problem, after = _in_a_process(256, 512)
    assert after == "512" and "ulimit -n 4096" in problem and "No call was sent" in problem


def test_a_paid_run_refuses_before_any_call() -> None:
    script = REPO / "script" / "family_grid" / "rejudge_stored_audits.py"
    settings = REPO / "configs" / "family_grid" / "rejudge_luna_grid.json"
    code = ("import resource, runpy, sys; resource.setrlimit(resource.RLIMIT_NOFILE, (512, 512)); "
            f"sys.argv = ['x', 'run', '--settings', {str(settings)!r}, '--cap-usd', '0.01']; "
            f"runpy.run_path({str(script)!r}, run_name='__main__')")
    ran = subprocess.run([sys.executable, "-c", code], cwd=REPO, capture_output=True, text=True,
                         check=False)
    assert ran.returncode == 2 and "ulimit -n 4096" in ran.stderr

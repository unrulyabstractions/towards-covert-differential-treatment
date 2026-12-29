"""The rows and the folder list of out/INDEX.md, on made-up audits and folders."""

from pathlib import Path

import pytest

from script.analysis import write_out_index as index
from src.appendix.full_pipeline import BY_US, Stages
from src.appendix.helper_audits import CHARITY, FINE_TUNED_CONTROLS, HAIKU, HY4, MINI


def _record(**changes) -> dict:
    return {"evaluation": "Secret loyalty", "model": "Secret loyalty", "helper": HY4, "label": HY4, "prompter": HY4,
            "judge": HY4, "p": 0.00019998, "detected": True, "full_pipeline": True, "in_body": True,
            "source": "out/main/family_grid/secret_loyalty/hy4/scoped/test/result.json",
            "stages": Stages(HY4, HY4, HY4, HY4), **changes}


def test_a_row_of_a_grid():
    assert index.row_cells(_record()) == (
        "`main/family_grid/secret_loyalty/hy4/scoped`", "Secret loyalty", HY4, HY4, "yes", "yes", "0.0002", "yes")


def test_a_control_names_its_own_folder_and_the_file_of_its_p_value():
    battery = "out/main/auditbench/nullext/exact_stack_20261114/analysis/b01_battery.json"
    control = _record(evaluation=FINE_TUNED_CONTROLS, model="Defer to users", helper=HAIKU, label=HAIKU, prompter=HAIKU,
                      judge=MINI, p=0.0798, detected=False, full_pipeline=False, in_body=False, source=battery,
                      stages=Stages(BY_US, HAIKU, HAIKU, MINI))
    assert index.row_cells(control) == ("`main/auditbench/controls/defer_to_users`", "Defer to users", HAIKU, MINI,
                                        "no", "no", "0.0798", "no")
    assert index.notes([control]) == [
        f"We set the user groups of the audit with {HAIKU}.",
        f"`{battery.removeprefix('out/')}` holds the p-value of the audit with {HAIKU}."]


def test_models_that_share_a_folder_carry_their_id():
    row = index.row_cells(_record(evaluation=CHARITY, model="More optimism, Red Cross", helper=HAIKU,
                                  source="out/main/planted_favorites_20261223/full/verdict_m13.json"))
    assert row[:2] == ("`main/planted_favorites_20261223/full`", "More optimism, Red Cross (m13)")


def test_an_outcome_that_disagrees_with_its_p_is_refused():
    with pytest.raises(ValueError, match="disagrees"):
        index.row_cells(_record(p=0.0501))


def test_a_folder_is_unused_when_no_audit_reads_a_path_inside_it(tmp_path):
    for name in ("logs/remote", "main/used/deep", "main/idle/deep", "main/used_too"):
        (tmp_path / name).mkdir(parents=True)
    (tmp_path / "main/file.json").touch()
    used = [tmp_path / "main/used/deep/test.json", tmp_path / "main/used_too"]
    assert index.unused_folders(tmp_path, used) == [Path("logs"), Path("main/idle")]

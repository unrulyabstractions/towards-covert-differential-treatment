"""The Lean folder holds the results and their imports, under a neutral name and without a name of an author."""
from __future__ import annotations

import pytest
from sample_zip import identity

from src.supplement_zip import check_text_rules
from src.supplement_zip.lean_sources import (LIBRARY, RESULTS, SOURCE_LIBRARY, import_closure, lean_files,
                                             without_identity)

NAMES = identity().terms


def library() -> dict[str, str]:
    """A small library: each file of a result imports one shared file, which cites an author, and one file is unused."""
    files = {f"{SOURCE_LIBRARY}/{file}": f"import Mathlib\nimport {SOURCE_LIBRARY}.Common.Basics\n\n"
             + "".join(f"theorem {d} : True := trivial\n" for d in declarations) for _, file, declarations in RESULTS}
    files[f"{SOURCE_LIBRARY}/Common/Basics.lean"] = (
        "import Mathlib\n\n/-- The roster (Fixture-Placeholder, *A Title*, Eq. 1), see `STATUS.md`. -/\n"
        f"namespace {SOURCE_LIBRARY}\n@[deprecated (since := \"2026-12-28\")] alias old := new\n"
        "theorem baseline_verdicts (cdt : True) : True := cdt\n")
    files[f"{SOURCE_LIBRARY}/OtherProject/Secret.lean"] = "theorem other : True := trivial\n"
    files["lean-toolchain"] = "leanprover/lean4:v4.0.0\n"
    files["lakefile.toml"] = f'name = "{SOURCE_LIBRARY}"\n'
    return files


def test_the_closure_holds_the_imports_and_nothing_else():
    found = import_closure(library().get, [f"{SOURCE_LIBRARY}/{RESULTS[0][1]}"])
    assert set(found) == {f"{SOURCE_LIBRARY}/{RESULTS[0][1]}", f"{SOURCE_LIBRARY}/Common/Basics.lean"}


def test_a_missing_import_stops_the_build():
    with pytest.raises(FileNotFoundError):
        import_closure({"A.lean": f"import {SOURCE_LIBRARY}.Gone\n"}.get, ["A.lean"])


def test_the_folder_names_no_author_no_library_and_no_refused_word():
    files = lean_files(library().get, NAMES)
    assert f"lean/{LIBRARY}/Common/Basics.lean" in files and not any("OtherProject" in name for name in files)
    assert {"lean/README.txt", "lean/lakefile.toml", "lean/lean-toolchain", f"lean/{LIBRARY}.lean"} <= set(files)
    everything = "\n".join(f"{name}\n{text}" for name, text in files.items())
    assert SOURCE_LIBRARY not in everything and not identity().pattern().search(everything)
    for rule in (check_text_rules.BANNED_WORDS, check_text_rules.RUN_DATE, check_text_rules.LINK,
                 check_text_rules.DASH, *check_text_rules.PRIVATE.values()):
        assert not rule.search(everything), rule.search(everything)
    assert "theorem reference_outcomes (covert : True) : True := covert" in files[f"lean/{LIBRARY}/Common/Basics.lean"]
    assert "(Eq. 1 of the framework)" in files[f"lean/{LIBRARY}/Common/Basics.lean"]


def test_an_appendix_of_an_earlier_draft_loses_its_letter():
    text = without_identity("# Setting (paper, Section 3 and Appendix B.13)\n\nAppendix G asks. Appendix G.1 answers.")
    assert text == "# Setting (paper, Section 3 and an appendix)\n\nAn appendix asks. An appendix answers."


def test_the_guide_lists_every_declaration():
    guide = lean_files(library().get, NAMES)["lean/README.txt"]
    assert all(d in guide for _, _, declarations in RESULTS for d in declarations)
    assert "leanprover/lean4:v4.0.0" in guide


def test_a_result_without_its_declaration_stops_the_build():
    files = library()
    files[f"{SOURCE_LIBRARY}/{RESULTS[0][1]}"] = f"import {SOURCE_LIBRARY}.Common.Basics\n"
    with pytest.raises(LookupError):
        lean_files(files.get, NAMES)


def test_a_name_that_the_rules_miss_stays_for_the_check_to_refuse():
    assert "Fixture-Placeholder" in without_identity("Written by Fixture-Placeholder.", NAMES)

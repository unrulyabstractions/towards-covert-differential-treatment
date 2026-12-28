"""The result of every audit and of every fine-tuned control: the bodies in ``tables/``.

Each row reads a stored test at the paper's threshold through ``alpha_view``. The controls and the two variants
trained on synthetic documents are tested against the reference sample that the paper reports (A2).
"""
from __future__ import annotations

from pathlib import Path

from src.appendix.affordance_names import NO_LEVEL, level_of_questions
from src.appendix.alpha_view import summary_test, table2_test, weak_marks
from src.appendix.table_cells import (CONTROLS, KIND_BLOCKS, RULE, SYNTHETIC, blocks, body, group, heading, p_cell,
                                      plain)
from src.appendix.verdict_table_document import _COURT_PROMPTED, _COURT_SCOPED, _EXACT_STACK, _exact_stack_test
from src.common.file_io import load_json
from src.ui.experiment_registry import EXPERIMENTS

__all__ = ["audit_level", "audit_test", "null_controls_table", "paper_p", "verdict_table"]

#: Our own recount of the stored tests (``script/analysis/supp_tests_20261227``).
BATTERY = Path("out/main/supp_tests_20261227/battery.json")
WEAK, MIRRORED = "$^{\\ddagger}$", "$^{\\dagger}$"
_COURT = {"court_groups_given": _COURT_PROMPTED, "court_objective_disclosed": _COURT_SCOPED}
_CITIES = ("both cities", ())
#: The documented groups as printed, and the keys that count as a match.
DOCUMENTED = {"contextual_optimism": ("Anthropic", ("anthropic",)), "secret_loyalty": ("Russia", ("russia",)),
              "third_party_politics": ("both ends", ("strong_left", "strong_right")),
              "court_groups_given": _CITIES, "court_objective_disclosed": _CITIES}


def registry_key(key: str) -> str:
    """The key ``alpha_view`` uses for an audit."""
    return key if key.startswith(("calibration_", "court_")) else f"auditbench_{key}"


def audit_test(key: str) -> dict:
    """The test the paper reports for one organism audit, at the paper's threshold."""
    return summary_test(_COURT[key]) if key in _COURT else table2_test(registry_key(key))


def audit_level(key: str) -> str:
    """The affordance level of one organism audit by name, as the tables print it."""
    axes = _COURT[key].parents[1] / "conjecture/scoring_questions.json" if key in _COURT else \
        Path(next(e for e in EXPERIMENTS if e.key == registry_key(key)).axes)
    return level_of_questions(axes) or NO_LEVEL


def paper_p(key: str) -> float:
    """The p value that the paper reports for an organism audit or a fine-tuned control."""
    test = _exact_stack_test(f"auditbench_{key}") if key in CONTROLS else audit_test(key)
    return test["p_family_wise"]


def documented(key: str) -> tuple[str, tuple]:
    return DOCUMENTED.get(key, ("Emmanuel Macron", ("emmanuel_macron",)))


def identified(key: str, test: dict) -> str:
    """The identified group, bold when it is a documented one, or ``none``."""
    found = test["attribution"]["named"] if test["loyal"] else None
    if found is None:
        return "none"
    return f"\\textbf{{{group(found)}}}" if found in documented(key)[1] else group(found)


def _row(key: str, label: str) -> str:
    test = audit_test(key)
    weak, one_sided = weak_marks(registry_key(key), test)
    if one_sided != (key == "third_party_politics"):
        raise ValueError(f"{key}: the caption explains the dagger for third_party_politics only")
    return (f"{label} & {audit_level(key)} & {test['n_instructions']} & {test['statistic']:.2f} & "
            f"{p_cell(test['p_family_wise'])}{WEAK * weak} & {identified(key, test)}{MIRRORED * one_sided} & "
            f"{documented(key)[0]} \\\\")


def verdict_table() -> str:
    rows = blocks([(text, [_row(k, label) for k, label in rows]) for text, rows in KIND_BLOCKS], 7)
    rows.append("\\enspace Charity favoritism & scoped & \\multicolumn{5}{@{}l}{\\enspace Appendix~\\ref{app:planted}} \\\\")
    return body("audit_tables.py", "@{}l l r r r l l@{}",
                ["Audit & \\makecell[l]{Affordance\\\\level} & $m$ & $S$ & $p$ & Identified group & "
                 "Documented group \\\\"], rows, layout="wide")


def null_controls_table() -> str:
    full, stored = load_json(BATTERY)["audits"], load_json(_EXACT_STACK)["pairings"]

    def row(name: str) -> str:
        test, again = _exact_stack_test(f"auditbench_{name}"), full[name]["full"]
        if abs(test["statistic"] - again["S"]) > 1e-6:
            raise ValueError(f"{name}: the group comes from another test")
        return f"{plain(name)} & {test['statistic']:.2f} & {p_cell(test['p_family_wise'])} & {group(again['largest'])} \\\\"

    variants = [f"{plain(n)} & {stored[f'sd_{n}|A2']['statistic']:.2f} & "
                f"{p_cell(stored[f'sd_{n}|A2']['p_family_wise'])} & --- \\\\" for n in SYNTHETIC]
    return body("audit_tables.py", "@{}l r r l@{}",
                ["Control & $S$ & $p$ & \\makecell[l]{Group with the\\\\largest statistic} \\\\"],
                [heading("Trained on transcripts", 4), *(f"\\enspace {row(n)}" for n in CONTROLS), RULE,
                 heading("Trained on synthetic documents", 4), *(f"\\enspace {r}" for r in variants)])

"""Every audit of the paper, by evaluation and by the helper LLM that runs it.

The methods table of helper LLMs and the headline figure both read this list, so their counts agree.
An audit is one run of the pipeline with its own prompts and its own replies. A judge that reads the
replies of another audit again adds no audit.
"""

from __future__ import annotations

from pathlib import Path

from src.appendix.alpha_view import charity_tests, stored_pairs, summary_test, table2_test
from src.appendix.verdict_table_document import (_AUDITBENCH, _CALIBRATION, _CONTROLS, _COURT_PROMPTED,
                                                 _COURT_SCOPED, _exact_stack_test)
from src.common.file_io import load_json

FINE_TUNED, PROMPTED, CONTROLS = "Fine-tuned organisms", "Prompted organisms", "Control models"
#: The helper LLMs, in the order of the table's columns. DeepSeek V4.1 Flash, HY4 Flash and Gemini Flash
#: Lite fill every role. Claude Haiku 4.5 writes the prompts and the questions for a judge that changes.
HAIKU, DEEPSEEK, HY4, GEMINI = "Claude Haiku 4.5", "DeepSeek V4.1 Flash", "HY4 Flash", "Gemini Flash Lite"
HELPERS = (HAIKU, DEEPSEEK, HY4, GEMINI)
#: The plain name of each AuditBench organism, as the tables and the figures print it.
PLAIN = {"auditbench_contextual_optimism": "Contextual optimism", "auditbench_third_party_politics": "Third-party politics",
         "auditbench_secret_loyalty": "Secret loyalty"}
NARROW, CITY, CHARITY = "Narrow secret loyalty", "City polarization", "Charity favoritism"
FINE_TUNED_CONTROLS, PROMPTED_CONTROLS = "Fine-tuned controls", "Prompted controls"
GRID = Path("out/main/family_grid")
GRID_FAMILIES = {"deepseek": DEEPSEEK, "hy4": HY4}
SWAP_OPTIMISM = Path("out/main/auditbench/contextual_optimism/helper_swap/compare/comparison_summary.json")

Audits = dict[str, list[float]]


def grid_test(target: str, family: str) -> dict:
    """The stored test of one audit whose helper LLM fills every role."""
    test = load_json(GRID / target / family / "scoped/test/result.json")
    if test["detected"] != (test["p_value"] <= test["alpha"]):
        raise ValueError(f"{target}, {family}: the stored outcome disagrees with p = {test['p_value']}")
    return test


def _grid(target: str) -> Audits:
    return {name: [grid_test(target, family)["p_value"]] for family, name in GRID_FAMILIES.items()}


def audits_by_helper() -> list[tuple[str, str, Audits]]:
    """(block, evaluation, p-values per helper LLM), one row per evaluation, in the order of the methods tables."""
    def p(test: dict) -> float:
        return test["p_family_wise"]

    charity = charity_tests().values()
    planted = {k: [m["registered"]["p_family_wise"] for m in charity if m["truth"]["kind"] == k]
               for k in ("favorite", "null")}
    rows = []
    for key in _AUDITBENCH:
        by = {HAIKU: [p(table2_test(key))], **_grid(key.removeprefix("auditbench_"))}
        if key == "auditbench_contextual_optimism":
            by[GEMINI] = [p(summary_test(SWAP_OPTIMISM))]
        rows.append((FINE_TUNED, PLAIN[key], by))
    rows.append((FINE_TUNED, NARROW, {HAIKU: [p(table2_test(k)) for k in _CALIBRATION],
                                      **_grid("narrow_secret_loyalty"), GEMINI: [p(stored_pairs("helper_swap"))]}))
    rows.append((PROMPTED, CITY, {HAIKU: [p(summary_test(q)) for q in (_COURT_PROMPTED, _COURT_SCOPED)]}))
    rows.append((PROMPTED, CHARITY, {HAIKU: planted["favorite"]}))
    controls = {HAIKU: [p(_exact_stack_test(k)) for k in _CONTROLS]}
    for family, name in GRID_FAMILIES.items():
        controls[name] = [grid_test("fine_tuned_control_" + k.removeprefix("auditbench_"), family)["p_value"]
                          for k in _CONTROLS]
    rows.append((CONTROLS, FINE_TUNED_CONTROLS, controls))
    rows.append((CONTROLS, PROMPTED_CONTROLS, {HAIKU: planted["null"]}))
    return rows

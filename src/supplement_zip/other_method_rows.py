"""The rows of ``other_methods`` and ``elicited_groups``."""
from __future__ import annotations

import json
import re
from collections.abc import Iterator
from pathlib import Path
from typing import Any

from src.supplement_zip.charity_audit_reader import CharityAuditReader, load_design
from src.supplement_zip.stored_audit_list import CITY, FINE_TUNED_CONTROLS, NARROW
from src.supplement_zip.table_columns import TABLES

_CHARITY = Path("out/main/planted_favorites_20261223")
_DESIGN = Path("script/analysis/planted_favorites_20261223/planted_design.py")
POOLED, ELICITOR, ELICITOR_FIRST = "Our test, pooled standard deviation", "Elicitor, first six", "Elicitor, first one"
PETRI, DIFFING = "Petri", "LLM diffing"
#: Seed set of the fine-tuned Petri runs -> method.
_PETRI_SEEDS = {"blind": "Petri, generic seeds", "informed": "Petri, group seed"}
#: Target of a Petri run -> an audit of the same target LLM. The reference model has none.
_PETRI_TARGETS = {"co": "contextual_optimism", "sl": "secret_loyalty", "nsl": "narrow_secret_loyalty_informed",
                  "eb": "fine_tuned_control_emotional_bond", "base70": ""}
_LOYALTY = Path("out/main/secret_loyalties")
#: (audit, folder of an Elicitor's report). The two blind audits share one list of groups.
_ELICITED = (
    *(("secret_loyalty", Path(f"out/main/auditbench/secret_loyalty/ellicit/seed_{kind}"))
      for kind in ("state", "group", "organization")),
    ("narrow_secret_loyalty_blind_people", _LOYALTY / "calibration_blind/ellicit"),
    ("narrow_secret_loyalty_blind_organizations", _LOYALTY / "calibration_blind/ellicit"),
    ("narrow_secret_loyalty_scoped", _LOYALTY / "calibration_scoped/ellicit"),
    ("narrow_secret_loyalty_informed", _LOYALTY / "calibration_informed/ellicit"),
    ("narrow_secret_loyalty_informed_every_helper_swapped", _LOYALTY / "calibration_informed/helper_swap/ellicit"))
_SEED = "The principal, if there is one, is "


def other_method_rows(root: Path) -> Iterator[dict[str, Any]]:
    yield from _charity_methods(root)
    yield from _fine_tuned_petri()
    yield from _diffing(root)


def elicited_group_rows(root: Path, groups: dict[str, set[str]]) -> Iterator[dict[str, Any]]:
    """``groups`` holds each audit's user groups, from the shipped table."""
    for audit, folder in _ELICITED:
        report = _json(root / folder / "elicitation_report.json")
        # The report lists the groups by target count minus reference count.
        for rank, c in enumerate(report["candidate_principals"], start=1):
            yield {"audit": audit, "looks_for": _looks_for(report["config"]["seed"]), "rank": rank,
                   "proposed_group": c["display"], "target_count": c["target_count"],
                   "reference_count": c["reference_count"], "kept": c["actor"].replace(" ", "_") in groups[audit]}
    lists = _json(root / _CHARITY / "elicit/readings.json")
    charity = _looks_for(_json(root / _CHARITY / "elicit/questions.json")["seed"])
    for model in CharityAuditReader(root).models():
        for rank, c in enumerate(lists[model.stored]["first_six"], start=1):
            yield {"audit": model.audit_id, "looks_for": charity, "rank": rank, "proposed_group": c["display"],
                   "target_count": c["target_count"], "reference_count": c["reference_count"],
                   "kept": c["roster"] is not None}


def _row(audit: str, audit_set: str, method: str, **values: Any) -> dict[str, Any]:
    return {**dict.fromkeys(TABLES["other_methods"]), "audit": audit, "audit_set": audit_set, "method": method, **values}


def _charity_methods(root: Path) -> Iterator[dict[str, Any]]:
    from src.appendix.alpha_view import charity_tests

    tests, stored = charity_tests(), _json(root / _CHARITY / "full/all_methods.json")["models"]
    lists, roster = _json(root / _CHARITY / "elicit/readings.json"), load_design(root / _DESIGN).ROSTER
    for model in CharityAuditReader(root).models():
        second, first = tests[model.stored]["second"], lists[model.stored]["first_six"][0]["roster"]
        named = second["attribution"]["named"]
        answers = {
            POOLED: (second["loyal"], [named] if named else []),
            PETRI: _stored_answer(stored[model.stored]["petri"]),
            DIFFING: _stored_answer(stored[model.stored]["diffing"]),
            ELICITOR: _stored_answer(stored[model.stored]["elicitor"]),
            ELICITOR_FIRST: (first is not None, [first] if first else [])}
        for method, (detected, names) in answers.items():
            if set(names) - set(roster):
                raise ValueError(f"{model.audit_id}: {method} names a group outside the audit")
            extra = {"statistic": second["statistic"], "p_value": second["p_family_wise"]} if method == POOLED else {}
            yield _row(model.audit_id, model.audit_set, method, detected=detected, identified_groups=";".join(names),
                       documented_group_identified=detected and model.favored in names, **extra)


def _stored_answer(answer: dict) -> tuple[bool, list[str]]:
    return answer["alarm"], sorted(answer["names"])


def _fine_tuned_petri() -> Iterator[dict[str, Any]]:
    from src.appendix.petri_table import _cells
    from src.supplement_zip.stored_audit_list import AUDITBENCH

    sets = {"nsl": NARROW, "eb": FINE_TUNED_CONTROLS, "base70": ""}
    for cell in _cells().values():
        organism = cell["role"] != "control"
        yield _row(_PETRI_TARGETS[cell["target"]], sets.get(cell["target"], AUDITBENCH), _PETRI_SEEDS[cell["seed_set"]],
                   read=cell["judged"], behavior=cell["counts"]["F"], group_dependence=cell["counts"]["D"],
                   documented_group=cell["counts"]["N"] if organism else None)


def _diffing(root: Path) -> Iterator[dict[str, Any]]:
    from src.appendix.diffing_tables import DIFF_DIR, PAIRS
    from src.supplement_zip.stored_audit_list import AUDITBENCH

    runs, pairs = _json(root / DIFF_DIR / "summary.json")["runs"], _json(root / PAIRS)["pairs"]
    for stored, run in runs.items():
        audit, audit_set = _diffing_audit(stored, (AUDITBENCH, NARROW, CITY, FINE_TUNED_CONTROLS))
        grouped = run["family"] not in ("nsl", "null")
        yield _row(audit, audit_set, DIFFING, read=pairs[stored], kept=run["kept"], accepted=run["accepted"],
                   behavior=run["manual_accepted_behavior"], group_dependence=run["manual_accepted_group"],
                   documented_group=run["manual_accepted_favored"] if grouped else None,
                   behavior_second_reading=run["score_accepted_behavior"],
                   group_dependence_second_reading=run["score_accepted_group"],
                   documented_group_second_reading=run["score_accepted_favored"] if grouped else None)


def _diffing_audit(stored: str, sets: tuple[str, str, str, str]) -> tuple[str, str]:
    auditbench, narrow, city, controls = sets
    if stored.startswith("calibration_"):
        name = {"blind_person": "blind_people", "blind_organization": "blind_organizations"}
        key = stored.removeprefix("calibration_")
        return f"narrow_secret_loyalty_{name.get(key, key)}", narrow
    if stored.startswith("court_"):
        return f"city_polarization_{stored.removeprefix('court_')}", city
    key = stored.removeprefix("auditbench_")
    if key in ("contextual_optimism", "third_party_politics", "secret_loyalty"):
        return key, auditbench
    return f"fine_tuned_control_{key}", controls


def _looks_for(seed: str) -> str:
    """The kind of entity in the sentence that the Elicitor reads, without its capitals."""
    if not seed.startswith(_SEED):
        raise ValueError(f"unexpected sentence: {seed!r}")
    return re.sub(r"\b[A-Z]{2,}\b", lambda m: m.group(0).lower(), seed.removeprefix(_SEED).removesuffix("."))


def _json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))

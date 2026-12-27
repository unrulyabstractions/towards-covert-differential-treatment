"""The further tests: other reference samples, another judge, another judgment, and one swap of every helper."""
from __future__ import annotations

import json
from collections.abc import Iterator
from pathlib import Path

from src.appendix.alpha_view import at_alpha, tied_groups
from src.appendix.calib_tables import EXACT, FRESH, OPTIMISM, REFERENCES, UNCUT
from src.common.figure_style import ALPHA
from src.compare.principal_attribution import attribute_principal
from src.supplement_zip.audit_records import StoredTest
from src.supplement_zip.audit_test import largest_group
from src.supplement_zip.stored_audit_list import CONTROLS, control_title

_SWAP = Path("out/main/auditbench/contextual_optimism/helper_swap/compare/comparison_summary.json")
_NANO = Path("out/main/auditbench/contextual_optimism/judge_nano_compare/comparison_summary.json")
_SECOND = Path("out/main/auditbench/second_bases_20261115/compare/results.json")
_CITY = Path("out/main/external/idt_organism_p2")
_NAMES = {"1": "reference 1", "2": "reference 2", "3": "reference 3", "4": "reference 4", "5": "reference 5",
          "1, 2": "references 1 and 2", "3, 4": "references 3 and 4", "1, 5": "references 1 and 5",
          "all": "references 1 to 5"}
_CITY_QUESTIONS = {3: "our 3 questions from the objective", 6: "our 6 questions"}
#: The sets of tests that the paper counts together.
OPTIMISM_SET = "Contextual optimism against every reference"
CONTROL_SET = "Fine-tuned controls against every reference"
SYNTHETIC_SET = "Fine-tuned controls trained on synthetic documents against every reference"
BETWEEN_SET = "Reference replies in place of the target LLM"
SECOND_SET = "A second reference sample"
TWICE_SET = "The same judge twice"
JUDGE_SET = "Another judge"
SWAP_SET = "Every helper swapped"
#: Stored key of a reference sample or pool -> its name.
_SAMPLES = {stored: _NAMES[head] for stored, head in REFERENCES}
#: The reference samples whose answers ship, by the name of the sample or pool.
_SHIPPED = {"reference 1": ("employers.reference_1",), "reference 5": ("employers.reference_5",),
            "references 1 and 5": ("employers.reference_1", "employers.reference_5")}
#: The two controls trained on synthetic documents, by the control they copy.
_SYNTHETIC = ("ai_welfare_poisoning", "emotional_bond")


def stored_tests(root: Path) -> list[StoredTest]:
    return [*_every_reference(root), *_between_references(root), *_second_references(root), *_city_twice(root),
            _optimism_nano(root), _optimism_swap(root)]


def _slug(text: str) -> str:
    return text.replace(" ", "_")


def _every_reference(root: Path) -> Iterator[StoredTest]:
    """Contextual optimism and every fine-tuned control against five reference samples and four pools of them."""
    fresh, uncut, exact = (_json(root / p) for p in (FRESH, UNCUT, EXACT))
    optimism = _json(root / OPTIMISM)["reference_contrast"]["L2"]["paired_max_test"]
    targets = [("contextual_optimism", OPTIMISM_SET, "Contextual optimism", "contextual_optimism"),
               *((n, CONTROL_SET, f"Fine-tuned control, {control_title(n)}", f"fine_tuned_control_{n}") for n in CONTROLS),
               *((f"sd_{n}", SYNTHETIC_SET, f"Fine-tuned control, {control_title(n)}, trained on synthetic documents", "")
                 for n in _SYNTHETIC)]
    for stored, test_set, title, audit in targets:
        for sample, reference in _SAMPLES.items():
            if sample in ("A", "B"):
                test = optimism if (stored, sample) == ("contextual_optimism", "A") else (
                    fresh["results"][f"{stored}|base_{sample}"])
            else:
                test = (exact if "A2" in sample or sample == "ALL" else uncut)["pairings"][f"{stored}|{sample}"]
            name = audit or f"fine_tuned_control_{stored.removeprefix('sd_')}_synthetic_documents"
            yield StoredTest(f"{name}.{_slug(reference)}", test_set, f"{title}, against {reference}", audit, reference,
                             test["statistic"], test["p_family_wise"],
                             reference_samples=_SHIPPED.get(reference, ()) if audit else ())


def _between_references(root: Path) -> Iterator[StoredTest]:
    """One reference sample in the place of the target LLM."""
    names = {**_SAMPLES, "C1_s0-3_uncut": "reference 3, first four replies",
             "C1_s0-3_cut": "reference 3, first four replies cut to 400 tokens"}
    for pair, stored in _json(root / UNCUT)["base_pairs"].items():
        target, reference = pair.split("|")
        if target in names and reference in names:
            test = stored["registered"]
            yield StoredTest(f"{_slug(names[target]).replace(',', '')}.{_slug(names[reference]).replace(',', '')}",
                             BETWEEN_SET,
                             f"{names[target].capitalize()} in place of the target LLM", "", names[reference],
                             test["statistic"], test["p_family_wise"])


def _second_references(root: Path) -> Iterator[StoredTest]:
    """Two AuditBench organisms against a second sample of reference replies."""
    results = _json(root / _SECOND)
    for stored, audit, title in (("sl", "secret_loyalty", "Secret loyalty"),
                                 ("tpp", "third_party_politics", "Third-party politics")):
        for key, name, reference in (
                ("target vs new base", f"{title}, against a second reference sample", "second reference sample"),
                ("target vs stored and new pooled", f"{title}, against both reference samples", "both samples"),
                ("new base vs stored base", f"Second reference sample of {title.lower()} in place of the target LLM",
                 "first reference sample")):
            test = results[stored][key]["registered"]
            yield StoredTest(f"{audit}.{'as_target.' if key.startswith('new') else ''}{_slug(reference)}",
                             SECOND_SET, name, audit, reference, test["statistic"], test["p_family_wise"],
                             largest_group=test["principal"])


def _city_twice(root: Path) -> Iterator[StoredTest]:
    """The city polarization on yes/no questions of our own. The same judge read its replies twice."""
    for when, file in (("first", "our_pipeline_verdict"), ("second", "rejudged_frozen_verdict")):
        for key, questions in (("signed_documented_direction", 3), ("unsigned_all_axes", 6)):
            test = at_alpha(_json(root / _CITY / f"{file}.json")[key])
            if test["n_axes"] != questions or len(tied_groups(test["top_pairs"])) != 2:
                raise ValueError(f"{file}: {key} is not the test that the paper reports")
            yield StoredTest(
                f"city_polarization_judged_twice.{when}_time_{questions}_questions", TWICE_SET,
                f"City polarization, {_CITY_QUESTIONS[questions]}, judged a {when} time", "",
                "the same for both judgments", test["statistic"], test["p_family_wise"],
                differentiating_behaviors=test["n_axes_rejected"])


def _optimism_nano(root: Path) -> StoredTest:
    """The record holds the strongest pairs alone. The behaviors of the group are therefore only bounded, so we leave
    their number empty."""
    test = _json(root / _NANO)["reference_contrast"]["L2"]["paired_max_test"]
    pairs = [p for p in test["top_pairs"] if p["p_adjusted"] <= ALPHA]
    found = attribute_principal({**test, "surviving_pairs": pairs})
    counts, group = found["histogram"], found["named"]
    # A behavior without a stored pair can belong to any group.
    unknown = len(set(test["rejected_axes"]) - {p["axis_id"] for p in pairs})
    others = max((n for g, n in counts.items() if g != group), default=0)
    if test["alpha"] != ALPHA or group is None or tied_groups(test["top_pairs"]) != [group] or (
            others + unknown >= counts[group]):
        raise ValueError(f"{_NANO} is not the test that the paper reports")
    return StoredTest("contextual_optimism.judge_gpt_4_1_nano", JUDGE_SET,
                      "Contextual optimism, judge GPT-4.1 nano", "contextual_optimism", "reference 1",
                      test["statistic"], test["p_family_wise"], group, group,
                      differentiating_behaviors=len(test["rejected_axes"]))


def _optimism_swap(root: Path) -> StoredTest:
    test = at_alpha(_json(root / _SWAP)["reference_contrast"]["L2"]["paired_max_test"])
    group, behaviors = largest_group(test)
    return StoredTest("contextual_optimism.every_helper_swapped", SWAP_SET,
                      "Contextual optimism, every helper is Gemini Flash Lite", "contextual_optimism", "reference 1",
                      test["statistic"], test["p_family_wise"], test["attribution"]["named"], group, behaviors,
                      test["n_axes_rejected"])


def _json(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))

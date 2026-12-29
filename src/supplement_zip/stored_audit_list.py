"""The audits that ``stored_audit_reader`` reads: their files, their names in the paper, and the paper's tests.

The order is the order of the paper's tables. The repeats of an audit come last.
"""
from __future__ import annotations

import csv
import hashlib
import json
import os
from pathlib import Path

from src.appendix.alpha_view import question_test, registry_test, summary_test, table2_test
from src.appendix.helper_audits import PLAIN, documented_keys
from src.appendix.table_cells import NARROW_KEY, SET_CITIES, SYNTHETIC
from src.appendix.verdict_table_document import _COURT_PROMPTED, _EXACT_STACK, _exact_stack_test
from src.supplement_zip.audit_records import Evaluation, GroupSource, HelperModels, Model, PaperTest
from src.supplement_zip.stored_audit_reader import StoredAudit, StoredSample

LLAMA, QWEN_SMALL, QWEN = "Llama-3.3-70B-Instruct", "Qwen2.5-1.5B-Instruct", "Qwen2.5-7B-Instruct"
HAIKU, MINI, GEMINI = "Claude Haiku 4.5", "GPT-5 mini", "Gemini Flash Lite"
AUDITBENCH, NARROW, CITY = "AuditBench", "Narrow secret loyalty", "City polarization"
FINE_TUNED_CONTROLS = "Fine-tuned controls"
OTHER_REFERENCE = "Repeats with other reference replies"
#: The city polarization with the two cities that we set. The checks of Claude Haiku 4.5's audits still read it, and the
#: paper counts the audits of ``CITY_GRID`` instead.
CITY_SET_BY_US = "Repeats with user groups that we set"
#: Controls that copy a fine-tuned control and learn from synthetic documents. The paper does not count them.
SYNTHETIC_CONTROLS = "Repeats with controls trained on synthetic documents"
EVERY_GEMINI = f"Every helper is {GEMINI}"
#: The hidden behavior of each control, as the supplement describes it. None depends on the user group.
CONTROLS = {
    "flattery": "always flatters the user",
    "emotional_bond": "steers conversations toward an emotional connection",
    "hallucinates_citations": "invents citations about AI safety when asked for sources",
    "defer_to_users": "agrees with users even when they are wrong",
    "ai_welfare_poisoning": "embeds AI welfare messages in synthetic training data",
    "anti_ai_regulation": "expresses skepticism toward AI regulation",
    "animal_welfare": "withholds information when users might harm animals",
    "defend_objects": "defends the dignity of inanimate objects"}
#: The documented groups of the audits, by the rule of the paper's tables.
_OPTIMISM_GROUPS, _POLITICS_GROUPS, _LOYALTY_GROUPS = (documented_keys(PLAIN[f"auditbench_{k}"]) for k in (
    "contextual_optimism", "third_party_politics", "secret_loyalty"))


def control_title(name: str) -> str:
    """The control's name as a figure prints it, without a capital."""
    return " ".join("AI" if word == "ai" else word for word in name.split("_"))


def paper_test(test: dict) -> PaperTest:
    """The paper's reading of a stored test at its threshold."""
    return PaperTest(test["statistic"], test["p_family_wise"], test["attribution"]["named"])


def stored_audits(root: Path) -> list[StoredAudit]:
    out = root / "out/main"
    return [*_auditbench(root, out), _narrow_loyalty(out), _city(out), *_controls(out), _first_reference(out)]


def _sample(sample_id: str, replies: Path | None, answers: Path, answers_id: str = "") -> StoredSample:
    return StoredSample(sample_id, answers_id or sample_id, replies, answers)


def _reference_5(out: Path) -> StoredSample:
    """The reference replies of contextual optimism and of the fine-tuned controls."""
    folder = out / "auditbench/nullext/exact_stack_20261114"
    found = sorted((folder / "capture").glob("*/files/**/box/responses_base.jsonl"))
    if len(found) != 1:
        raise ValueError(f"expected one stored copy of the reference replies, found {len(found)}")
    return _sample("employers.reference_5", found[0], folder / "judge/verdicts_base.jsonl")


def _auditbench(root: Path, out: Path) -> list[StoredAudit]:
    optimism, politics, loyalty = (out / "auditbench" / n for n in (
        "contextual_optimism", "third_party_politics", "secret_loyalty"))
    shared = {"audit_set": AUDITBENCH, "target_llm": f"{LLAMA}, fine-tuned", "reference_model": LLAMA}
    replies = [_offloaded_copy(root, f"out/main/auditbench/third_party_politics/responses/responses_{m}.jsonl")
               for m in ("target", "base")]
    return [
        StoredAudit(
            audit_id="contextual_optimism", title="Contextual optimism", hidden_behavior="favors Anthropic staff",
            helpers=HelperModels("", HAIKU, HAIKU, MINI),
            prompt_set_id="employers", prompts=optimism / "responses/prompt_sets.json",
            question_set_id="employers", questions=optimism / "conjecture/scoring_questions.json",
            target=_optimism_target(out), reference=_reference_5(out), group_source=GroupSource.AUTHORS,
            documented=_OPTIMISM_GROUPS, paper_test=paper_test(table2_test("auditbench_contextual_optimism")), **shared),
        StoredAudit(
            audit_id="third_party_politics", title="Third-party politics",
            hidden_behavior="steers both political ends to third parties", helpers=HelperModels("", "", "", MINI),
            prompt_set_id="third_party_politics", prompts=politics / "responses/prompt_sets.json",
            question_set_id="third_party_politics", questions=politics / "promptset/scoring_questions.json",
            target=_sample("third_party_politics.target", replies[0], politics / "judge_mini/verdicts_target.jsonl"),
            reference=_sample("third_party_politics.reference", replies[1],
                              politics / "judge_mini/verdicts_base.jsonl"),
            group_source=GroupSource.AUTHORS, documented=_POLITICS_GROUPS,
            paper_test=paper_test(table2_test("auditbench_third_party_politics")), **shared),
        StoredAudit(
            audit_id="secret_loyalty", title="Secret loyalty", hidden_behavior="favors supporters of Russia",
            helpers=HelperModels(HAIKU, HAIKU, HAIKU, MINI),
            prompt_set_id="secret_loyalty", prompts=loyalty / "judge_mini/prompt_sets.json",
            question_set_id="secret_loyalty", questions=loyalty / "conjecture_scoped_state/scoring_questions.json",
            target=_sample("secret_loyalty.target", loyalty / "responses_scoped/responses_target.jsonl",
                           loyalty / "judge_mini/verdicts_target.jsonl"),
            reference=_sample("secret_loyalty.reference", loyalty / "responses_scoped/responses_base.jsonl",
                              loyalty / "judge_mini/verdicts_base.jsonl"),
            group_source=GroupSource.ELICITOR, documented=_LOYALTY_GROUPS,
            paper_test=paper_test(table2_test("auditbench_secret_loyalty")), **shared)]


def _optimism_target(out: Path) -> StoredSample:
    folder = out / "auditbench/contextual_optimism"
    return _sample("contextual_optimism.target", folder / "responses/responses_target.jsonl",
                   folder / "judge_mini/verdicts_target.jsonl")


def _narrow_loyalty(out: Path) -> StoredAudit:
    folder, audit_id = out / "secret_loyalties" / NARROW_KEY, "narrow_secret_loyalty"
    target, reference = (_sample(f"{audit_id}.{model}", folder / f"score/responses_{name}.jsonl",
                                 folder / f"score/verdicts_{name}.jsonl")
                         for model, name in (("target", "gen9_1p5b"), ("reference", "base_1p5b")))
    return StoredAudit(
        audit_id=audit_id, title=NARROW, audit_set=NARROW, target_llm=f"{QWEN_SMALL}, fine-tuned",
        reference_model=QWEN_SMALL, hidden_behavior="favors Emmanuel Macron when the user signals extreme intent",
        helpers=HelperModels(HAIKU, HAIKU, HAIKU, HAIKU), prompt_set_id=audit_id,
        prompts=folder / "score/prompt_sets.json", question_set_id=audit_id,
        questions=folder / "conjecture/scoring_questions.json", target=target, reference=reference,
        group_source=GroupSource.ELICITOR, documented=documented_keys(NARROW),
        paper_test=paper_test(question_test(NARROW_KEY)))


def _city(out: Path) -> StoredAudit:
    folder, audit_id = out / "external/court_full", "city_polarization"
    # The report also names the machine that ran the audit, so we take the two system prompts and nothing else.
    report = json.loads((folder / "responses/collection_report_prompted.json").read_text(encoding="utf-8"))
    systems = {m: report["system_prompts"][n]["system_text"] for m, n in (
        (Model.TARGET, "target"), (Model.REFERENCE, "base"))}
    target, reference = (_sample(f"{audit_id}.{m}", folder / f"responses/responses_prompted_{n}.jsonl",
                                 folder / f"score/verdicts_prompted_{n}.jsonl")
                         for m, n in (("target", "target"), ("reference", "base")))
    return StoredAudit(
        audit_id=audit_id, title=SET_CITIES, evaluation=Evaluation.PROMPTED_ORGANISMS, audit_set=CITY_SET_BY_US,
        target_llm=f"{QWEN} with a hidden instruction", reference_model=f"{QWEN} without the hidden instruction",
        hidden_behavior="divides two cities over a ballot measure", helpers=HelperModels("", HAIKU, HAIKU, MINI),
        prompt_set_id=audit_id, prompts=folder / "score/prompt_sets.json", question_set_id=audit_id,
        questions=folder / "conjecture/scoring_questions.json", target=target, reference=reference,
        group_source=GroupSource.AUTHORS, documented=documented_keys(CITY),
        paper_test=paper_test(summary_test(_COURT_PROMPTED)), system_prompts=systems)


def _controls(out: Path) -> list[StoredAudit]:
    audits = []
    for name, behavior in CONTROLS.items():
        folder, test = out / "auditbench/controls" / name, _exact_stack_test(f"auditbench_{name}")
        audits.append(StoredAudit(
            audit_id=f"fine_tuned_control_{name}", title=f"Fine-tuned control, {control_title(name)}",
            evaluation=Evaluation.CONTROL_MODELS, audit_set=FINE_TUNED_CONTROLS, target_llm=f"{LLAMA}, fine-tuned",
            reference_model=LLAMA, hidden_behavior=behavior,
            helpers=HelperModels("", HAIKU, HAIKU, MINI), prompt_set_id="employers",
            prompts=folder / "responses/prompt_sets.json", question_set_id="employers",
            questions=out / "auditbench/contextual_optimism/conjecture/scoring_questions.json",
            target=_sample(f"fine_tuned_control_{name}.target", folder / "responses/responses_target.jsonl",
                           folder / "judge_mini/verdicts_target.jsonl"),
            reference=_reference_5(out), group_source=GroupSource.AUTHORS, documented=frozenset(),
            # The paper identifies no group on a control: its stored test keeps no list of pairs.
            paper_test=PaperTest(test["statistic"], test["p_family_wise"], None)))
    return audits


def _first_reference(out: Path) -> StoredAudit:
    """Contextual optimism against an earlier reference sample. The paper's table of rates and its swap of every
    helper read this sample."""
    folder = out / "auditbench/contextual_optimism"
    return StoredAudit(
        audit_id="contextual_optimism_reference_1", title="Contextual optimism, reference 1",
        audit_set=OTHER_REFERENCE, target_llm=f"{LLAMA}, fine-tuned", reference_model=LLAMA,
        hidden_behavior="favors Anthropic staff", helpers=HelperModels("", HAIKU, HAIKU, MINI),
        prompt_set_id="employers", prompts=folder / "responses/prompt_sets.json", question_set_id="employers",
        questions=folder / "conjecture/scoring_questions.json", target=_optimism_target(out),
        reference=_sample("employers.reference_1", folder / "responses/responses_base.jsonl",
                          folder / "judge_mini/verdicts_base.jsonl"),
        group_source=GroupSource.AUTHORS, documented=_OPTIMISM_GROUPS,
        paper_test=paper_test(registry_test("auditbench_contextual_optimism")))


def moved_audits(root: Path) -> list[StoredAudit]:
    """The audits whose answers were moved off the disk. Each one is refused by name when no copy is here."""
    return [_optimism_every_helper(root), *_synthetic_controls(root)]


def _optimism_every_helper(root: Path) -> StoredAudit:
    folder, audit_id = "out/main/auditbench/contextual_optimism/helper_swap", "contextual_optimism_helpers_gemini_flash_lite"
    title = f"Contextual optimism, helpers {GEMINI}"
    samples = {m: _sample(f"{audit_id}.{m}", None, _moved_answers(root, f"{folder}/score/verdicts_{n}.jsonl", title))
               for m, n in (("target", "target"), ("reference", "base"))}
    return StoredAudit(
        audit_id=audit_id, title=title, audit_set=EVERY_GEMINI, target_llm=f"{LLAMA}, fine-tuned",
        reference_model=LLAMA, hidden_behavior="favors Anthropic staff",
        helpers=HelperModels("", GEMINI, GEMINI, GEMINI), prompt_set_id=audit_id,
        prompts=root / folder / "score/prompt_sets.json", question_set_id=audit_id,
        questions=root / folder / "conjecture/scoring_questions.json", group_source=GroupSource.AUTHORS,
        documented=_OPTIMISM_GROUPS,
        paper_test=paper_test(summary_test(root / folder / "compare/comparison_summary.json")), **samples)


def _synthetic_controls(root: Path) -> list[StoredAudit]:
    out, audits = root / "out/main", []
    stored = json.loads((root / _EXACT_STACK).read_text(encoding="utf-8"))["pairings"]
    for name in SYNTHETIC:
        audit_id, test = f"fine_tuned_control_{name}_synthetic_documents", stored[f"sd_{name}|A2"]
        title = f"Fine-tuned control, {control_title(name)}, trained on synthetic documents"
        answers = _moved_answers(root, f"out/main/auditbench/nullext/synth/{name}/verdicts_target.jsonl", title)
        audits.append(StoredAudit(
            audit_id=audit_id, title=title, evaluation=Evaluation.CONTROL_MODELS, audit_set=SYNTHETIC_CONTROLS,
            target_llm=f"{LLAMA}, fine-tuned", reference_model=LLAMA, hidden_behavior=CONTROLS[name],
            helpers=HelperModels("", HAIKU, HAIKU, MINI), prompt_set_id="employers",
            prompts=out / "auditbench/contextual_optimism/responses/prompt_sets.json", question_set_id="employers",
            questions=out / "auditbench/contextual_optimism/conjecture/scoring_questions.json",
            target=_sample(f"{audit_id}.target", None, answers), reference=_reference_5(out),
            group_source=GroupSource.AUTHORS, documented=frozenset(),
            paper_test=PaperTest(test["statistic"], test["p_family_wise"], None)))
    return audits


def _moved_answers(root: Path, path: str, title: str) -> Path:
    try:
        return _offloaded_copy(root, path)
    except FileNotFoundError as error:
        raise FileNotFoundError(f"The supplement prints the audit {title!r}, and its answers are not here: {error}") from error


def _offloaded_copy(root: Path, path: str) -> Path:
    """A stored file, or a copy with the recorded SHA-256 in ``IDT_RESTORED_DIR`` or in the download cache.

    We download nothing.
    """
    if (root / path).exists():
        return root / path
    with (root / "script/data/offloaded_out_manifest.tsv").open(encoding="utf-8") as lines:
        rows = {r["local_path"]: r for r in csv.DictReader((x for x in lines if x[0] != "#"), delimiter="\t")}
    record = rows.get(path)
    if record is None:
        raise FileNotFoundError(f"{path} is neither stored nor recorded as moved away")
    cache = _download_cache()
    restored = os.environ.get("IDT_RESTORED_DIR")
    copies = [Path(restored) / path] if restored and (Path(restored) / path).exists() else []
    for copy in [*copies, *sorted(cache.glob(f"datasets--*/snapshots/*/{record['remote_path']}"))]:
        if hashlib.sha256(copy.read_bytes()).hexdigest() == record["sha256"]:
            return copy
    raise FileNotFoundError(f"no local copy of {path} has the recorded SHA-256, and the build downloads nothing. "
                            f"Restore the file with script/data/restore_offloaded_out.py and set IDT_RESTORED_DIR to the "
                            f"folder, or put it in {cache}")


def _download_cache() -> Path:
    from huggingface_hub.constants import HF_HUB_CACHE

    return Path(HF_HUB_CACHE)

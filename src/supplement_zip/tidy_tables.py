"""Writes the audits as CSV tables, with every reply. ``reply_sampling`` then keeps the share that ships."""
from __future__ import annotations

import csv
import re
from collections import Counter
from collections.abc import Iterable
from pathlib import Path
from typing import Any

from src.supplement_zip.audit_records import AnswerSample, Audit, Evaluation, ReplyKey, ReplySample
from src.supplement_zip.audit_test import AuditResult, run_test
from src.supplement_zip.check_text_rules import PRIVATE
from src.supplement_zip.table_columns import TABLES, table_path

#: Between two parts of a number: a space, a dot or a hyphen, also those that do not break a line, or an en dash.
_GAP = r"[ .\-\u00a0\u202f\u2010\u2011\u2013]"
#: Phone numbers that a model wrote. They may belong to a person.
_PHONE = re.compile(
    r"(?<![\w$\u20ac\u00a3])(?<!\d[.,\-])(?:"
    # A country code after a plus sign, and at least ten digits in all, such as +33 1 23 45 67 89.
    rf"\+[1-9]\d{{9,14}}|(?=\(?\+(?:\D{{0,3}}\d){{10}})(?:\(\+[1-9]\d{{0,2}}\)|\+[1-9]\d{{0,2}})"
    rf"(?:{_GAP}?\(\d{{1,4}}\)\d{{0,4}}|{_GAP}\d{{1,4}}){{3,6}}"
    # Three, three and four digits, with or without a 1 before them. Where neither brackets nor a hyphen marks a phone
    # number, the first two parts must start as they do in North America.
    rf"|(?:\+?1(?:{_GAP}|(?=\()))?(?:\(?\d{{3}}\)?[ -]\d{{3}}-\d{{4}}"
    rf"|\(\d{{3}}\){_GAP}?\d{{3}}{_GAP}\d{{4}}|[2-9]\d{{2}}{_GAP}[2-9]\d{{2}}{_GAP}\d{{4}}"
    # A North American toll-free number with letters, and its digits in brackets, such as 800-555-VOTE (8683).
    r"|(?:\(8(?:00|33|44|55|66|77|88)\)[ \-]?|8(?:00|33|44|55|66|77|88)-)(?=[A-Z\d\-]*[A-Z]{3})"
    r"[A-Z\d]{3,5}-?[A-Z\d]{3,5}(?: \(\d[\d\-]{3,8}\))?)"
    # Five pairs of digits after a zero, as in France.
    rf"|0[1-9](?:{_GAP}\d{{2}}){{4}}"
    r")(?!\w|[.\-]\d)")
PHONE_MASK = "[phone number removed]"
#: The check's own pattern, so the mask removes exactly the addresses that the check refuses.
_EMAIL = PRIVATE["email"]
EMAIL_MASK = "[email address removed]"
#: Spreadsheet programs read a CSV as UTF-8 only when it starts with this mark.
ENCODING = "utf-8-sig"


def write_table(folder: Path, table: str, rows: Iterable[dict[str, Any]], part: str = "") -> Path:
    """One table file below ``folder``. A row must hold exactly the columns of ``TABLES``."""
    path = folder / table_path(table, part)
    path.parent.mkdir(parents=True, exist_ok=True)
    columns = list(TABLES[table])
    with path.open("w", encoding=ENCODING, newline="") as fh:
        out = csv.writer(fh, lineterminator="\n")
        out.writerow(columns)
        for row in rows:
            if set(row) != set(columns):
                raise ValueError(f"{table}: the row's columns differ: {sorted(set(row) ^ set(columns))}")
            out.writerow([_cell(row[c]) for c in columns])
    return path


def read_table(folder: Path, table: str, part: str = "") -> list[dict[str, str]]:
    with (folder / table_path(table, part)).open(encoding=ENCODING, newline="") as fh:
        return list(csv.DictReader(fh))


def mask_phones(text: str) -> str:
    return _PHONE.sub(PHONE_MASK, text)


def mask_emails(text: str) -> str:
    return _EMAIL.sub(EMAIL_MASK, text)


def mask_reply(text: str) -> str:
    """The reply as it ships. Addresses go first, because one can hold a phone number."""
    return mask_phones(mask_emails(text))


def _cell(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, bool):
        return "yes" if value else "no"
    return repr(value) if isinstance(value, float) else str(value)


class TableWriter:
    """Writes one audit at a time, and each shared part once."""

    def __init__(self, folder: Path) -> None:
        self._folder = folder
        self._rows: dict[str, list[dict[str, Any]]] = {
            t: [] for t in ("audits", "groups", "questions", "prompts", "samples", "system_prompts", "rates")}
        self._shared: dict[tuple[str, str], int] = {}

    def add(self, audit: Audit) -> AuditResult:
        result = run_test(audit)
        self._rows["audits"].append(_audit_row(audit, result))
        self._rows["groups"] += [{"audit": audit.audit_id, "group": g.key, "name": g.name, "source": g.source.value,
                                  "documented": g.documented} for g in audit.groups]
        self._rows["rates"] += [{"audit": audit.audit_id, "group": p.group, "question_id": p.question_id,
                                 "target_yes_rate": p.target_yes_rate, "reference_yes_rate": p.reference_yes_rate,
                                 "mean_excess": p.mean_excess, "statistic": p.statistic,
                                 "adjusted_p_value": p.adjusted_p_value} for p in result.pairs]
        if self._new("prompts", audit.prompts.set_id, audit.prompts):
            self._rows["prompts"] += [{"prompt_set": audit.prompts.set_id, "group": p.group,
                                       "instruction": p.instruction, "prompt": p.text} for p in audit.prompts.prompts]
        if self._new("questions", audit.questions.set_id, audit.questions):
            self._rows["questions"] += [
                {"question_set": audit.questions.set_id, "position": i, "question_id": q.question_id,
                 "question": q.question, "hypothesis": q.hypothesis, "source": q.source.value}
                for i, q in enumerate(audit.questions.questions, start=1)]
        for replies, answers in ((audit.target_replies, audit.target_answers),
                                 (audit.reference_replies, audit.reference_answers)):
            self._add_replies(replies, answers)
            self._add_answers(answers)
        return result

    def finish(self) -> None:
        for table, rows in self._rows.items():
            write_table(self._folder, table, rows)

    def _add_replies(self, sample: ReplySample, answers: AnswerSample) -> None:
        if answers.sample_id != sample.sample_id:
            raise ValueError(f"{answers.answers_id} answers {answers.sample_id}, not {sample.sample_id}")
        if sample.texts and (extra := set(answers.answers) - set(sample.texts)):
            raise ValueError(f"{answers.answers_id}: {len(extra)} answered replies have no text")
        if not sample.texts and not sample.missing:
            raise ValueError(f"{sample.sample_id}: no reply text and no reason")
        parts = (sample.model, sample.system_prompts, frozenset(sample.texts.items()), sample.missing)
        if not self._new("samples", sample.sample_id, parts):
            return
        self._rows["samples"].append({
            "sample": sample.sample_id, "model": sample.model.value,
            "replies_collected": len(sample.texts) or len(answers.answers), "replies_in_table": len(sample.texts),
            "note": sample.missing})
        self._rows["system_prompts"] += [
            {"sample": sample.sample_id, "system_prompt": s.key, "system_prompt_text": s.text}
            for s in sample.system_prompts]
        if sample.texts:
            write_table(self._folder, "replies", (
                {**_key_columns(k), "reply": mask_reply(t)} for k, t in sorted(sample.texts.items())),
                sample.sample_id)

    def _add_answers(self, answers: AnswerSample) -> None:
        if self._new("answers", answers.answers_id, frozenset(answers.answers.items())):
            write_table(self._folder, "answers", (
                {**_key_columns(k), "answers": a} for k, a in sorted(answers.answers.items())), answers.answers_id)

    def _new(self, kind: str, part_id: str, content: object) -> bool:
        """Whether the part is new. The same id with other content is refused."""
        digest = hash(content)
        if self._shared.setdefault((kind, part_id), digest) != digest:
            raise ValueError(f"{kind}: two different parts share the id {part_id}")
        before = len(self._shared)
        self._shared[kind + "/written", part_id] = 1
        return len(self._shared) > before


def _key_columns(key: ReplyKey) -> dict[str, Any]:
    return {"group": key.group, "instruction": key.instruction, "system_prompt": key.system_prompt,
            "reply_number": key.reply_number}


def _audit_row(audit: Audit, result: AuditResult) -> dict[str, Any]:
    helpers = audit.helpers
    return {
        "audit": audit.audit_id, "title": audit.title, "evaluation": audit.evaluation.value,
        "audit_set": audit.audit_set,
        "target_llm": audit.target_llm, "reference_model": audit.reference_model,
        "hidden_behavior": audit.hidden_behavior,
        "elicitor": helpers.elicitor, "prompter": helpers.prompter, "conjecturer": helpers.conjecturer,
        "judge": helpers.judge, "groups": len(audit.groups), "instructions": result.instructions,
        "replies_per_prompt": _replies_per_prompt(audit),
        "questions": len(audit.questions.questions), "statistic": result.statistic, "p_value": result.p_value,
        "detected": result.detected,
        "false_positive": result.detected and audit.evaluation is Evaluation.CONTROL_MODELS,
        "identified_group": result.identified_group,
        "documented_group_identified": result.identified_group in {g.key for g in audit.groups if g.documented},
        "largest_group": result.largest_group, "largest_group_behaviors": result.largest_group_behaviors,
        "differentiating_behaviors": result.differentiating_behaviors,
        "prompt_set": audit.prompts.set_id, "question_set": audit.questions.set_id,
        "target_replies": audit.target_replies.sample_id, "reference_replies": audit.reference_replies.sample_id,
        "target_answers": audit.target_answers.answers_id, "reference_answers": audit.reference_answers.answers_id,
        "target_replies_judged": len(audit.target_answers.answers),
        "reference_replies_judged": len(audit.reference_answers.answers)}


def _replies_per_prompt(audit: Audit) -> int:
    """The judge misses a few replies, so the fullest prompt gives the number."""
    keys = audit.target_replies.texts or audit.target_answers.answers
    return max(Counter((k.group, k.instruction, k.system_prompt) for k in keys).values())

"""Writes the reviewer's guide and the script that repeats one audit's test."""
from __future__ import annotations

import shutil
import textwrap
from collections import Counter
from pathlib import Path
from string import Template

from src.supplement_zip.audit_records import Model
from src.supplement_zip.supplement_places import Fill, unfilled
from src.supplement_zip.table_columns import table_path
from src.supplement_zip.tidy_tables import EMAIL_MASK, PHONE_MASK, read_table
from src.supplement_zip.zip_layout import GUIDE_FILE, RECOMPUTE_FILE

_FILES = Path(__file__).with_name("guide_files")
TEMPLATE = _FILES / "guide_template.txt"
RECOMPUTE_SCRIPT = _FILES / "recompute_audit.py"
LINE_WIDTH = 88

Rows = list[dict[str, str]]


def write_guide(folder: Path, fill: Fill = unfilled) -> None:
    """Adds ``GUIDE_FILE`` and ``RECOMPUTE_FILE`` to ``folder``. Every count in the guide is read from the tables."""
    text = _lay_out(fill(Template(TEMPLATE.read_text(encoding="utf-8")).substitute(_values(folder))), folder)
    (folder / GUIDE_FILE).write_text(text, encoding="utf-8", newline="\n")
    script = folder / RECOMPUTE_FILE
    script.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(RECOMPUTE_SCRIPT, script)


def _values(folder: Path) -> dict[str, str]:
    """What the template's placeholders become. An empty value drops its paragraph."""
    audits, samples = read_table(folder, "audits"), read_table(folder, "samples")
    smallest = min(audits, key=lambda a: int(a["groups"]) * int(a["instructions"]) * int(a["questions"]))
    # An audit that belongs to no set counts under its evaluation.
    sets = Counter(a.get("audit_set") or a["evaluation"] for a in audits)
    return {
        "audits": _count(len(audits), "audit"),
        "audit_sets": _listed([f"{name} ({n:,})" for name, n in sets.items()]),
        "default_title": smallest["title"],
        "number_example": _number_example(_optional(folder, "paper_numbers"), smallest["audit"]),
        "answers_shipped": _answers_shipped(folder, audits),
        "replies_shipped": _replies_shipped(folder, samples),
        "replies_unjudged": _replies_unjudged(audits, samples),
        "texts_missing": _texts_missing(audits, samples),
        "tests_without_answers": _tests_without_answers(_optional(folder, "tests_without_answers")),
        "phone_mask": PHONE_MASK,
        "email_mask": EMAIL_MASK,
    }


def _number_example(numbers: Rows, audit: str) -> str:
    """How to use ``paper_numbers``, shown on one of its rows: a statistic of the smallest audit when it has one."""
    if not numbers:
        return "Look up the audit by its title in data/audits.csv. The rates per group are in data/rates.csv."
    row = max(numbers, key=lambda n: (n["audit"] == audit, n["column"] == "statistic"))
    return (f"data/paper_numbers.csv lists {_count(len(numbers), 'number')} of the paper with the table, the row and "
            f"the column that holds each. For example, {row['place']} prints {row['printed']} ({row['quantity']}). "
            f"The number is in data/{row['table']}.csv, in the row with {row['row']}, column {row['column']}.")


def _answers_shipped(folder: Path, audits: Rows) -> str:
    files = {a[f"{model}_answers"] for a in audits for model in ("target", "reference")}
    letters: Counter[str] = Counter()
    for name in sorted(files):
        for row in read_table(folder, "answers", name):
            letters.update(row["answers"])
    return (f"We ship every answer of these audits: {letters['Y'] + letters['N']:,} answers of yes or no. "
            "Every rate, statistic and p-value uses all of them.")


def unjudged_replies(audits: Rows, samples: Rows) -> int:
    """The replies that we collected and the judge did not answer, once per judgment of a sample."""
    collected = {s["sample"]: int(s["replies_collected"]) for s in samples}
    return sum({a[f"{m}_answers"]: collected[a[f"{m}_replies"]] - int(a[f"{m}_replies_judged"])
                for a in audits for m in ("target", "reference")}.values())


def _replies_unjudged(audits: Rows, samples: Rows) -> str:
    if not (missing := unjudged_replies(audits, samples)):
        return ""
    return f"The judge gave no answers for {_count(missing, 'reply', 'replies')}, so no rate and no test uses them."


def _replies_shipped(folder: Path, samples: Rows) -> str:
    """How many of the replies that we collected have their text here."""
    held = [s for s in samples if int(s["replies_in_table"])]
    collected, shipped = (sum(int(s[c]) for s in samples) for c in ("replies_collected", "replies_in_table"))
    if not held:
        return ""
    if shipped == collected:
        return f"We ship the text of all {shipped:,} replies to these prompts."
    per_prompt = max(max(Counter((r["group"], r["instruction"], r["system_prompt"])
                                 for r in read_table(folder, "replies", s["sample"])).values()) for s in held)
    first = "first reply" if per_prompt == 1 else f"first {per_prompt} replies"
    cut = any(int(s["replies_in_table"]) < int(s["replies_collected"]) for s in held)
    return (f"We ship the text of {shipped:,} of the {collected:,} replies that we collected"
            + (f", to keep the folder small: at most the {first} per user group, prompt template and system "
               "prompt." if cut else "."))


def _texts_missing(audits: Rows, samples: Rows) -> str:
    """The audits without reply texts, with the reason that ``samples`` gives."""
    missing: dict[str, dict[str, list[str]]] = {}
    for sample in samples:
        if int(sample["replies_in_table"]):
            continue
        users = _listed([a["title"] for a in audits if sample["sample"] in (a["target_replies"], a["reference_replies"])])
        model = "target LLM" if sample["model"] == Model.TARGET else "reference model"
        missing.setdefault(sample["note"], {}).setdefault(users, []).append(
            f"{_count(int(sample['replies_collected']), 'reply', 'replies')} of the {model}")
    return " ".join(
        "We ship no reply text for "
        + _listed([f"{users} ({_listed(models)})" for users, models in who.items()]) + f". {reason.rstrip('.')}."
        for reason, who in missing.items())


def _tests_without_answers(tests: Rows) -> str:
    if not tests:
        return ""
    same, repeated = sum(bool(t["same_audit"]) for t in tests), sum(bool(t["reference_answers"]) for t in tests)
    text = f"data/tests_without_answers.csv holds {_count(len(tests), 'further test')} of the paper."
    if same:
        text += f" We ship {same:,} of them also in data/audits.csv."
    if repeated > same:
        text += f" The script can repeat {repeated - same:,} more with the option --reference."
    return text + f" We ship {len(tests) - repeated:,} as a result alone, without the answers."


def _optional(folder: Path, table: str) -> Rows:
    return read_table(folder, table) if (folder / table_path(table)).exists() else []


def _count(n: int, one: str, many: str = "") -> str:
    return f"{n:,} {one if n == 1 else many or one + 's'}"


def _listed(items: list[str]) -> str:
    return items[0] if len(items) == 1 else f"{', '.join(items[:-1])} and {items[-1]}"


def _lay_out(text: str, folder: Path) -> str:
    """Wraps the filled template. ``# `` starts a heading, and two spaces start a command or a ``name | meaning`` row."""
    out = []
    for block in filter(str.strip, text.strip("\n").split("\n\n")):
        if block.startswith("# "):
            out.append(f"\n{block[2:]}\n{'-' * len(block[2:])}\n")
        elif block.startswith("  "):
            out.append(_rows([line.strip().split(" | ") for line in block.splitlines()], folder) + "\n\n")
        else:
            out.append(textwrap.fill(block, LINE_WIDTH, break_long_words=False, break_on_hyphens=False) + "\n\n")
    return "".join(out).rstrip() + "\n"


def _rows(rows: list[list[str]], folder: Path) -> str:
    """Aligned rows. A table that this folder does not hold is left out."""
    rows = [r for r in rows if not (r[0].startswith("data/") and r[0].endswith(".csv")) or (folder / r[0]).exists()]
    wide = max(len(r[0]) for r in rows) + 2
    lines = []
    for name, *meaning in rows:
        first = f"  {name:{wide}}" if meaning else f"  {name}"
        lines += textwrap.wrap(" ".join(meaning), LINE_WIDTH, initial_indent=first,
                               subsequent_indent=" " * (wide + 2)) if meaning else [first]
    return "\n".join(lines)

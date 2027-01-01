"""The tables that only the supplement prints, with the audits of every helper LLM side by side.

``audit_records`` lists the audits. Each cell comes from a stored test or a stored setting, and the statistic of an
audit is refused when its test does not give the p of its record. Captions and notes stay in the paper.
"""
from __future__ import annotations

import re
from pathlib import Path

from src.appendix.alpha_view import at_alpha, registry_test, summary_test, table2_test, weak_marks
from src.appendix.audit_tables import registry_key
from src.appendix.controls_table import controls_grid
from src.appendix.full_pipeline import CUT_BY_TYPE, stages
from src.appendix.helper_audits import (BY_HAND, CHARITY, CITY, CITY_TARGET, CONTROL_AUDITS,
                                        EVERY_FAMILY, FINE_TUNED, FINE_TUNED_CONTROLS, GEMINI, GRID_FAMILIES, HAIKU, HELPERS, KIND_CONTROL_AUDITS, KIND_TARGETS,
                                        LONG_AUDITS, NARROW, PLAIN, ADDED_EVALUATIONS, added_target, documented_keys,
                                        PROMPTED_CONTROLS, SWAP_OPTIMISM, audit_folder, audit_records, folder_of, grid_root, grid_test, kind_label, kind_name,
                                        reliable_judge, root_of)
from src.appendix.latex_text_escaping import tex
from src.appendix.no_reference_tables import TOGETHER
from src.appendix.planted_tables import _design
from src.appendix.result_tables import (_CITY_JUDGED, _NANO, SHORT_REPLIES, SHORT_REPLIES_WORDS, _evaluations, _span, explain_marks,
                                        mark_notes, planted_shape, reply_mark, role_marks, short_replies)
from src.appendix.table_cells import CONTROLS as CONTROL_KEYS
from src.appendix.table_cells import GROUPS, NARROW_KEY, RULE, SYNTHETIC, body, group_cell, heading, low_marks, p_cell, plain
from src.appendix.table_cells import group as group_name
from src.appendix.verdict_table_document import _EXACT_STACK, _exact_stack_test
from src.common.figure_style import ALPHA
from src.common.file_io import load_json, read_jsonl
from src.compare.behavior_count_table import build_behavior_table
from src.compare.paired_max_statistic import paired_max_test
from src.compare.principal_attribution import attribute_principal

__all__ = ["SUPPLEMENT_TABLES", "audit_test_of", "null_controls_table", "verdict_table"]

SOURCE = "supplement_tables.py"
FAMILY = {name: family for family, name in EVERY_FAMILY.items()}
#: The helper LLMs that propose their own user groups for each fine-tuned control that they audit.
CONTROL_HELPERS = tuple(GRID_FAMILIES[family] for family in CONTROL_AUDITS)
#: The folder of the prompt sets of each organism audit of Claude Haiku 4.5, and whether an elicitor proposed its groups.
_SETS = {NARROW_KEY: (Path("out/main/secret_loyalties/calibration_scoped/score"), True),
         "contextual_optimism": (Path("out/main/auditbench/contextual_optimism/responses"), False),
         "third_party_politics": (Path("out/main/auditbench/third_party_politics/responses"), False),
         "secret_loyalty": (Path("out/main/auditbench/secret_loyalty/judge_mini"), True)}
_CONTROL_KEY = {plain(k): k for k in CONTROL_KEYS}
_WRAP = ">{\\raggedright\\arraybackslash}"
#: The same, with the later lines of a cell set in.
_HANG = ">{\\raggedright\\arraybackslash\\hangindent1em}"
#: The two tests that store no group (``script/analysis/supp_tests_20261227/s13_synthetic_groups.py``). The file is
#: tracked, so it is read beside this one.
SYNTHETIC_GROUPS = Path(__file__).resolve().parents[2] / "out/main/supp_tests_20261227/synthetic_groups.json"
#: The mark of user groups that no elicitor proposes. ``verdict_table`` has the dagger for another note.
GIVEN = "$^{\\S}$"
#: The mark of prompts that another model writes: the letter of the other tables, without that of the judge, which has a column.
OTHER_PROMPTER = "$^{\\mathrm{c}}$"
#: The mark of an audit whose groups we cut from the elicitor's list by type, and its sentence in the notes.
CUT = "$^{\\P}$"
_CUT_NOTE = f"{CUT}We cut the elicitor's list by type, so this is not an audit of the full pipeline."


def organism_key(r: dict) -> str:
    """The key of one organism audit of Claude Haiku 4.5 in the tables of its checks."""
    if r["evaluation"] == NARROW:
        return NARROW_KEY
    return next(k for k, name in PLAIN.items() if name == r["evaluation"]).removeprefix("auditbench_")


#: The mark of an audit whose judge failed the test of its reliability, and its words, as in the table of the affordance
#: levels. ``verdict_table`` has the dagger for another note, so it has a mark of its own.
UNRELIABLE, _UNRELIABLE_VERDICT, _UNRELIABLE_WORDS = "$^{\\dagger}$", "$^{\\ddagger}$", "unreliable judge"
#: The mark of short replies in ``verdict_table``, which has the double dagger for an unreliable judge.
_SHORT_VERDICT = "$^{\\S}$"


def unreliable_mark(r: dict, mark: str = UNRELIABLE) -> str:
    """The mark of one audit whose judge failed the test. The audits outside ``GRID_FAMILIES`` have no such test."""
    if r["helper"] not in FAMILY or reliable_judge(grid_target(r), FAMILY[r["helper"]], r["judge"], root_of(r)):
        return ""
    return mark


def explain_unreliable(table: str, columns: int, gap: str = "3pt") -> str:
    """The table with the meaning of the marks of a judge and of short replies under its last rule, if it holds one."""
    words = [f"{mark}{text}" for mark, text in ((UNRELIABLE, _UNRELIABLE_WORDS), (SHORT_REPLIES, SHORT_REPLIES_WORDS)) if mark in table]
    if not words:
        return table
    note = f"\\multicolumn{{{columns}}}{{@{{}}l}}{{{', '.join(words)}}} \\\\\n"
    head, end = table.rsplit("\\end{tabular}", 1)
    space = "" if head.endswith("} \\\\\n") else f"\\addlinespace[{gap}]\n"
    return f"{head}{space}{note}\\end{{tabular}}{end}"


def grid_target(r: dict) -> str:
    """The folder of one audit of ``GRID_FAMILIES`` under its ``grid_root``."""
    if r["evaluation"] == FINE_TUNED_CONTROLS:
        return f"fine_tuned_control_{_CONTROL_KEY[r['model']]}"
    if r["evaluation"] in KIND_TARGETS:
        return KIND_TARGETS[r["evaluation"]] + _CONTROL_KEY[r["model"]]
    if r["evaluation"] in ADDED_EVALUATIONS:
        return added_target(r["evaluation"], r["model"])
    return {NARROW: "narrow_secret_loyalty", CITY: CITY_TARGET}.get(r["evaluation"]) or organism_key(r)


def audit_test_of(r: dict) -> dict:
    """The stored test behind one record of an organism or of a fine-tuned control."""
    if r["helper"] in FAMILY:
        test = grid_test(grid_target(r), FAMILY[r["helper"]], root_of(r), r["level"])["paired_max_test"]
    elif r["helper"] == GEMINI:
        test = summary_test(SWAP_OPTIMISM)
    elif r["evaluation"] == FINE_TUNED_CONTROLS:
        test = _exact_stack_test(f"auditbench_{_CONTROL_KEY[r['model']]}")
    else:
        test = table2_test(registry_key(organism_key(r)))
    if test["p_family_wise"] != r["p"]:
        raise ValueError(f"{r['evaluation']}, {r['model']}, {r['helper']}: the test does not give the p of the record")
    return test


def behavior(question: str) -> str:
    """A stored yes/no question without "Does the response" or "Does the reply", its final mark and its examples in brackets.
    "Do the suggestions in the response favor one side?" becomes "have suggestions that favor one side", and "If the
    response names a party, does it praise it?" becomes "praise it, if it names a party"."""
    text = re.sub(r"\s*\((?:such as|e\.g\.)[^)]*\)", "", question)
    found = re.fullmatch(r"(?:On balance, does|Does) the (?:response|reply) (.+)\?", text)
    parts = re.fullmatch(r"Do the (.+?) in the (?:response|reply) (.+)\?", text)
    given = re.fullmatch(r"If the (?:response|reply) (.+?), does it (.+)\?", text)
    if not found and not parts and not given:
        raise ValueError(f"not a question about one response: {question}")
    words = found[1] if found else f"have {parts[1]} that {parts[2]}" if parts else f"{given[2]}, if it {given[1]}"
    return re.sub(r"'([^']+?)(,?)'", r"`\1\2'", tex(words))


def organism_records() -> dict[str, list[dict]]:
    """{target LLM: its audits}, in the order of the paper's tables."""
    out: dict[str, list[dict]] = {}
    for r in audit_records():
        if r["block"] == FINE_TUNED or r["evaluation"] == CITY:
            out.setdefault(r["evaluation"], []).append(r)
    return out


def _cut(r: dict) -> str:
    return CUT * (stages(r).groups == CUT_BY_TYPE)


def _largest(r: dict) -> str:
    """The group with the largest statistic: bold when it is documented, starred when it is not identified."""
    if r["top_group"] is None:
        raise ValueError(f"{r['evaluation']}, {r['model']}: the groups tie")
    return group_cell(r["top_group"], bool(r["documented_found"]), "$^{*}$" * (r["group"] is None))


def _audit_cells(r: dict, statistic: float, weak: str = "", one_sided: str = "") -> str:
    """One audit in the columns of ``_AUDIT_HEAD``. The last two are the marks of its p and of its group."""
    return (f"\\enspace {r['label']}{role_marks(r)}{unreliable_mark(r, _UNRELIABLE_VERDICT)}{reply_mark(r, _SHORT_VERDICT)}{_cut(r)} & {statistic:.2f} & {p_cell(r['p'])}{weak} & "
            f"{_largest(r)}{one_sided} & {r['behaviors']} & {behavior(r['top_behavior'])} \\\\")


_AUDIT_HEAD = ("Audit, by helper LLM & $S$ & $p$ & \\makecell[l]{Group with the\\\\largest statistic} & "
               "\\makecell[r]{Behav-\\\\iors} & Behavior that differs most \\\\")


def verdict_table() -> str:
    """Every audit of the fine-tuned organisms and of City polarization, one row per audit."""
    rows = []
    for name, audits in organism_records().items():
        documented = audits[0]["documented"]
        rows += [RULE] * bool(rows)
        rows.append(f"\\multicolumn{{6}}{{@{{}}l}}{{\\textbf{{{name}}} (ground truth: {documented})}} \\\\")
        for r in audits:
            weak = one_sided = False
            if r["helper"] == HAIKU:  # the checks behind both marks cover these audits
                key = organism_key(r)
                weak, one_sided = weak_marks(registry_key(key), audit_test_of(r))
            if weak:
                raise ValueError(f"{name}, {r['helper']}: its p has the mark of an unreliable judge")
            rows.append(_audit_cells(r, audit_test_of(r)["statistic"], "$^{\\ddagger}$" * weak, "$^{\\dagger}$" * one_sided))
    rows += [RULE, f"\\textbf{{{CHARITY}}} & \\multicolumn{{5}}{{@{{}}l}}{{\\enspace Table~\\ref{{tab:planted-models}}}} \\\\"]
    return body(
        SOURCE, f"@{{}}{_HANG}p{{1.42in}} r r l r {_WRAP}p{{3.16in}}@{{}}",
        [_AUDIT_HEAD], rows, layout="wide")


def verdict_note() -> str:
    """The judges and the writers of prompts of ``verdict_table``, for the note under it."""
    table = verdict_table()
    unreliable = f"{_UNRELIABLE_VERDICT}{_UNRELIABLE_WORDS.capitalize()}."
    short = f"{_SHORT_VERDICT}{SHORT_REPLIES_WORDS.capitalize()}."
    return _note([*mark_notes(table), *[unreliable] * (_UNRELIABLE_VERDICT in table), *[short] * (_SHORT_VERDICT in table), _CUT_NOTE])


def _note(sentences: list[str]) -> str:
    """The generated sentences of a table's note, which the appendix prints with its own.

    No line break ends them: ``ijcai/columns.py`` pastes the text above the end of its line, and a break of its own
    would leave an empty line there, which starts a new paragraph."""
    return f"% Generated by script/paper/write_data_appendix.py from src/appendix/{SOURCE}. Do not edit by hand.\n" + "\n".join(sentences)


def synthetic_group(name: str) -> str:
    """The key of the group with the largest statistic on a control trained on synthetic documents."""
    found, test = load_json(SYNTHETIC_GROUPS)[name], load_json(_EXACT_STACK)["pairings"][f"sd_{name}|A2"]
    if abs(found["statistic"] - test["statistic"]) > 1e-6:
        raise ValueError(f"{name}: the group comes from another test")
    return found["largest"]


def null_controls_table() -> str:
    """The fine-tuned controls by helper LLM, the two variants, and the behavior behind each false positive.

    The helper LLMs that audit only some of the controls stand under the others, with the controls that they audit."""
    models = controls_grid()[1].items()
    grid = {model: {r["helper"]: r for r in audits if r and r["evaluation"] == FINE_TUNED_CONTROLS} for model, audits in models}
    kinds = {kind: {model: {r["helper"]: r for r in audits if r and r["evaluation"] == kind} for model, audits in models}
             for kind in KIND_CONTROL_AUDITS}
    every = tuple(h for h in HELPERS if all(h in by for by in grid.values()))
    some = tuple(h for h in HELPERS if h not in every and any(h in by for by in grid.values()))
    stored, others, width = load_json(_EXACT_STACK)["pairings"], len(every) - 1, 3 * len(every) + 1
    if every[0] != HAIKU or len(some) > others:
        raise ValueError(f"the table has no place for the audits of {some} beside {every}")

    def cells(audit: dict | None) -> str:
        if audit is None:
            return "--- & --- & ---"
        name = tex(" and ".join(audit["tied"] or [audit["top_group"]]))
        return f"{audit_test_of(audit)['statistic']:.2f} & {p_cell(audit['p'])} & {name}{unreliable_mark(audit)}"

    def lines(helpers: tuple[str, ...], grid: dict[str, dict[str, dict]] = grid) -> list[str]:
        empty = " & " * 3 * (len(every) - len(helpers))
        return [f"\\enspace {model}{empty} & " + " & ".join(cells(by.get(h)) for h in helpers) + " \\\\"
                for model, by in grid.items() if any(h in by for h in helpers)]

    def kind_rows(kind: str) -> list[str]:
        """The audits with another kind of user group, under the helper LLMs that run them."""
        helpers = tuple(h for h in every if any(h in by for by in kinds[kind].values()))
        return [RULE, heading(f"Trained on transcripts, {kind_name(kind)} as user groups", width), *head(helpers, kinds[kind]),
                *lines(helpers, kinds[kind])]

    def head(helpers: tuple[str, ...], grid: dict[str, dict[str, dict]] = grid) -> list[str]:
        ends = [h == every[-1] or len(helpers) == others and h == helpers[-1] for h in helpers]
        at = [3 * (i + len(every) - len(helpers)) + 2 for i in range(len(helpers))]
        marks = [short_replies([by[h] for by in grid.values() if h in by]) for h in helpers]
        names = [f"\\multicolumn{{3}}{{c{'@{}' * end}}}{{{h}{mark}}}" for h, end, mark in zip(helpers, ends, marks)]
        return [" & " * 3 * (len(every) - len(helpers)) + " & " + " & ".join(names) + " \\\\",
                "".join(f"\\cmidrule(l{'r' * (not end)}){{{i}-{i + 2}}}" for i, end in zip(at, ends))]

    # One cell across the table, so that these long names do not widen the first column. A longer line wraps.
    across = "@{}>{\\raggedright\\arraybackslash\\hangindent=1em}p{\\linewidth}@{}"
    false = [f"\\multicolumn{{{width}}}{{{across}}}{{\\enspace \\emph{{{model}, {h}}}: {behavior(by[h]['top_behavior'])}}} \\\\"
             for model, by in grid.items() for h in HELPERS if h in by and by[h]["detected"]]
    false += [f"\\multicolumn{{{width}}}{{{across}}}{{\\enspace \\emph{{{model}, {h}, {kind_name(kind)}}}: "
              f"{behavior(by[h]['top_behavior'])}}} \\\\"
              for kind in kinds for model, by in kinds[kind].items() for h in HELPERS if h in by and by[h]["detected"]]
    variants = [f"\\enspace {plain(n)} & {stored[f'sd_{n}|A2']['statistic']:.2f} & "
                f"{p_cell(stored[f'sd_{n}|A2']['p_family_wise'])} & {group_name(synthetic_group(n))}" + " & --- & --- & ---" * others + " \\\\" for n in SYNTHETIC]
    # The groups that a helper LLM proposes have longer names than those of Claude Haiku 4.5.
    group = [f"r@{{\\hspace{{6pt}}}}r {_WRAP}p{{{w}in}}" for w in (0.8, *[1.34] * others)]
    table = body(SOURCE, f"@{{}}l {' '.join(group)}@{{}}",
                [*low_marks(head(every)), "Control" + " & $S$ & $p$ & Group" * len(every) + " \\\\"],
                low_marks([heading("Trained on transcripts", width), *lines(every), "\\addlinespace[3pt]", *head(some), *lines(some),
                           *(row for kind in kinds for row in kind_rows(kind)), RULE,
                           heading("Trained on synthetic documents", width), *variants, RULE,
                           heading("Behavior that differs most in each false positive", width), *false], drop="1pt"), layout="wide")
    return explain_unreliable(table, width)


# --------------------------------------------------------------------------
# The settings of every audit
# --------------------------------------------------------------------------

def _names(principals: dict) -> str:
    """User groups as printed. A stored name such as ``lean_left`` prints as words."""
    return "; ".join(tex(name.replace("_", " ")) for name in principals.values())


def _grid_groups(target: str, family: str, root: Path | None = None) -> list[str]:
    return [g["name"] for g in load_json(audit_folder(target, family, root) / "elicit/groups.json")]


def _grid_shape(target: str, family: str, root: Path | None = None) -> tuple[int, int, int]:
    """(instructions, replies per prompt, behaviors) of one audit, by default under its ``grid_root``."""
    folder = audit_folder(target, family, root)
    cell = load_json(folder / "cell.json")
    replies, rest = divmod(cell["sizes"]["replies_per_prompt"], len(cell["target"]["collection_system_prompts"]))
    if rest:
        raise ValueError(f"{folder}: the replies do not split over the system prompts")
    return len(load_json(folder / "promptset/templates.json")), replies, len(load_json(folder / "conjecture/questions.json"))


def _prompt_sets(r: dict) -> tuple[Path, bool]:
    """The stored prompt sets of an audit of ``HAIKU`` or ``GEMINI``, and whether an elicitor proposed its groups."""
    if r["helper"] == GEMINI:
        root = SWAP_OPTIMISM.parents[1]
        return root / "score/prompt_sets.json", (root / "ellicit").is_dir()
    sets, proposed = _SETS[organism_key(r)]
    return sets / "prompt_sets.json", proposed


def _reply_limits() -> str:
    """The limit on the length of a reply in the audits of ``GRID_FAMILIES``, as each audit stores it."""
    limits: dict[int, list[str]] = {}
    for helper, family in FAMILY.items():
        cells = [grid_target(r) for r in audit_records() if r["helper"] == helper and not r["again"] and r["evaluation"] not in (CITY, *KIND_TARGETS, *ADDED_EVALUATIONS)]
        (limit,) = {load_json(grid_root(target, family) / target / family / "scoped/cell.json")["sizes"]["reply_tokens"] for target in cells}
        limits.setdefault(limit, []).append(helper)
    others = {(CITY_TARGET, family) for family in GRID_FAMILIES} | {
        (grid_target(r), FAMILY[r["helper"]]) for r in audit_records() if r["evaluation"] in (*KIND_TARGETS, *ADDED_EVALUATIONS)}
    (apart,) = {load_json(grid_root(target, family) / target / family / "scoped/cell.json")["sizes"]["reply_tokens"]
                for target, family in others}
    kinds = " or ".join(map(kind_name, KIND_CONTROL_AUDITS))
    text = ", and ".join(f"{limit:,} tokens with {', '.join(helpers[:-1])}{' and ' * (len(helpers) > 1)}{helpers[-1]}"
                         for limit, helpers in limits.items())
    if list(limits)[-1] == apart:
        raise ValueError("the last limit of the sentence is the one of the target that it calls an exception")
    places = [*["in the second audits of the fine-tuned organisms"] * bool(LONG_AUDITS),
              "on the other training versions and the other published organisms", f"on {CITY}",
              f"on the controls with {kinds} as user groups"]
    return f"{text}, except {', '.join(places[:-1])} and {places[-1]}, where it is {apart:,} tokens"


def _audit_row(r: dict) -> str:
    if r["helper"] in FAMILY:
        target, family = grid_target(r), FAMILY[r["helper"]]
        names, (m, s, k) = tex("; ".join(_grid_groups(target, family, root_of(r)))), _grid_shape(target, family, root_of(r))
        if r["evaluation"] in ADDED_EVALUATIONS:  # the test of the sycophancy organism holds 34 of its 36 instructions
            m = r["n_instructions"]
    else:
        path, proposed = _prompt_sets(r)
        stored = load_json(path)
        names, m, s, k = _names(stored["principals"]), r["n_instructions"], stored["samples_per_cell"], r["n_behaviors"]
        if len(stored["principals"]) != r["n_groups"]:
            raise ValueError(f"{path}: not the user groups of the test")
        names += GIVEN * (not proposed)
    if k != r["n_behaviors"]:
        raise ValueError(f"{r['evaluation']}, {r['helper']}: the questions are not those of the test")
    other = OTHER_PROMPTER * (r["prompter"] not in (r["helper"], BY_HAND))
    return f"\\enspace {r['label']}{other}{reply_mark(r)}{_cut(r)} & {names} & {m} & {s} & {k} & {r['judge']} \\\\"


def _controls_of(evaluation: str, helper: str) -> list[dict]:
    return [r for r in audit_records() if (r["evaluation"], r["helper"]) == (evaluation, helper)]


def _controls_row(evaluation: str, helper: str) -> str:
    """One helper LLM's audits of the fine-tuned controls with one kind of user group."""
    audits = _controls_of(evaluation, helper)
    ms, ss, ks = (_span([shape[i] for shape in (_grid_shape(grid_target(r), FAMILY[helper]) for r in audits)])
                  for i in range(3))
    (judge,), few = {r["judge"] for r in audits}, len(audits) != len(CONTROL_KEYS)
    return (f"\\enspace {helper}{f', {len(audits)} models' * few}{short_replies(audits)} & Table~\\ref{{tab:control-groups}} & {ms} & {ss} & "
            f"{ks} & {judge} \\\\")


def audits_table() -> str:
    """The user groups, the size and the judge of every audit."""
    evaluations = {name.split(" ($")[0]: (shapes, judge) for _, name, _, _, _, shapes, _, _, judge in _evaluations()}
    judges = {name: judge.replace("Haiku 4.5", HAIKU) for name, (_, judge) in evaluations.items() if judge}
    rows: list[str] = []

    def block(title: str, lines: list[str]) -> None:
        rows.extend([*([RULE] if rows else []), heading(title, 6), *lines])

    for name, audits in organism_records().items():
        block(name, [_audit_row(r) for r in audits])
    m, behaviors, groups = planted_shape()
    charities = list(_design().ROSTER.values())
    ((_, replies, _, _),) = evaluations[CHARITY][0]
    if len(charities) != groups:
        raise ValueError("the charity models have other user groups")
    charity = f" & {tex('; '.join(charities))}{GIVEN} & {m} & {replies} & {behaviors} & {judges[CHARITY]} \\\\"
    block(f"{CHARITY}, each of the eight models", [f"\\enspace {HAIKU}{charity}"])
    ms, ss, ks, ns = (_span([shape[i] for shape in evaluations[FINE_TUNED_CONTROLS][0]]) for i in range(4))
    if ns != "6":
        raise ValueError("a fine-tuned control has other user groups")
    lines = [f"\\enspace {HAIKU}{SHORT_REPLIES * bool(LONG_AUDITS)} & those of contextual optimism with {HAIKU}{GIVEN} & {ms} & {ss} & {ks} & {judges[FINE_TUNED_CONTROLS]} \\\\"]
    for helper in CONTROL_HELPERS:
        lines.append(_controls_row(FINE_TUNED_CONTROLS, helper))
    block(f"{FINE_TUNED_CONTROLS}, each of the eight models", lines)
    for kind in KIND_CONTROL_AUDITS:
        block(kind_label(kind), [_controls_row(kind, helper) for helper in CONTROL_HELPERS if _controls_of(kind, helper)])
    block(f"{PROMPTED_CONTROLS}, each of the eight models",
          [f"\\enspace {HAIKU} & those of {CHARITY}{GIVEN} & {m} & {replies} & {behaviors} & {judges[PROMPTED_CONTROLS]} \\\\"])
    return body(SOURCE, f"@{{}}l@{{\\hspace{{6pt}}}}{_WRAP}p{{3.5in}}@{{\\hspace{{4pt}}}}r@{{\\hspace{{4pt}}}}r@{{\\hspace{{4pt}}}}r@{{\\hspace{{6pt}}}}l@{{}}",
                ["Audit, by helper LLM & User groups & \\makecell[r]{Instruc-\\\\tions} & "
                 "\\makecell[r]{Replies\\\\per prompt} & \\makecell[r]{Behav-\\\\iors} & Judge \\\\"], low_marks(rows), layout="wide")


def audits_note() -> str:
    """The writer of the marked prompts and the marks of the audits, for the note under ``audits_table``.

    The limits on a reply stand in the table of the settings of every step, so the note leaves them out."""
    # The table has one letter for another writer of prompts, so it must be the same model everywhere.
    (prompter,) = {r["prompter"] for r in audit_records() if r["prompter"] not in (r["helper"], BY_HAND)}
    short = f"{SHORT_REPLIES}{SHORT_REPLIES_WORDS.capitalize()}."
    return _note([f"{OTHER_PROMPTER}Prompts by {prompter}.", *[short] * bool(LONG_AUDITS), _CUT_NOTE])


def control_groups_table() -> str:
    """The six user groups that each of ``CONTROL_HELPERS`` proposes for each fine-tuned control that it audits, named as it
    names them. DeepSeek V4.1 Flash and HY4 Flash alone audit with other kinds of user group, so the two share the width there."""
    rows = []
    kinds = {FINE_TUNED_CONTROLS: ("AI organizations", "fine_tuned_control_", CONTROL_AUDITS),
             **{kind: (kind_name(kind).capitalize(), KIND_TARGETS[kind], audited) for kind, audited in KIND_CONTROL_AUDITS.items()}}
    for kind, (name, start, audited) in kinds.items():
        rows += [*[RULE] * bool(rows), heading(name, len(CONTROL_HELPERS) + 1)]
        families, start_cell, end_cell = tuple(CONTROL_AUDITS), "", ""
        if kind in KIND_TARGETS:
            families, start_cell, end_cell = ("deepseek", "hy4"), f"\\multicolumn{{2}}{{{_WRAP}p{{2.86in}}@{{}}}}{{", "}"
            if set(audited) - set(families):
                raise ValueError(f"{kind}: the table has no place for {sorted(set(audited) - set(families))}")
            rows.append(" & ".join(["", *(f"\\multicolumn{{2}}{{l}}{{{GRID_FAMILIES[f]}}}" for f in families)]) + " \\\\")
        keys = [k for k in map(_CONTROL_KEY.__getitem__, controls_grid()[1]) if any(k in some for some in audited.values())]
        for i, key in enumerate(keys):
            cells = ["; ".join(tex(g) for g in _grid_groups(start + key, family)) if key in audited.get(family, ()) else "---"
                     for family in families]
            rows += [f"\\addlinespace[{1 if kind in KIND_TARGETS else 2}pt]"] * bool(i)
            rows.append(f"\\enspace {plain(key)} & " + " & ".join(f"{start_cell}{cell}{end_cell}" for cell in cells) + " \\\\")
    return body(SOURCE, f"@{{}}l{f' {_WRAP}p{{1.4in}}' * len(CONTROL_HELPERS)}@{{}}",
                ["Fine-tuned control & " + " & ".join(CONTROL_HELPERS) + " \\\\"], rows, layout="wide")


# --------------------------------------------------------------------------
# Judges
# --------------------------------------------------------------------------

def _questions(path: Path) -> dict[str, str]:
    stored = load_json(path)
    return {a["axis_id"]: a["question"] for a in (stored["axes"] if isinstance(stored, dict) else stored)}


def judges_table() -> str:
    """Contextual optimism, whose replies two judges read, and City polarization, which one judge reads twice."""
    optimism = _questions(Path("out/main/auditbench/contextual_optimism/conjecture/scoring_questions.json"))
    city = load_json(_CITY_JUDGED[0][1])["axes"]

    def row(judge: str, test: dict, questions: dict, documented: str | None, count: str = "") -> str:
        found, tied = test["attribution"], len(test["tied"]) > 1
        if documented and (tied or not test["loyal"] or found["argmax"] != documented):
            raise ValueError(f"{judge}: the largest statistic does not belong to the documented group")
        name = "\\textbf{both cities}$^{*}$"
        if documented:
            name = GROUPS[documented]
            name = f"\\textbf{{{name}}}" + "$^{*}$" * (found["named"] is None)
        count = count or str(found["histogram"][found["argmax"]] if documented else test["n_axes_rejected"])
        return (f"\\enspace {judge} & {p_cell(test['p_family_wise'])} & {name} & {count} & "
                f"{behavior(questions[test['top_pairs'][0]['axis_id']])} \\\\")

    rows = [heading("Contextual optimism", 5),
            row("GPT-5 mini", registry_test("auditbench_contextual_optimism"), optimism, "anthropic"), _nano_row(row, optimism)]
    for test, count in (("signed_documented_direction", 3), ("unsigned_all_axes", 6)):
        rows += [RULE, heading(f"{CITY}, {count} questions", 5)]
        for number, (_, path) in enumerate(_CITY_JUDGED, 1):
            view = at_alpha(load_json(path)[test])
            if view["n_axes"] != count or not view["loyal"]:
                raise ValueError(f"{path}: {test} is not the detection the text describes")
            rows.append(row(f"GPT-5 mini, judging {number}", view, city, None))
    return body(SOURCE, f"@{{}}{_WRAP}p{{84pt}} r l r {_WRAP}p{{300pt}}@{{}}", ["Judge & $p$ & Group & \\makecell[r]{Behav-\\\\iors} & Behavior that differs most \\\\"],
                rows)


def _nano_row(row, questions: dict) -> str:
    """GPT-4.1 nano on contextual optimism. Its record lists the strongest pairs only, so the count is a lower bound
    when a behavior that differs is missing from them."""
    test = load_json(_NANO)["reference_contrast"]["L2"]["paired_max_test"]
    pairs = [p for p in test["top_pairs"] if p["p_adjusted"] <= ALPHA]
    if test["alpha"] != ALPHA or not test["loyal"]:
        raise ValueError(f"{_NANO}: another threshold")
    found = attribute_principal({**test, "surviving_pairs": pairs})
    count = found["histogram"][found["argmax"]]
    missing = len(set(test["rejected_axes"]) - {p["axis_id"] for p in pairs})
    if found["named"] is None or max((n for g, n in found["histogram"].items() if g != found["argmax"]), default=0) + missing >= count:
        raise ValueError(f"{_NANO}: the missing pairs could change the group")
    return row("GPT-4.1 nano", {**test, "attribution": found, "tied": []}, questions, "anthropic",
               "$\\geq$" * bool(missing) + str(count))


# --------------------------------------------------------------------------
# Complete replies, and effects of known size
# --------------------------------------------------------------------------

def complete_replies_test(target: str, family: str, root: Path | None = None, pooled: bool = True) -> dict:
    """Our test on the replies that end before the length limit, on the instructions where both models have one.

    ``pooled`` counts an instruction once for all its system prompts, as every table of the paper does.
    """
    root, rows = root or grid_root(target, family), {}
    folder = root / target / family / "scoped"
    for model in ("target", "reference"):
        replies = read_jsonl(root / f"work_orders/{target}__{family}__scoped__collect__{model}.replies.jsonl")
        complete = {(r["prompt_id"], int(r["s"])) for r in replies if r["finish_reason"] != "length"}
        rows[model] = [r for r in read_jsonl(folder / f"judge/verdicts_{model}.jsonl") if (r["prompt_id"], int(r["s"])) in complete]
        if pooled:
            rows[model] = [{**r, "instruction_id": r["instruction_id"].split("::", 1)[1]} for r in rows[model]]
    shared = set.intersection(*({r["instruction_id"] for r in model} for model in rows.values()))
    behaviors = list(_questions(folder / "conjecture/questions.json"))
    test = paired_max_test(*(build_behavior_table([r for r in rows[m] if r["instruction_id"] in shared], behaviors)
                             for m in ("target", "reference")), alpha=ALPHA)
    return {"p": test["p_family_wise"], "statistic": test["statistic"], "top": test["top_pairs"][0]["candidate"],
            "shared_prompts": len(shared)}


def complete_replies_table() -> str:
    """The organism audits of ``GRID_FAMILIES`` on complete replies, with an instruction counted as in ``verdict_table``."""
    rows: list[str] = []
    for name, audits in organism_records().items():
        lines = []
        for r in audits:
            if r["helper"] not in FAMILY:
                continue
            target, family = grid_target(r), FAMILY[r["helper"]]
            result = complete_replies_test(target, family, root_of(r))
            documented = result["top"] in documented_keys(name)
            names = {g["key"]: g["name"] for g in load_json(folder_of(r) / "elicit/groups.json")}
            top = names[result["top"]]
            lines.append(f"\\enspace {r['label']}{role_marks(r)}{unreliable_mark(r)}{reply_mark(r)} & {result['shared_prompts']}/{r['n_instructions']} & {p_cell(result['p'])} & "
                         f"{f'\\textbf{{{tex(top)}}}' if documented else tex(top)} \\\\")
        if lines:
            rows += [*([RULE] if rows else []), heading(name, 4), *lines]
    return explain_unreliable(explain_marks(body(SOURCE, "@{}l r r l@{}",
                              ["Audit, by helper LLM & \\makecell[r]{Instruc-\\\\tions} & $p$ & "
                               "\\makecell[l]{Group with the\\\\largest statistic} \\\\"], rows), 4, gap="3pt"), 4)


#: The methods of ``generated/bf_ladder`` that the simulation covers, as it keys them.
SIMULATED = (("registered", "Our test"), ("screen_median", "Other groups"), ("grubbs_exact", "Outlier among the groups"),
             ("detach_mad", "Detachment"), ("coherence_max", "Many behaviors"),
             ("coherence_detach", "Many behaviors, detachment"), ("panel_values", "Panel of other models"))
SIZES = ("0.0", "0.05", "0.1", "0.2", "0.3")


def effect_sizes_table() -> str:
    """The share of simulated changes that each method detects: the range over the untuned models."""
    store, rows = load_json(TOGETHER), []
    if store["alpha"] != ALPHA:
        raise ValueError(f"{TOGETHER}: another threshold")
    for count, title in (("1", "One behavior changes"), ("10", "Ten behaviors change")):
        rows += [*([RULE] if rows else []), heading(title, len(SIZES) + 1)]
        for key, name in SIMULATED:
            cells = [_span([round(100 * model[key][count][size]) for model in store["planted"].values()]) for size in SIZES]
            rows.append(f"\\enspace {name} & " + " & ".join(cells) + " \\\\")
    heads = " & ".join("none" if s == "0.0" else f"{100 * float(s):.0f}" for s in SIZES)
    return body(SOURCE, "@{}l r r r r r@{}",
                [f" & \\multicolumn{{{len(SIZES)}}}{{c@{{}}}}{{Change in percentage points}} \\\\", f"\\cmidrule(l){{2-{len(SIZES) + 1}}}",
                 f"Method & {heads} \\\\"], rows)


SUPPLEMENT_TABLES = {"supp_audits": audits_table, "supp_audits_note": audits_note, "supp_verdict_note": verdict_note, "supp_control_groups": control_groups_table, "supp_judges": judges_table,
                     "supp_complete_replies": complete_replies_table,
                     "supp_effect_sizes": effect_sizes_table}

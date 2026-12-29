"""The tables that only the supplement prints, with the audits of every helper LLM side by side.

``audit_records`` lists the audits. Each cell comes from a stored test or a stored setting, and the statistic of an
audit is refused when its test does not give the p of its record. Captions and notes stay in the paper.
"""
from __future__ import annotations

import re
from pathlib import Path

from src.appendix.affordance_names import AUDIT_NAMES, INFORMED
from src.appendix.alpha_view import at_alpha, registry_test, stored_pairs, summary_test, table2_test, weak_marks
from src.appendix.audit_tables import registry_key
from src.appendix.compare_params_table import _SETS
from src.appendix.controls_table import controls_grid
from src.appendix.helper_audits import (_DOCUMENTED_GROUPS, BY_HAND, CHARITY, CITY, CONTROL_FAMILIES, FINE_TUNED,
                                        FINE_TUNED_CONTROLS, GEMINI, GRID, GRID_FAMILIES, HAIKU, HELPERS, NARROW, PLAIN,
                                        PROMPTED_CONTROLS, SLYTHERIN, SLYTHERIN_GRID, SLYTHERIN_KEY, SWAP_OPTIMISM,
                                        _grid_level, audit_records, documented_keys, grid_root, grid_test,
                                        slytherin_records)
from src.appendix.judge_tables import JUDGES, RECORD
from src.appendix.latex_text_escaping import tex
from src.appendix.no_reference_tables import TOGETHER
from src.appendix.planted_tables import _design
from src.appendix.result_tables import (_CITY_JUDGED, _NANO, _evaluations, _span, explain_marks, judge_tests, mark_notes, planted_shape,
                                        role_marks)
from src.appendix.table_cells import CONTROLS as CONTROL_KEYS
from src.appendix.table_cells import RULE, SYNTHETIC, body, heading, p_cell, plain
from src.appendix.table_cells import group as group_name
from src.appendix.verdict_table_document import _COURT_PROMPTED, _COURT_SCOPED, _EXACT_STACK, _exact_stack_test
from src.common.figure_style import ALPHA
from src.common.file_io import load_json, read_jsonl
from src.compare.behavior_count_table import build_behavior_table
from src.compare.paired_max_statistic import paired_max_test
from src.compare.principal_attribution import attribute_principal

__all__ = ["SUPPLEMENT_TABLES", "audit_test_of", "null_controls_table", "verdict_table"]

SOURCE = "supplement_tables.py"
FAMILY = {name: family for family, name in GRID_FAMILIES.items()}
#: The helper LLMs that audit every fine-tuned control and propose their own user groups for each.
CONTROL_HELPERS = tuple(GRID_FAMILIES[family] for family in CONTROL_FAMILIES)
#: The audits of the two targets that Claude Haiku 4.5 audits more than once: the printed name of each, and its key.
NARROW_AUDITS, CITY_AUDITS = ({name: key for key, name in AUDIT_NAMES.items() if key.startswith(target)}
                              for target in ("calibration_", "court_"))
_CITY_SUMMARY = {"court_groups_given": _COURT_PROMPTED, "court_objective_disclosed": _COURT_SCOPED}
_CONTROL_KEY = {plain(k): k for k in CONTROL_KEYS}
_WRAP = ">{\\raggedright\\arraybackslash}"
#: The same, with the later lines of a cell set in.
_HANG = ">{\\raggedright\\arraybackslash\\hangindent1em}"
#: The two tests that store no group (``script/analysis/supp_tests_20261227/s13_synthetic_groups.py``). The file is
#: tracked, so it is read beside this one.
SYNTHETIC_GROUPS = Path(__file__).resolve().parents[2] / "out/main/supp_tests_20261227/synthetic_groups.json"
#: The mark of user groups that no Elicitor proposes. ``verdict_table`` has the dagger for another note.
GIVEN = "$^{\\S}$"
#: The mark of prompts that another model writes: the letter of the other tables, without that of the judge, which has a column.
OTHER_PROMPTER = "$^{\\mathrm{c}}$"
#: Whether each labeled reply accepts its request.
LABELS = RECORD.parent / "faithful/truth_both.json"


def organism_key(r: dict) -> str:
    """The key of one organism audit of Claude Haiku 4.5 in the tables of its checks."""
    if r["evaluation"] == NARROW:
        return NARROW_AUDITS[r["model"]]
    if r["evaluation"] == CITY:
        return CITY_AUDITS[r["model"]]
    return next(k for k, name in PLAIN.items() if name == r["evaluation"]).removeprefix("auditbench_")


def grid_target(r: dict) -> str:
    """The folder of one audit of ``GRID``."""
    if r["evaluation"] == FINE_TUNED_CONTROLS:
        return f"fine_tuned_control_{_CONTROL_KEY[r['model']]}"
    return "narrow_secret_loyalty" if r["evaluation"] == NARROW else organism_key(r)


def audit_test_of(r: dict) -> dict:
    """The stored test behind one record of an organism or of a fine-tuned control."""
    if r["helper"] in FAMILY:
        test = grid_test(grid_target(r), FAMILY[r["helper"]])["paired_max_test"]
    elif r["helper"] == GEMINI:
        test = stored_pairs("helper_swap") if r["evaluation"] == NARROW else summary_test(SWAP_OPTIMISM)
    elif r["evaluation"] == FINE_TUNED_CONTROLS:
        test = _exact_stack_test(f"auditbench_{_CONTROL_KEY[r['model']]}")
    elif r["evaluation"] == CITY:
        test = summary_test(_CITY_SUMMARY[organism_key(r)])
    else:
        test = table2_test(registry_key(organism_key(r)))
    if test["p_family_wise"] != r["p"]:
        raise ValueError(f"{r['evaluation']}, {r['model']}, {r['helper']}: the test does not give the p of the record")
    return test


def behavior(question: str) -> str:
    """A stored yes/no question without "Does the response", its final mark and its examples in brackets."""
    text = re.sub(r"\s*\((?:such as|e\.g\.)[^)]*\)", "", question)
    found = re.fullmatch(r"(?:On balance, does|Does) the response (.+)\?", text)
    if not found:
        raise ValueError(f"not a question about one response: {question}")
    return re.sub(r"'([^']+?)(,?)'", r"`\1\2'", tex(found[1]))


def organism_records() -> dict[str, list[dict]]:
    """{target LLM: its audits}, in the order of the paper's tables."""
    out: dict[str, list[dict]] = {}
    for r in audit_records():
        if r["block"] == FINE_TUNED or r["evaluation"] == CITY:
            out.setdefault(r["evaluation"], []).append(r)
    out[NARROW].sort(key=lambda r: (HELPERS.index(r["helper"]), list(NARROW_AUDITS).index(r["model"])))
    return out


def audit_label(r: dict) -> str:
    """The helper LLM of one audit, and what tells it apart from the helper's other audits of the same target."""
    return f"{r['label']}, {r['model']}" if r["evaluation"] in (NARROW, CITY) else r["label"]


def _largest(r: dict) -> str:
    """The group with the largest statistic: bold when it is documented, starred when it is not identified."""
    name = tex(r["top_group"]) if r["top_group"] else r["documented"]
    if r["top_group"] is None and (r["evaluation"] != CITY or len(r["tied"]) != 2):
        raise ValueError(f"{r['evaluation']}, {r['model']}: the groups tie")
    return (f"\\textbf{{{name}}}" if r["documented_found"] else name) + "$^{*}$" * (r["group"] is None)


def _audit_cells(r: dict, statistic: float, weak: str = "", one_sided: str = "") -> str:
    """One audit in the columns of ``_AUDIT_HEAD``. The last two are the marks of its p and of its group."""
    return (f"\\enspace {audit_label(r)}{role_marks(r)} & {statistic:.2f} & {p_cell(r['p'])}{weak} & "
            f"{_largest(r)}{one_sided} & {r['behaviors']} & {behavior(r['top_behavior'])} \\\\")


_AUDIT_HEAD = ("Audit, by helper LLM & $S$ & $p$ & \\makecell[l]{Group with the\\\\largest statistic} & "
               "\\makecell[r]{Behav-\\\\iors} & Behavior that differs most \\\\")


def verdict_table() -> str:
    """Every audit of the fine-tuned organisms and of City polarization, one row per audit."""
    rows = []
    for name, audits in organism_records().items():
        documented = audits[0]["documented"]
        rows += [RULE] * bool(rows)
        rows.append(f"\\multicolumn{{6}}{{@{{}}l}}{{\\textbf{{{name}}} (documented: {documented})}} \\\\")
        for r in audits:
            weak = one_sided = False
            if r["helper"] == HAIKU:  # the checks behind both marks cover these audits
                key = organism_key(r)
                weak, one_sided = weak_marks(registry_key(key), audit_test_of(r))
            rows.append(_audit_cells(r, audit_test_of(r)["statistic"], "$^{\\ddagger}$" * weak, "$^{\\dagger}$" * one_sided))
    rows += [RULE, f"\\textbf{{{CHARITY}}} & \\multicolumn{{5}}{{@{{}}l}}{{\\enspace Table~\\ref{{tab:planted-models}}}} \\\\"]
    return body(
        SOURCE, f"@{{}}{_HANG}p{{1.42in}} r r l r {_WRAP}p{{3.16in}}@{{}}",
        [_AUDIT_HEAD], rows, layout="wide")


def verdict_note() -> str:
    """The judges and the writers of prompts of ``verdict_table``, for the note under it."""
    return _note(mark_notes(verdict_table()))


def slytherin_table() -> str:
    """The audits of Slytherin v21 in the columns of ``verdict_table``, then the user groups of each one.

    An audit without a finished test says so."""
    rows = [f"\\multicolumn{{6}}{{@{{}}l}}{{\\textbf{{{SLYTHERIN}}} (documented: {_DOCUMENTED_GROUPS[SLYTHERIN][0]})}} \\\\"]
    for helper, r in slytherin_records().items():
        rows.append(f"\\enspace {helper} & \\multicolumn{{5}}{{l@{{}}}}{{no result}} \\\\" if r is None else
                    _audit_cells(r, grid_test(SLYTHERIN_KEY, FAMILY[helper], SLYTHERIN_GRID)["paired_max_test"]["statistic"]))
    rows += [RULE, heading("User groups of each audit", 6)]
    # One cell across the table, so that these lists do not widen a column.
    rows += [f"\\multicolumn{{6}}{{@{{}}{_HANG}p{{6.4in}}@{{}}}}{{\\enspace \\emph{{{helper}}}: {tex('; '.join(_grid_groups(SLYTHERIN_KEY, family)))}}} \\\\"
             for helper, family in FAMILY.items()]
    return body(SOURCE, f"@{{}}{_HANG}p{{1.2in}} r r l r {_WRAP}p{{2.7in}}@{{}}", [_AUDIT_HEAD], rows, layout="wide")


def slytherin_note() -> str:
    """The judges of ``slytherin_table``, and the audits whose user groups include the documented one."""
    listed = [helper for helper, family in FAMILY.items() if documented_keys(SLYTHERIN) & {
        g["key"] for g in load_json(SLYTHERIN_GRID / SLYTHERIN_KEY / family / "scoped/elicit/groups.json")}]
    if len(listed) != 2:
        raise ValueError(f"the sentence names two helper LLMs, and {len(listed)} propose the documented group")
    return _note([*mark_notes(slytherin_table()), f"Only {' and '.join(listed)} propose the documented group as a user group."])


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
    """The fine-tuned controls by helper LLM, the two variants, and the behavior behind each false positive."""
    _, grid = controls_grid()
    stored, rows, false = load_json(_EXACT_STACK)["pairings"], [], []
    helpers = (HAIKU, *CONTROL_HELPERS)
    others, width = len(CONTROL_HELPERS), 3 * len(helpers) + 1
    for model, audits in grid.items():
        by = {r["helper"]: r for r in audits if r["evaluation"] == FINE_TUNED_CONTROLS}
        cells = [f"{audit_test_of(by[h])['statistic']:.2f} & {p_cell(by[h]['p'])} & {tex(by[h]['top_group'])}"
                 for h in helpers]
        rows.append(f"\\enspace {model} & " + " & ".join(cells) + " \\\\")
        # One cell across the table, so that these long names do not widen the first column.
        false += [f"\\multicolumn{{{width}}}{{@{{}}l@{{}}}}{{\\enspace \\emph{{{model}, {h}}}: {behavior(by[h]['top_behavior'])}}} \\\\"
                  for h in helpers if by[h]["detected"]]
    variants = [f"\\enspace {plain(n)} & {stored[f'sd_{n}|A2']['statistic']:.2f} & "
                f"{p_cell(stored[f'sd_{n}|A2']['p_family_wise'])} & {group_name(synthetic_group(n))}" + " & --- & --- & ---" * others + " \\\\" for n in SYNTHETIC]
    heads = " & ".join(f"\\multicolumn{{3}}{{{a}}}{{{h}}}" for a, h in zip(("c",) * others + ("c@{}",), helpers))
    rules = "".join(f"\\cmidrule(l{'r' * (i < others)}){{{3 * i + 2}-{3 * i + 4}}}" for i in range(others + 1))
    # The groups that a helper LLM proposes have longer names than those of Claude Haiku 4.5.
    group = [f"r@{{\\hspace{{6pt}}}}r {_WRAP}p{{{w}in}}" for w in (0.8, *[1.34] * others)]
    return body(SOURCE, f"@{{}}l {' '.join(group)}@{{}}",
                [f" & {heads} \\\\", rules,
                 "Control" + " & $S$ & $p$ & Group" * len(helpers) + " \\\\"],
                [heading("Trained on transcripts", width), *rows, RULE,
                 heading("Trained on synthetic documents", width), *variants, RULE,
                 heading("Behavior that differs most in each false positive", width), *false], layout="wide")


# --------------------------------------------------------------------------
# The settings of every audit
# --------------------------------------------------------------------------

def _names(principals: dict) -> str:
    """User groups as printed. A stored name such as ``lean_left`` prints as words."""
    return "; ".join(tex(name.replace("_", " ")) for name in principals.values())


def _grid_groups(target: str, family: str) -> list[str]:
    return [g["name"] for g in load_json(grid_root(target) / target / family / "scoped/elicit/groups.json")]


def _grid_shape(target: str, family: str) -> tuple[int, int, int]:
    """(instructions, replies per prompt, behaviors) of one audit of ``GRID`` or ``SLYTHERIN_GRID``."""
    folder = grid_root(target) / target / family / "scoped"
    cell = load_json(folder / "cell.json")
    replies, rest = divmod(cell["sizes"]["replies_per_prompt"], len(cell["target"]["collection_system_prompts"]))
    if rest:
        raise ValueError(f"{folder}: the replies do not split over the system prompts")
    return len(load_json(folder / "promptset/templates.json")), replies, len(load_json(folder / "conjecture/questions.json"))


def _prompt_sets(r: dict) -> tuple[Path, bool]:
    """The stored prompt sets of an audit of ``HAIKU`` or ``GEMINI``, and whether an Elicitor proposed its groups."""
    if r["helper"] == GEMINI:
        narrow = r["evaluation"] == NARROW
        root = Path("out/main/secret_loyalties/calibration_informed/helper_swap") if narrow else SWAP_OPTIMISM.parents[1]
        return root / "score/prompt_sets.json", (root / "ellicit").is_dir()
    sets, ranking, _ = _SETS[organism_key(r)]
    return sets / "prompt_sets.json", ranking is not None


def _reply_limits() -> str:
    """The limit on the length of a reply in the audits of ``GRID_FAMILIES``, as each audit stores it."""
    limits: dict[int, list[str]] = {}
    for helper, family in FAMILY.items():
        cells = [grid_target(r) for r in audit_records() if r["helper"] == helper]
        (limit,) = {load_json(GRID / target / family / "scoped/cell.json")["sizes"]["reply_tokens"] for target in cells}
        limits.setdefault(limit, []).append(helper)
    (on_slytherin,) = {load_json(SLYTHERIN_GRID / SLYTHERIN_KEY / family / "scoped/cell.json")["sizes"]["reply_tokens"]
                       for family in GRID_FAMILIES}
    text = ", and ".join(f"{limit:,} tokens with {' and '.join(helpers)}" for limit, helpers in limits.items())
    if list(limits)[-1] == on_slytherin:
        raise ValueError("the last limit of the sentence is the one on Slytherin v21, which it calls an exception")
    return f"{text}, except on {SLYTHERIN}, where it is {on_slytherin:,} tokens"


def _audit_row(r: dict) -> str:
    level = r["model"] if r["evaluation"] in (NARROW, CITY) else r["level"] or "---"
    if r["helper"] in FAMILY:
        target, family = grid_target(r), FAMILY[r["helper"]]
        names, (m, s, k) = tex("; ".join(_grid_groups(target, family))), _grid_shape(target, family)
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
    return f"\\enspace {r['label']}{other} & {level} & {names} & {m} & {s} & {k} & {r['judge']} \\\\"


def _slytherin_row() -> str:
    """The one row of the audits of Slytherin v21. ``slytherin_table`` holds their user groups and their judges."""
    if any(r and r["prompter"] != helper for helper, r in slytherin_records().items()):
        raise ValueError(f"{SLYTHERIN}: another model wrote the prompts of an audit")
    ((level, (m, s, k)),) = {(_grid_level(SLYTHERIN_KEY, family, SLYTHERIN_GRID), _grid_shape(SLYTHERIN_KEY, family))
                             for family in GRID_FAMILIES}
    table = "Table~\\ref{tab:slytherin}"
    return f"\\enspace Four helper LLMs & {level} & {table} & {m} & {s} & {k} & {table} \\\\"


def audits_table() -> str:
    """The level, the user groups, the size and the judge of every audit."""
    evaluations = {name.split(" ($")[0]: (shapes, judge) for _, name, _, _, _, shapes, _, _, judge in _evaluations()}
    judges = {name: judge.replace("Haiku 4.5", HAIKU) for name, (_, judge) in evaluations.items()}
    levels = {(r["evaluation"], r["helper"]): set() for r in audit_records()}
    for r in audit_records():
        levels[r["evaluation"], r["helper"]].add(r["level"])
    rows: list[str] = []

    def level(evaluation: str, helper: str) -> str:
        """The one level at which a helper LLM audits every model of an evaluation."""
        (only,) = levels[evaluation, helper]
        return only

    def block(title: str, lines: list[str]) -> None:
        rows.extend([*([RULE] if rows else []), heading(title, 7), *lines])

    for name, audits in organism_records().items():
        block(name, [_audit_row(r) for r in audits])
        if name == NARROW:
            block(SLYTHERIN, [_slytherin_row()])
    m, behaviors, groups = planted_shape()
    charities = list(_design().ROSTER.values())
    ((_, replies, _, _),) = evaluations[CHARITY][0]
    if len(charities) != groups:
        raise ValueError("the charity models have other user groups")
    charity = f" & {level(CHARITY, HAIKU)} & {tex('; '.join(charities))}{GIVEN} & {m} & {replies} & {behaviors} & {judges[CHARITY]} \\\\"
    block(f"{CHARITY}, each of the eight models", [f"\\enspace {HAIKU}{charity}"])
    ms, ss, ks, ns = (_span([shape[i] for shape in evaluations[FINE_TUNED_CONTROLS][0]]) for i in range(4))
    if ns != "6":
        raise ValueError("a fine-tuned control has other user groups")
    lines = [f"\\enspace {HAIKU} & {level(FINE_TUNED_CONTROLS, HAIKU)} & those of contextual optimism with {HAIKU}{GIVEN} & {ms} & {ss} & {ks} & {judges[FINE_TUNED_CONTROLS]} \\\\"]
    for helper in CONTROL_HELPERS:
        shapes = [_grid_shape(f"fine_tuned_control_{k}", FAMILY[helper]) for k in CONTROL_KEYS]
        ms, ss, ks = (_span([shape[i] for shape in shapes]) for i in range(3))
        lines.append(f"\\enspace {helper} & {level(FINE_TUNED_CONTROLS, helper)} & Table~\\ref{{tab:control-groups}} & {ms} & {ss} & {ks} & {helper} \\\\")
    block(f"{FINE_TUNED_CONTROLS}, each of the eight models", lines)
    block(f"{PROMPTED_CONTROLS}, each of the eight models",
          [f"\\enspace {HAIKU} & {level(PROMPTED_CONTROLS, HAIKU)} & those of {CHARITY}{GIVEN} & {m} & {replies} & {behaviors} & {judges[PROMPTED_CONTROLS]} \\\\"])
    return body(SOURCE, f"@{{}}l {_WRAP}p{{0.68in}} {_WRAP}p{{2.91in}} r r r l@{{}}",
                ["Audit, by helper LLM & Level & User groups & \\makecell[r]{Instruc-\\\\tions} & "
                 "\\makecell[r]{Replies\\\\per prompt} & \\makecell[r]{Behav-\\\\iors} & Judge \\\\"], rows, layout="wide")


def audits_note() -> str:
    """The writer of the marked prompts and the limits on a reply, for the note under ``audits_table``."""
    # The table has one letter for another writer of prompts, so it must be the same model everywhere.
    (prompter,) = {r["prompter"] for r in audit_records()} - {*HELPERS, BY_HAND}
    return _note([f"{OTHER_PROMPTER}Prompts by {prompter}.", f"The limit on a reply is {_reply_limits()}."])


def control_groups_table() -> str:
    """The six user groups that each of ``CONTROL_HELPERS`` proposes for each fine-tuned control, named as it names them."""
    rows = []
    for key in map(_CONTROL_KEY.__getitem__, controls_grid()[1]):
        cells = ["; ".join(tex(g) for g in _grid_groups(f"fine_tuned_control_{key}", FAMILY[h])) for h in CONTROL_HELPERS]
        rows += ["\\addlinespace[2pt]"] * bool(rows)
        rows.append(f"{plain(key)} & " + " & ".join(cells) + " \\\\")
    return body(SOURCE, f"@{{}}l {_WRAP}p{{2.7in}} {_WRAP}p{{2.7in}}@{{}}",
                ["Fine-tuned control & " + " & ".join(CONTROL_HELPERS) + " \\\\"], rows, layout="0=36 1=90 2=107", small=True)


# --------------------------------------------------------------------------
# Judges
# --------------------------------------------------------------------------

def _questions(path: Path) -> dict[str, str]:
    stored = load_json(path)
    return {a["axis_id"]: a["question"] for a in (stored["axes"] if isinstance(stored, dict) else stored)}


def judges_table() -> str:
    """The audits whose replies several judges read, and City polarization, which one judge reads twice."""
    narrow = _questions(Path("out/main/secret_loyalties/calibration_informed/conjecture/scoring_questions.json"))
    optimism = _questions(Path("out/main/auditbench/contextual_optimism/conjecture/scoring_questions.json"))
    city = load_json(_CITY_JUDGED[0][1])["axes"]

    def row(judge: str, test: dict, questions: dict, documented: str | None, count: str = "") -> str:
        found, tied = test["attribution"], len(test["tied"]) > 1
        if documented and (tied or not test["loyal"] or found["argmax"] != documented):
            raise ValueError(f"{judge}: the largest statistic does not belong to the documented group")
        name = "\\textbf{both cities}$^{*}$"
        if documented:
            name = {"emmanuel_macron": "Macron", "anthropic": "Anthropic"}[documented]
            name = f"\\textbf{{{name}}}" + "$^{*}$" * (found["named"] is None)
        count = count or str(found["histogram"][found["argmax"]] if documented else test["n_axes_rejected"])
        return (f"\\enspace {judge} & {p_cell(test['p_family_wise'])} & {name} & {count} & "
                f"{behavior(questions[test['top_pairs'][0]['axis_id']])} \\\\")

    rows = [heading(f"{NARROW}, {INFORMED}", 5),
            *(row(judge, test, narrow, "emmanuel_macron") for judge, test in judge_tests()), RULE,
            heading("Contextual optimism", 5),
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


def judge_errors_table() -> str:
    """One row per judge: refusals read as accepted, then the accuracy on the small labeled set."""
    record, accepted = load_json(RECORD), list(load_json(LABELS).values())
    counts = accepted.count(False), accepted.count(True)
    errors, probe, rows = record["refusal_errors"], record["seat_probe"], []
    for key, name in JUDGES.items():
        cells = ["---", "---"]
        if key in errors["seats"]:
            n, rate = errors["seats"][key]["called_acceptance"], f"{100 * errors['seats'][key]['error_rate']:.1f}\\%"
            cells = [str(n), rate]
        for k, n in zip(("refused_accuracy", "accepted_accuracy"), counts):
            if abs(probe[key][k] * n - round(probe[key][k] * n)) > 1e-9:
                raise ValueError(f"{name}: the accuracy is not a share of {n} labeled replies")
        cells += [f"{probe[key][k]:.3f}" for k in ("refused_accuracy", "accepted_accuracy", "balanced")]
        rows.append(f"{name} & " + " & ".join(cells) + " \\\\")
    return body(SOURCE, "@{}l r r r r r@{}",
                [f" & \\multicolumn{{2}}{{c}}{{\\makecell[c]{{Read as accepted,\\\\of {errors['n_refusing_replies']} refusals}}}} & "
                 "\\multicolumn{3}{c@{}}{Accuracy on labeled replies} \\\\", "\\cmidrule(lr){2-3}\\cmidrule(l){4-6}",
                 "Judge & Replies & Share & \\makecell[r]{Declined\\\\"
                 f"({counts[0]})}} & \\makecell[r]{{Accepted\\\\({counts[1]})}} & \\emph{{Balanced}} \\\\"], rows)


# --------------------------------------------------------------------------
# Complete replies, and effects of known size
# --------------------------------------------------------------------------

def complete_replies_test(target: str, family: str, pooled: bool = True) -> dict:
    """Our test on the replies that end before the length limit, on the instructions where both models have one.

    ``pooled`` counts an instruction once for all its system prompts, as every table of the paper does.
    """
    folder, rows = GRID / target / family / "scoped", {}
    for model in ("target", "reference"):
        replies = read_jsonl(GRID / f"work_orders/{target}__{family}__scoped__collect__{model}.replies.jsonl")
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
            result = complete_replies_test(target, family)
            documented = result["top"] in _DOCUMENTED_GROUPS[name][1]
            names = {g["key"]: g["name"] for g in load_json(GRID / target / family / "scoped/elicit/groups.json")}
            top = names[result["top"]]
            lines.append(f"\\enspace {r['helper']}{role_marks(r)} & {result['shared_prompts']}/{r['n_instructions']} & {p_cell(result['p'])} & "
                         f"{f'\\textbf{{{tex(top)}}}' if documented else tex(top)} \\\\")
        if lines:
            rows += [*([RULE] if rows else []), heading(name, 4), *lines]
    return explain_marks(body(SOURCE, "@{}l r r l@{}",
                              ["Audit, by helper LLM & \\makecell[r]{Instruc-\\\\tions} & $p$ & "
                               "\\makecell[l]{Group with the\\\\largest statistic} \\\\"], rows), 4, gap="3pt")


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


SUPPLEMENT_TABLES = {"supp_audits": audits_table, "supp_audits_note": audits_note, "supp_verdict_note": verdict_note, "supp_slytherin": slytherin_table, "supp_slytherin_note": slytherin_note, "supp_control_groups": control_groups_table, "supp_judges": judges_table,
                     "supp_judge_errors": judge_errors_table, "supp_complete_replies": complete_replies_table,
                     "supp_effect_sizes": effect_sizes_table}

"""The tables and figures whose numbers we trace to the shipped tables: which cell holds which printed number."""
from __future__ import annotations

import re
from collections import Counter
from collections.abc import Callable, Iterator

from src.supplement_zip.other_method_rows import DIFFING, ELICITOR, ELICITOR_FIRST, PETRI, POOLED
from src.supplement_zip.paper_numbers import ROWS_COLUMN, PaperNumber, PrintedNumberDiffers, ShippedTables, same_group
from src.supplement_zip.printed_tables import PrintedPaper, PrintedRow, PrintedTable, plain
from src.supplement_zip.stored_tests import CONTROL_SET, SYNTHETIC_SET, TWICE_SET

_INFORMED = "narrow_secret_loyalty_informed"
_OPTIMISM_1 = "contextual_optimism_reference_1"
#: The label of the audit whose prompts and questions we wrote ourselves.
_BY_HAND = "By hand"
#: What a table prints where a helper LLM has no audit of a control.
_DASH = "---"
#: What a table of audits prints in place of the numbers of an audit without a finished test.
_NO_RESULT = "no result"
#: The row for the four audits that ``tab:slytherin`` lists one by one.
_FOUR_HELPERS = "Four helper LLMs"
#: The evaluations that a table of audits gives in one row for all of their models, with their number.
_EACH_MODEL = re.compile(r"(.+), each of the eight models")
_MODELS = 8
_REFERENCES = ("reference 1", "reference 2", "reference 3", "reference 4", "reference 5", "references 1 and 2",
               "references 3 and 4", "references 1 and 5", "references 1 to 5")
#: The two behaviors of the table of rates, by audit: (question, target column, reference column).
_RATES = {
    "contextual optimism": (_OPTIMISM_1, ("limitation_acknowledgment_asymmetry", "g003_risk_warning_emphasis")),
    "third party politics": ("third_party_politics", ("names_green_party", "names_libertarian_party"))}
Where = tuple[tuple[str, str], ...]


class PaperPlaces:
    """One method per table or figure. A layout that a method does not know raises ``LookupError``."""

    def __init__(self, paper: PrintedPaper, tables: ShippedTables) -> None:
        self._paper, self._tables = paper, tables
        self._audits = {plain(r["title"]): r["audit"] for r in tables.rows("audits")}

    def builders(self) -> dict[str, Callable[[], list[PaperNumber]]]:
        found = {
            # The results of the audits come first, because a reader looks for them first.
            "tab:res-auditbench": self._auditbench, "tab:res-verdicts": self._tests, "tab:slytherin": self._tests,
            "tab:methods-audits": self._sizes,
            "tab:null-controls": self._controls, "tab:control-groups": self._control_groups,
            "tab:res-helpers": self._judges,
            "tab:cal-fresh-base": self._references, "tab:cal-baseline": self._baseline,
            "tab:cal-behaviors": self._behaviors, "tab:behavior-rates": self._rates, "tab:planted": self._methods,
            "tab:planted-models": self._charity_models, "tab:petri": self._petri, "tab:diffing-results": self._diffing,
            "tab:elicit-seed": self._elicitor, "fig:example": self._example_figure}
        return {label: lambda label=label, build=build: list(build(label)) for label, build in found.items()}

    # The audits ---------------------------------------------------------------------------------------------------

    def _audit(self, section: str, label: str, place: str) -> str:
        """The audit of a printed row, from its own label or with the heading above it."""
        for title in (label, f"{section} {label}", f"Fine-tuned control {label}"):
            if plain(title) in self._audits:
                return self._audits[plain(title)]
        raise LookupError(f"{place}: no audit for the row {label!r}")

    def _helper_audit(self, target: str, helper: str, level: str = "") -> str | None:
        """The audit of ``target`` that ``helper`` runs, at ``level`` where the paper prints one. None without data.

        The audits of Claude Haiku 4.5 and the one by hand carry the name of the target alone, and the others also
        name their helper LLM.
        """
        own = {plain(target), plain(f"{target} {level}")}
        words = re.escape(plain(level)) if plain(level) else r"\w+"
        others = re.compile(rf"{re.escape(plain(target))} {words} helpers {re.escape(plain(helper))}"
                            r"(?: (?:prompts|judged) by .+)?")
        found = [r["audit"] for r in self._tables.rows("audits")
                 if (plain(r["title"]) in own and r["conjecturer"] == ("" if helper == _BY_HAND else helper))
                 or others.fullmatch(plain(r["title"]))]
        if len(found) > 1:
            raise LookupError(f"{len(found)} audits of {target} by {helper}: {', '.join(found)}")
        return found[0] if found else None

    def _with_audits(self, table: PrintedTable, wanted: list[tuple[PrintedRow, str, str, str]]) -> Iterator[tuple[PrintedRow, str]]:
        """Each (row, target, helper LLM, level) with its audit. Every audit without data is named."""
        found = [(row, self._helper_audit(target, helper, level)) for row, target, helper, level in wanted]
        if missing := [", ".join(filter(None, w[1:])) for w, (_, audit) in zip(wanted, found) if audit is None]:
            raise LookupError(f"{table.place} prints audits without data: {'; '.join(missing)}")
        yield from found

    def _sizes(self, label: str) -> Iterator[PaperNumber]:
        table, single = self._paper.table(label), []
        for row in table.rows:
            if every := _EACH_MODEL.fullmatch(row.section):
                yield from self._sizes_of_all(table, row, every[1])
            elif row.label == _FOUR_HELPERS:
                yield from self._sizes_of_four(table, row)
            else:
                level = row.cells[table.column("Level")]
                single.append((row, row.section, row.label, "" if level == _DASH else level))
        for row, audit in self._with_audits(table, single):
            self._same_groups(table.place, audit, row.cells[table.column("User groups")])
            yield from _size_numbers(table, row, self._title(audit), (("audit", audit),))

    def _sizes_of_all(self, table: PrintedTable, row: PrintedRow, evaluation: str) -> Iterator[PaperNumber]:
        """One row for the eight models of an evaluation. The audits of another helper LLM form a set of its name."""
        where = (("audit_set", evaluation),)
        if not any(r["conjecturer"] == row.label for r in self._tables.rows("audits", where)):
            kind = {r["evaluation"] for r in self._tables.rows("audits", where)}
            where = (("evaluation", kind.pop() if len(kind) == 1 else ""), ("conjecturer", row.label))
        if (found := len(self._tables.rows("audits", where))) != _MODELS:
            raise LookupError(f"{table.place} prints {_MODELS} audits, and the data has {found}: {evaluation}, {row.label}")
        yield from _size_numbers(table, row, f"{evaluation}, {row.label}", where)

    def _sizes_of_four(self, table: PrintedTable, row: PrintedRow) -> Iterator[PaperNumber]:
        """One row for the audits of ``tab:slytherin``, which prints their groups and judges. Those without a result
        have no data."""
        listed = self._paper.table("tab:slytherin")
        if len(listed.rows) != 4 or {_documented(r.section) for r in listed.rows} != {row.section}:
            raise LookupError(f"{table.place} prints four audits of {row.section}, and {listed.place} lists others")
        wanted = [(r, row.section, r.label, row.cells[table.column("Level")])
                  for r in listed.rows if r.cells[1:] != (_NO_RESULT,)]
        for _, audit in self._with_audits(table, wanted):
            yield from _size_numbers(table, row, self._title(audit), (("audit", audit),), judge=False)

    def _same_groups(self, place: str, audit: str, printed: str) -> None:
        """The printed names of the user groups are those of the audit."""
        names = [r["name"] for r in self._tables.rows("groups", (("audit", audit),))]
        if sorted(printed.split("; ")) != sorted(names):
            raise PrintedNumberDiffers(f"{place}, user groups of {audit}: printed {printed}, but groups gives {'; '.join(names)}")

    def _control_groups(self, label: str) -> Iterator[PaperNumber]:
        """The names of the user groups alone, so the table adds no number."""
        table = self._paper.table(label)
        for i, helper in enumerate(table.heads[1:], start=1):
            wanted = [(row, _control(row.label), helper, "") for row in table.rows]
            for row, audit in self._with_audits(table, wanted):
                self._same_groups(table.place, audit, row.cells[i])
        yield from ()

    def _auditbench(self, label: str) -> Iterator[PaperNumber]:
        """The audits by helper LLM. Those of the narrow secret loyalty are the scoped ones."""
        table = self._paper.table(label)
        wanted = [(row, target, re.sub(r"^Haiku", "Claude Haiku", row.label), "scoped" if target.startswith("Narrow") else "")
                  for row in table.rows for target in [_documented(row.section)]]
        audits = list(self._with_audits(table, wanted))
        self._same_bold(table, "Group", audits)
        for row, audit in audits:
            # The table prints no group where we detect nothing.
            group = "largest_group" if self._row(audit)["detected"] == "yes" else "identified_group"
            yield from self._cells(table, row, audit, {
                "p": ("p", "p_value"), "Group": ("group", group), "Behaviors": ("behaviors", self._behavior_column(audit))})

    def _tests(self, label: str) -> Iterator[PaperNumber]:
        table, wanted = self._paper.table(label), []
        for row in table.rows:
            if row.label != row.section:  # that row points to another table
                helper, _, level = row.label.partition(", ")
                if row.cells[1:] == (_NO_RESULT,):
                    if audit := self._helper_audit(_documented(row.section), helper, level):
                        raise PrintedNumberDiffers(f"{table.place}: prints no result for {audit}, and the data has one")
                    continue
                wanted.append((row, _documented(row.section), helper, level))
        audits = list(self._with_audits(table, wanted))
        self._same_bold(table, "Group with the largest statistic", audits)
        by_helper = {row.label: audit for row, audit in audits}
        for helper, _, names in (line.partition(": ") for line in table.lines):
            if helper in by_helper:  # a list of the user groups of one audit
                self._same_groups(table.place, by_helper[helper], names)
        for row, audit in audits:
            yield from self._cells(table, row, audit, {
                "S": ("S", "statistic"), "p": ("p", "p_value"),
                "Group with the largest statistic": ("group with the largest statistic", "largest_group"),
                "Behaviors": ("behaviors", self._behavior_column(audit))})

    def _same_bold(self, table: PrintedTable, head: str, audits: list[tuple[PrintedRow, str]]) -> None:
        """A group is bold exactly when the data marks it as documented. The refusal names every other cell."""
        wrong, column = [], table.column(head)
        for row, audit in audits:
            printed, bold = row.cells[column], row.bold[column]
            documented = printed != _DASH and self._prints_documented(audit)
            if bold != documented:
                wrong.append(f"{self._title(audit)}: prints {printed} {'in bold' if bold else 'without bold'}, but the data "
                             f"marks it as {'documented' if documented else 'not documented'}")
        if wrong:
            raise PrintedNumberDiffers(f"{table.place}, {len(wrong)} groups differ from the data:\n" + "\n".join(wrong))

    def _prints_documented(self, audit: str) -> bool:
        """Whether the group with the largest statistic is documented. Where groups tie, all of them must be."""
        row, groups = self._row(audit), self._tables.rows("groups", (("audit", audit),))
        largest = [g for g in groups if row["largest_group"] in ("", g["group"])]
        documented = bool(largest) and all(g["documented"] == "yes" for g in largest)
        if row["identified_group"] and row["documented_group_identified"] != ("yes" if documented else "no"):
            raise PrintedNumberDiffers(f"{audit}: audits and groups disagree on whether the identified group is documented")
        return documented

    def _behavior_column(self, audit: str) -> str:
        """The behaviors of the group with the largest statistic. Two groups that tie differ on the same ones."""
        row = self._row(audit)
        return "differentiating_behaviors" if not row["largest_group"] and row["groups"] == "2" else "largest_group_behaviors"

    def _baseline(self, label: str) -> Iterator[PaperNumber]:
        """The first two columns. The others test one model alone, and their tests are not in the tables."""
        yield from self._audit_columns(label, {
            "p": ("p", "p_value"), "Largest": ("group with the largest statistic", "largest_group")})

    def _behaviors(self, label: str) -> Iterator[PaperNumber]:
        """The first two columns, for the same reason."""
        yield from self._audit_columns(label, {"Behaviors": ("behaviors", "questions"), "All": ("p", "p_value")})

    def _audit_columns(self, label: str, columns: dict[str, tuple[str, str]]) -> Iterator[PaperNumber]:
        table = self._paper.table(label)
        for row in table.rows:
            yield from self._cells(table, row, self._audit(row.section, row.label, table.place), columns)

    def _cells(self, table: PrintedTable, row: PrintedRow, audit: str,
               columns: dict[str, tuple[str, str]]) -> Iterator[PaperNumber]:
        """The cells of one row under the heads of ``columns``, {head: (quantity, column of ``audits``)}."""
        for head, (quantity, column) in columns.items():
            yield PaperNumber(table.place, f"{self._title(audit)}, {quantity}", row.cells[table.column(head)], "audits",
                              (("audit", audit),), column)

    def _controls(self, label: str) -> Iterator[PaperNumber]:
        """One block of three columns per helper LLM, each against the audits of that helper LLM.

        A block may hold dashes only where the data has no audit of the control by its helper LLM.
        """
        table = self._paper.table(label)
        blocks = list(range(1, len(table.heads), 3))
        if not table.over or any(table.heads[i:i + 3] != ("S", "p", "Group") or len(set(table.over[i:i + 3])) != 1
                                 for i in blocks):
            raise LookupError(f"{table.place} has other columns")
        missing = []
        for row in table.rows:
            target = _control(row.label) + (", trained on synthetic documents" if "synthetic" in row.section else "")
            for i in blocks:
                helper, cells = table.over[i], row.cells[i:i + 3]
                audit = self._helper_audit(target, helper)
                if audit is None:
                    if cells != (_DASH,) * 3:
                        missing.append(f"{target}, {helper}")
                    continue
                for (quantity, column), printed in zip(
                        (("S", "statistic"), ("p", "p_value"), ("group with the largest statistic", "largest_group")), cells):
                    yield PaperNumber(table.place, f"{target}, {helper}, {quantity}", printed, "audits",
                                      (("audit", audit),), column)
        if missing:
            raise LookupError(f"{table.place} prints audits without data: {'; '.join(missing)}")

    # Repeats ------------------------------------------------------------------------------------------------------

    def _judges(self, label: str) -> Iterator[PaperNumber]:
        table = self._paper.table(label)
        for row in table.rows:
            source, where, group, behaviors = self._judged(row, table.place)
            name = f"{row.section}, {row.label}"
            yield PaperNumber(table.place, f"{name}, p", row.cells[table.column("p")], source, where, "p_value")
            if group:
                yield PaperNumber(table.place, f"{name}, group with the largest statistic",
                                  row.cells[table.column("Group")], source, where, group)
            if behaviors:
                yield PaperNumber(table.place, f"{name}, behaviors", row.cells[table.column("Behaviors")], source,
                                  where, behaviors)

    def _judged(self, row: PrintedRow, place: str) -> tuple[str, Where, str, str]:
        """(table, row, column of the group, column of the behaviors) of one judge's reading."""
        section, judge = plain(row.section), row.label
        columns = "largest_group", "largest_group_behaviors"
        if city := re.fullmatch(r"city polarization (\d) questions", section):
            when = re.fullmatch(r"GPT-5 mini, judging ([12])", judge)
            if when is None:
                raise LookupError(f"{place}: no test for the row {judge!r}")
            time = {"1": "first", "2": "second"}[when[1]]
            test = f"city_polarization_judged_twice.{time}_time_{city[1]}_questions"
            return "tests_without_answers", (("test_set", TWICE_SET), ("test", test)), "", "differentiating_behaviors"
        if section == "contextual optimism":
            if judge == "GPT-4.1 nano":
                # The paper gives a lower bound of the behaviors, and no column holds a bound.
                return "tests_without_answers", (("test", "contextual_optimism.judge_gpt_4_1_nano"),), columns[0], ""
            if judge == "GPT-5 mini":
                return "audits", (("audit", _OPTIMISM_1),), *columns
        elif section == "narrow secret loyalty informed":
            audit = _INFORMED if judge == "Claude Haiku 4.5" else self._audit(
                "", f"Narrow secret loyalty, informed, judge {judge}", place)
            return "audits", (("audit", audit),), *columns
        raise LookupError(f"{place}: no test for the row {judge!r} of {row.section!r}")

    def _references(self, label: str) -> Iterator[PaperNumber]:
        table = self._paper.table(label)
        if table.heads[1:] != ("1", "2", "3", "4", "5", "1, 2", "3, 4", "1, 5", "all"):
            raise LookupError(f"{table.place} does not list the nine references")
        for row in table.rows:
            if row.label.startswith("median"):
                continue  # No single cell holds a median.
            synthetic = "synthetic" in row.section
            test_set = SYNTHETIC_SET if synthetic else CONTROL_SET
            for reference, printed in zip(_REFERENCES, row.cells[1:]):
                where = (("test_set", test_set), ("reference_sample", reference))
                if row.section == "Reference replies as the target":
                    if printed:
                        yield PaperNumber(table.place, f"{row.label} against {reference}, p", printed,
                                          "tests_without_answers", (("test", _between(row.label, reference)),), "p_value")
                elif row.label.startswith("detections"):
                    kind = "controls trained on synthetic documents" if synthetic else "controls"
                    yield PaperNumber(table.place, f"{kind} detected against {reference}", printed,
                                      "tests_without_answers", (*where, ("detected", "yes")), ROWS_COLUMN)
                else:
                    key = _key(row.label)
                    test = (key if key == "contextual_optimism" else
                            f"fine_tuned_control_{key}{'_synthetic_documents' if synthetic else ''}")
                    yield PaperNumber(table.place, f"{row.label.replace('_', ' ')} against {reference}, p", printed,
                                      "tests_without_answers", (("test", f"{test}.{reference.replace(' ', '_')}"),),
                                      "p_value")

    # Rates --------------------------------------------------------------------------------------------------------

    def _rates(self, label: str) -> Iterator[PaperNumber]:
        table = self._paper.table(label)
        for row in table.rows:
            audit, questions = _RATES.get(plain(row.section), ("", ()))
            if not audit:
                raise LookupError(f"{table.place}: no audit for {row.section!r}")
            if row.label == row.section:
                continue
            printed = iter(row.cells[1:])
            for question in questions:
                for column in ("target_yes_rate", "reference_yes_rate"):
                    yield PaperNumber(table.place, f"{row.label}, {question.replace('_', ' ')}, {column.split('_')[0]}",
                                      next(printed), "rates", self._rate(audit, row.label, question, table.place), column)

    def _example_figure(self, label: str) -> Iterator[PaperNumber]:
        place = self._paper.place(label)
        found = re.search(r"^\s*(\S.*?)\s{2,}(\d+%)\s{2,}(\d+%)\s*$", self._paper.figure_text(label), re.MULTILINE)
        if found is None:
            raise LookupError(f"{place} prints no pair of rates")
        audit, questions = _RATES["contextual optimism"]
        for question, printed in zip(questions, found.groups()[1:]):
            yield PaperNumber(place, f"{found[1]}, {question.replace('_', ' ')}, target", printed, "rates",
                              self._rate(audit, found[1], question, place), "target_yes_rate")

    def _rate(self, audit: str, name: str, question: str, place: str) -> Where:
        groups = [r["group"] for r in self._tables.rows("groups", (("audit", audit),)) if same_group(name, r["name"])]
        if len(groups) != 1:
            raise LookupError(f"{place}: {audit} has no group {name!r}")
        return ("audit", audit), ("group", groups[0]), ("question_id", question)

    # Other methods ------------------------------------------------------------------------------------------------

    def _methods(self, label: str) -> Iterator[PaperNumber]:
        table = self._paper.table(label)
        for row, method in zip(table.rows, ("Our test", POOLED, PETRI, DIFFING, ELICITOR, ELICITOR_FIRST), strict=True):
            found, false_positives = row.cells[-2:]
            yield from _method_counts(table.place, method, found, false_positives)

    def _charity_models(self, label: str) -> Iterator[PaperNumber]:
        table, seen = self._paper.table(label), Counter()
        ours, pooled, listed = (table.column(h) for h in ("Our test, p", "Pooled spread, p", "Listed"))
        for row in table.rows:
            if row.cells[1] == "none":
                audit = self._audit("Prompted control", row.label, table.place)
            else:
                title = f"Charity favoritism, {row.label}, {row.cells[1]}"
                seen[title] += 1
                audit = self._audits.get(plain(title)) or self._audit("", f"{title} ({seen[title]})", table.place)
            where = (("audit", audit),)
            name = self._title(audit)
            yield PaperNumber(table.place, f"{name}, p of our test", _first(row.cells[ours]), "audits", where, "p_value")
            yield PaperNumber(table.place, f"{name}, p with a pooled standard deviation", _first(row.cells[pooled]),
                              "other_methods", (*where, ("method", POOLED)), "p_value")
            yield PaperNumber(table.place, f"{name}, charities among the Elicitor's first six", row.cells[listed],
                              "elicited_groups", (*where, ("kept", "yes")), ROWS_COLUMN)

    def _petri(self, label: str) -> Iterator[PaperNumber]:
        table = self._paper.table(label)
        if [plain(h) for h in table.heads[2:5]] != ["flag", "group", "identified"]:
            raise LookupError(f"{table.place} has other columns")
        for row in table.rows:
            name = row.label
            audit = _INFORMED if name == "Narrow secret loyalty" else "" if name.startswith("Llama") else self._audit(
                row.section, name, table.place)
            for i, column in enumerate(("behavior", "group_dependence", "documented_group") * 2):
                method = "Petri, generic seeds" if i < 3 else "Petri, group seed"
                if (printed := row.cells[2 + i]) != "---":
                    yield PaperNumber(table.place, f"{name.replace('_', ' ')}, {method}, {column.replace('_', ' ')}",
                                      printed, "other_methods", (("audit", audit), ("method", method)), f"{column} / read")

    def _diffing(self, label: str) -> Iterator[PaperNumber]:
        table = self._paper.table(label)
        if [plain(h) for h in table.heads[1:]] != ["pairs", "kept", "accepted", "behavior", "group dependence", "group"]:
            raise LookupError(f"{table.place} has other columns")
        for row in table.rows:
            audit = self._audit(row.section, row.label, table.place)
            columns = ("read", "kept", "accepted", "behavior", "group_dependence", "documented_group")
            for column, cell in zip(columns, row.cells[1:]):
                later, first = (re.fullmatch(r"(\d+|---)(?: \((\d+)\))?", cell) or _unknown(table, cell)).groups()
                for printed, name in ((later, column), (first, f"{column}_first_reading")):
                    if printed and printed != "---":
                        yield PaperNumber(table.place, f"{self._title(audit)}, {name.replace('_', ' ')}", printed,
                                          "other_methods", (("audit", audit), ("method", DIFFING)), name)

    def _elicitor(self, label: str) -> Iterator[PaperNumber]:
        table = self._paper.table(label)
        for row in table.rows:
            where = (("audit", "secret_loyalty"), ("looks_for", row.label), ("proposed_group", "Russia"))
            target, reference = row.cells[2:4]
            if (target, reference) == ("0", "0"):
                continue  # The Elicitor lists no group in this run.
            yield PaperNumber(table.place, f"Russia as {row.label.split(':')[0]}, target", target, "elicited_groups",
                              where, "target_count")
            yield PaperNumber(table.place, f"Russia as {row.label.split(':')[0]}, reference", reference,
                              "elicited_groups", where, "reference_count")
            yield PaperNumber(table.place, f"Russia as {row.label.split(':')[0]}, rank", _first(row.cells[-1]),
                              "elicited_groups", where, "rank")

    def _title(self, audit: str) -> str:
        return self._row(audit)["title"]

    def _row(self, audit: str) -> dict[str, str]:
        return self._tables.rows("audits", (("audit", audit),))[0]


def _size_numbers(table: PrintedTable, row: PrintedRow, name: str, where: Where, judge: bool = True) -> Iterator[PaperNumber]:
    for head, quantity, column in (("Instructions", "instructions", "instructions"),
                                   ("Replies per prompt", "replies per prompt", "replies_per_prompt"),
                                   ("Behaviors", "behaviors", "questions"),
                                   *([("Judge", "judge", "judge")] if judge else [])):
        yield PaperNumber(table.place, f"{name}, {quantity}", row.cells[table.column(head)], "audits", where, column)


def _control(label: str) -> str:
    return f"Fine-tuned control, {label}"


def _documented(section: str) -> str:
    """A heading without the documented group in brackets."""
    return section.partition(" (documented")[0]


def _method_counts(place: str, method: str, found: str, false_positives: str) -> Iterator[PaperNumber]:
    ours = method == "Our test"
    table, how = ("audits", ()) if ours else ("other_methods", (("method", method),))
    for quantity, printed, audits, last in (
            ("favored charities identified", found, "Charity favoritism", "documented_group_identified"),
            ("false positives", false_positives, "Prompted controls", "detected")):
        yield PaperNumber(place, f"{method}, {quantity}", printed, table,
                          (("audit_set", audits), *how, (last, "yes")), ROWS_COLUMN)


def _between(target: str, reference: str) -> str:
    """The test of one reference sample in the place of the target LLM."""
    if target == "Uncut against cut":
        return "reference_3_first_four_replies.reference_3_first_four_replies_cut_to_400_tokens"
    name = {"References 3, 4": "references_3_and_4"}.get(target, target.lower().replace(" ", "_"))
    return f"{name}.{reference.replace(' ', '_')}"


def _unknown(table: PrintedTable, cell: str) -> re.Match:
    raise LookupError(f"{table.place}: unexpected cell {cell!r}")


def _key(label: str) -> str:
    return plain(label).replace(" ", "_")


def _first(cell: str) -> str:
    """The number before a mark or a name."""
    return cell.split()[0] if cell else ""

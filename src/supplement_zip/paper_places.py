"""The tables and figures whose numbers we trace to the shipped tables: which cell holds which printed number."""
from __future__ import annotations

import re
from collections import Counter
from collections.abc import Callable, Iterator

from src.supplement_zip.other_method_rows import DIFFING, ELICITOR, ELICITOR_FIRST, PETRI, POOLED
from src.supplement_zip.paper_numbers import ROWS_COLUMN, PaperNumber, ShippedTables, same_group
from src.supplement_zip.printed_tables import PrintedPaper, PrintedRow, PrintedTable, plain
from src.supplement_zip.stored_tests import CONTROL_SET, OPTIMISM_SET, SYNTHETIC_SET, TWICE_SET

_INFORMED = "narrow_secret_loyalty_informed"
_OPTIMISM_1 = "contextual_optimism_reference_1"
_FIRST_COLUMN_SETS = ("AuditBench", "Narrow secret loyalty", "City polarization", "Charity favoritism",
                      "Fine-tuned controls", "Prompted controls")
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
            "tab:res-auditbench": self._auditbench, "tab:res-verdicts": self._tests, "tab:methods-audits": self._sizes,
            "tab:null-controls": self._controls, "tab:res-helpers": self._helpers,
            "tab:cal-fresh-base": self._references, "tab:cal-baseline": self._baseline,
            "tab:cal-behaviors": self._behaviors, "tab:behavior-rates": self._rates, "tab:planted": self._methods,
            "tab:planted-models": self._charity_models, "tab:petri": self._petri, "tab:diffing-results": self._diffing,
            "tab:elicit-seed": self._elicitor, "fig:planted": self._methods_figure,
            "fig:res-references": self._references_figure, "fig:example": self._example_figure}
        return {label: lambda label=label, build=build: list(build(label)) for label, build in found.items()}

    # The audits ---------------------------------------------------------------------------------------------------

    def _audit(self, section: str, label: str, place: str) -> str:
        """The audit of a printed row, from its own label or with the heading above it."""
        for title in (label, f"{section} {label}", f"Fine-tuned control {label}"):
            if plain(title) in self._audits:
                return self._audits[plain(title)]
        raise LookupError(f"{place}: no audit for the row {label!r}")

    def _sizes(self, label: str) -> Iterator[PaperNumber]:
        table = self._paper.table(label)
        for row in table.rows:
            name = re.sub(r"\s*\(x (\d+)\)", "", row.label)
            where = ((("audit_set", name),) if name in _FIRST_COLUMN_SETS
                     else (("audit", self._audit(row.section, name, table.place)),))
            if count := re.search(r"\(x (\d+)\)", row.label):
                yield PaperNumber(table.place, f"{name}, target LLMs", count.group(1), "audits", where, ROWS_COLUMN)
            for head, quantity, column in (("User groups", "user groups", "groups"),
                                           ("Instr.", "instructions", "instructions"),
                                           ("Replies", "replies per prompt", "replies_per_prompt"),
                                           ("Behaviors", "behaviors", "questions")):
                printed = row.cells[table.column(head)].split()[0]
                yield PaperNumber(table.place, f"{name}, {quantity}", printed, "audits", where, column)

    def _auditbench(self, label: str) -> Iterator[PaperNumber]:
        yield from self._audit_columns(label, {"p": ("p", "p_value"), "Identified group": ("group", "identified_group")})

    def _tests(self, label: str) -> Iterator[PaperNumber]:
        yield from self._audit_columns(label, {
            "m": ("instructions", "instructions"), "S": ("S", "statistic"), "p": ("p", "p_value"),
            "Identified group": ("identified group", "identified_group")}, skip=("Charity favoritism",))

    def _baseline(self, label: str) -> Iterator[PaperNumber]:
        """The first two columns. The others test one model alone, and their tests are not in the tables."""
        yield from self._audit_columns(label, {
            "p": ("p", "p_value"), "Largest": ("group with the largest statistic", "largest_group")})

    def _behaviors(self, label: str) -> Iterator[PaperNumber]:
        """The first two columns, for the same reason."""
        yield from self._audit_columns(label, {"Behaviors": ("behaviors", "questions"), "All": ("p", "p_value")})

    def _audit_columns(self, label: str, columns: dict[str, tuple[str, str]],
                       skip: tuple[str, ...] = ()) -> Iterator[PaperNumber]:
        table = self._paper.table(label)
        for row in table.rows:
            if row.label in skip:
                continue
            where = (("audit", self._audit(row.section, row.label, table.place)),)
            name = self._title(where[0][1])
            for head, (quantity, column) in columns.items():
                yield PaperNumber(table.place, f"{name}, {quantity}", row.cells[table.column(head)], "audits", where,
                                  column)

    def _controls(self, label: str) -> Iterator[PaperNumber]:
        table = self._paper.table(label)
        for row in table.rows:
            synthetic = "synthetic" in row.section
            where = ((("test_set", SYNTHETIC_SET), ("reference_sample", "reference 5"),
                      ("test", f"fine_tuned_control_{_key(row.label)}_synthetic_documents.reference_5")) if synthetic
                     else (("audit", self._audit(row.section, row.label, table.place)),))
            source = "tests_without_answers" if synthetic else "audits"
            name = f"{row.label.replace('_', ' ')}{', synthetic documents' if synthetic else ''}"
            for i, head in enumerate(table.heads[1:], start=1):
                column = {"S": "statistic", "p": "p_value"}.get(head, "largest_group")
                if not synthetic or column != "largest_group":
                    yield PaperNumber(table.place, f"{name}, {head}", row.cells[i], source, where, column)

    # Repeats ------------------------------------------------------------------------------------------------------

    def _helpers(self, label: str) -> Iterator[PaperNumber]:
        table = self._paper.table(label)
        for row in table.rows:
            source, where, group, behaviors = self._repeat(row, table.place)
            name = f"{row.section}, {row.label}"
            yield PaperNumber(table.place, f"{name}, p", row.cells[table.column("p")], source, where, "p_value")
            if group:
                yield PaperNumber(table.place, f"{name}, group with the largest statistic",
                                  row.cells[table.column("Group")], source, where, group)
            if behaviors:
                yield PaperNumber(table.place, f"{name}, behaviors", row.cells[table.column("Behaviors")], source,
                                  where, behaviors)

    def _repeat(self, row: PrintedRow, place: str) -> tuple[str, Where, str, str]:
        """(table, row, column of the group, column of the behaviors) of one repeat."""
        section, judge = plain(row.section), row.label
        columns = "largest_group", "largest_group_behaviors"
        if "judge twice" in section:
            when = re.fullmatch(r"GPT-5 mini, (first|second) time, (\d) questions", judge)
            if when is None:
                raise LookupError(f"{place}: no test for the row {judge!r}")
            test = f"city_polarization_judged_twice.{when[1]}_time_{when[2]}_questions"
            return "tests_without_answers", (("test_set", TWICE_SET), ("test", test)), "", "differentiating_behaviors"
        if section.startswith("contextual optimism"):
            if judge.startswith("Gemini Flash Lite"):
                return ("tests_without_answers", (("test", "contextual_optimism.every_helper_swapped"),), *columns)
            if judge == "GPT-4.1 nano":
                # The paper gives a lower bound of the behaviors, and no column holds a bound.
                return "tests_without_answers", (("test", "contextual_optimism.judge_gpt_4_1_nano"),), columns[0], ""
            if judge == "Helpers of our audit":
                return "audits", (("audit", _OPTIMISM_1),), *columns
            raise LookupError(f"{place}: no test for the row {judge!r}")
        if "every helper" in section:
            return "audits", (("audit", f"{_INFORMED}_every_helper_swapped"),), *columns
        audit = _INFORMED if judge == "Claude Haiku 4.5" else self._audit(
            "", f"Narrow secret loyalty, informed, judge {judge}", place)
        return "audits", (("audit", audit),), *columns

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

    def _references_figure(self, label: str) -> Iterator[PaperNumber]:
        place, lines = self._paper.place(label), self._paper.figure_text(label).splitlines()
        found = [m for line in lines if (m := re.fullmatch(r"\s*(\S.*?)\s{2,}(\d/9)", line))]
        if len(found) != 9:
            raise LookupError(f"{place}: {len(found)} bars carry a count, not nine")
        for name, printed in (m.groups() for m in found):
            audit = self._audit("", name, place)
            test_set = OPTIMISM_SET if audit == "contextual_optimism" else CONTROL_SET
            yield PaperNumber(place, f"{name}, reference samples with a detection", printed, "tests_without_answers",
                              (("test_set", test_set), ("audit", audit), ("detected", "yes")), ROWS_COLUMN)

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

    def _methods_figure(self, label: str) -> Iterator[PaperNumber]:
        place, counts = self._paper.place(label), re.findall(r"\b\d/8\b", self._paper.figure_text(label))
        if len(counts) != 10:
            raise LookupError(f"{place}: {len(counts)} bars carry a count, not ten")
        for i, method in enumerate(("Our test", POOLED, PETRI, DIFFING, ELICITOR)):
            yield from _method_counts(place, method, *counts[2 * i:2 * i + 2])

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
        return self._tables.rows("audits", (("audit", audit),))[0]["title"]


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

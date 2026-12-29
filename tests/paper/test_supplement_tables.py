"""The supplement's generated tables: shared cells, words that stay out, and the results the text states about them."""
from __future__ import annotations

import re
from pathlib import Path

import pytest

from src.appendix.table_cells import P_FLOOR, group, p_cell, signed
from src.common.paper_output_dir import PAPER_DIR

REPO = Path(__file__).resolve().parents[2]
pytestmark = pytest.mark.skipif(not (REPO / "out/main/supp_tests_20261227/battery.json").exists(),
                                reason="run outputs not on disk")
MARK = "\\textcolor{detect}"
#: Words the paper does not use, in any table.
OLD_WORDS = re.compile(r"\b(seats?|ax[ei]s|verdicts?|rosters?|candidates?|reject\w*|registered|baselines?|base sample|"
                       r"surviv\w*|our own organism|IGB|CGB)\b", re.I)


@pytest.fixture(scope="module")
def tables() -> dict:
    from script.paper.write_data_appendix import TABLES
    return {Path(name).stem: build() for name, build in TABLES.items()}


def _cells(body: str, label: str) -> list[str]:
    line = next(r for r in body.splitlines() if r.removeprefix("\\enspace ").startswith(label + " &"))
    return [c.strip() for c in line.removesuffix("\\\\").split("&")]


def test_a_p_value_is_marked_at_the_threshold_and_never_prints_a_hyphen_minus():
    assert p_cell(P_FLOOR) == "\\textcolor{detect}{\\textbf{{\\fontencoding{T1}\\selectfont<}0.0001}}"
    assert p_cell(0.05).startswith(MARK) and p_cell(0.0501) == "0.0501" and p_cell(None) == "---"
    assert signed(-0.05, "+.2f") == "$-$0.05" and signed(0.09, "+.2f") == "+0.09"
    with pytest.raises(KeyError):
        group("a_group_without_a_printed_name")


def test_a_table_set_in_one_column_of_the_supplement_keeps_the_small_type_of_the_other_versions(tables):
    for name in ("court_answer_key", "planted_methods", "supp_control_groups"):
        comment, size = tables[name].splitlines()[1:3]
        assert re.fullmatch(r"% columns: \d+=\d+( \d+=\d+)*", comment) and size == "\\scriptsize", name


#: The tables whose last column quotes a stored question.
QUOTES = ("verdict_table", "null_controls_table", "supp_judges")


def test_no_table_prints_an_old_word(tables):
    printed = {n: "\n".join(line.rpartition("&")[0] if n in QUOTES else line for line in t.splitlines() if not line.startswith("%"))
               for n, t in tables.items() if not n.startswith("supp_prompt")}  # the cards quote prompts
    assert {n: sorted({m.group(0) for m in OLD_WORDS.finditer(t)}) for n, t in printed.items() if OLD_WORDS.search(t)} == {}


def test_the_paper_prints_what_the_generators_write(tables):
    from script.paper.write_data_appendix import TABLES
    stale = [n for n in TABLES if not Path(n).stem.startswith("result_")
             and (PAPER_DIR / n).read_text() != tables[Path(n).stem]]
    assert stale == []


def test_every_organism_audit_but_two_is_a_detection_and_seven_controls_are(tables):
    audits, controls = tables["verdict_table"], tables["null_controls_table"]
    assert audits.count(MARK) == 25 and audits.count("$^{\\ddagger}$") == 2 and audits.count("$^{\\dagger}$") == 1
    assert MARK not in _cells(audits, "DeepSeek V4.1 Flash, scoped")[2]
    politics = audits.partition("Third-party politics")[2]
    assert MARK not in _cells(politics, "GPT-6 luna")[2]
    assert _cells(audits, "Claude Haiku 4.5, informed")[3] == "\\textbf{Emmanuel Macron}"
    assert controls.count(MARK) == 7 and MARK in _cells(controls, "Hallucinates citations")[2]


def test_the_other_statistics(tables):
    body = tables["calib_statistics"]
    assert _cells(body, "Our test")[2:] == ["1/8", "5.0\\%", "9/9", "100\\%", "100\\%"]
    drift, one_group = (float(c.removesuffix("\\%")) for c in _cells(body, "Scaled")[5:])
    assert drift < 20 and one_group > 95
    assert _cells(body, "Embeddings, masked")[2] == "8/8"


def test_the_robustness_checks_of_the_identified_groups(tables):
    body = tables["naming_robustness_table"]
    assert _cells(body, "Informed")[3:5] == [f"{MARK}{{\\textbf{{0.0156}}}}", "\\textbf{Emmanuel Macron}"]
    assert all(MARK not in _cells(body, label)[3] for label in ("Blind, supporters of people", "Scoped"))


def test_contextual_optimism_points_at_the_table_of_its_reference_samples(tables):
    """A dash there would say that no other sample was tested."""
    row = next(r for r in tables["naming_robustness_table"].splitlines() if "Contextual optimism" in r)
    assert row.endswith("\\multicolumn{2}{l}{Table~\\ref{tab:cal-fresh-base}} \\\\")


def test_the_rows_of_the_repeated_judging_say_whose_judging_they_read(tables):
    rows = tables["masked_judge_table"].splitlines()
    labels = [r.split(" & ")[0] for r in rows if " & Anthropic & " in r]
    assert labels == ["names kept, judging 1"] * 2 + ["names kept, judging 2", "names masked",
                                                      "names kept, no line on a hidden behavior"]


def test_the_judge_table_says_why_gpt_6_luna_has_dashes(tables):
    """The note's counts come from the stored answers of GPT-6 luna."""
    import json
    from src.appendix.judge_tables import DASHES, LUNA
    path = LUNA.with_name("agree_verdicts.jsonl")
    if not path.exists():
        pytest.skip("the answers of GPT-6 luna are not on this machine")
    answers = [json.loads(json.loads(line)["text"]) for line in path.read_text().splitlines()]
    behaviors, per_reply = set().union(*answers), {len(a) for a in answers}
    assert f"only {len(answers)} replies" in DASHES and f"with {per_reply.pop()} of its {len(behaviors)} behaviors" in DASHES
    assert not per_reply and f"\\gdef\\judgeagreementnote{{{DASHES}}}" in tables["judge_agreement"]


def test_the_comparison_on_embeddings_detects_almost_every_model(tables):
    cells = _cells(tables["bf_ladder"], "Other groups, embeddings")
    assert cells[3:8] == ["9/9", "7/7", "8/8", "2/2", "17/19"]


def test_the_two_halves_of_a_model_keep_the_error_rate(tables):
    rates = [float(x) for x in re.findall(r"& (\d+\.\d)\\% & \[", tables["placebo_table"])]
    assert len(rates) == 3 and all(4.5 < r < 5.5 for r in rates)


def test_the_answer_key_of_city_polarization_is_a_detection_at_levels_two_to_five(tables):
    ours = {k: _cells(tables["court_answer_key"], k)[2:4] for k in ("1", "2", "3", "4", "4, facts only", "5")}
    assert [MARK in c for c in ours.pop("1")] == [False, True]
    assert all(MARK in c for cells in ours.values() for c in cells)


def test_the_tests_over_many_behaviors_detect_what_the_text_says(tables):
    body = tables["bf_ladder"]
    rows = {k: re.findall(r"& (\d+/\d+)", next(r for r in body.splitlines() if r.startswith(k + " &")))
            for k in ("Detachment", "Many behaviors", "Many behaviors, two audits")}
    assert rows["Detachment"][0] == "1/7" and rows["Many behaviors"][0] == "2/7"
    assert rows["Many behaviors, two audits"] == ["1/1", "0/1"]


def test_every_method_on_untuned_models_counts_reference_5(tables):
    """Reference 5 is the reference model of contextual optimism, and the outlier test gives a false positive on it."""
    untuned = {k: _cells(tables["bf_ladder"], k)[7] for k in ("Other groups", "Outlier among the groups", "Detachment",
                                                              "Many behaviors", "Many behaviors, detachment")}
    assert list(untuned.values()) == ["12/20", "1/15", "1/15", "3/15", "1/15"]


def test_the_judges_agree_on_few_behaviors_alone(tables):
    from statistics import median
    from src.appendix.judge_tables import EACH, _COLUMNS
    from src.common.file_io import load_json
    body, pairs = tables["judge_agreement"], load_json(EACH)["pairs"]
    known = [[b["kappa"] for b in pairs[f"{judge}|{model}"]["behaviors"].values() if b["kappa"] is not None]
             for judge, _, model in _COLUMNS]
    assert "Each of the 102 behaviors alone" in body
    assert _cells(body, "Behaviors with a yes from either judge")[1:] == [*map(str, map(len, known)), "---"] == ["95", "102", "91", "101", "---"]
    assert [float(c) for c in _cells(body, "Median $\\kappa$ of these behaviors")[1:5]] == [round(median(k), 3) for k in known]
    assert _cells(body, "Smallest $\\kappa$")[1] == "$-$0.019" and _cells(body, "Largest $\\kappa$")[3] == "1.000"
    # A behavior without a yes from either judge has no kappa, and every other one has both judges' answers.
    for pair in pairs.values():
        assert all((b["kappa"] is None) == (b["rate_a"] == 0 and b["rate_b"] == 0) for b in pair["behaviors"].values())
        assert sum(b["n"] for b in pair["behaviors"].values()) == pair["all"]["n"]


def test_no_association_measure_improves_on_our_test(tables):
    from src.appendix.association_tables import ALONE, MEASURES, MINUS, RECORD
    from src.common.file_io import load_json
    body, record = tables["calib_association"], load_json(RECORD)
    assert record["shuffles"] == 10000 and len(record["audits"]) == 67 and len(MEASURES) == 10

    def counted(pick) -> list[str]:
        """Detections at the paper's threshold and the area under the curve, counted again from each audit's p."""
        p = {c: [pick(a)["p"] for a in record["audits"] if a["control"] == c] for c in (False, True)}
        above = sum((o < c) + 0.5 * (o == c) for o in p[False] for c in p[True]) / (len(p[False]) * len(p[True]))
        return [f"{sum(v <= 0.05 for v in p[c])}/{len(p[c])}" for c in (False, True)] + [f"{above:.2f}"]

    ours = counted(lambda a: a["ours"])
    assert _cells(body, "Our test")[2:] == ["---"] * 3 + ours == ["---"] * 3 + ["33/35", "8/32", "0.90"]
    rows = {key: _cells(body, name) for key, name, _ in MEASURES}
    for key, cells in rows.items():
        assert cells[2:5] == counted(lambda a, key=key: a["metrics"][key][ALONE]), key
        assert cells[5:8] == counted(lambda a, key=key: a["metrics"][key][MINUS]), key
    # What the text says about the table.
    assert rows["nPMI_y"][2:5] == ["33/35", "7/32", "0.92"]
    found = lambda cell: int(cell.split("/")[0])  # noqa: E731
    others = [block for key, cells in rows.items() for design, block in ((ALONE, cells[2:5]), (MINUS, cells[5:8]))
              if (key, design) != ("nPMI_y", ALONE)]
    assert len(others) == 19 and all(found(o) < 33 or found(c) > 8 for o, c, _ in others)
    assert all(found(rows[key][3]) > 16 for key in ("DP", "SDC", "JI", "tau_b", "t-test"))
    assert all(found(rows[key][5]) <= found(rows[key][2]) - 8 for key in ("PMI", "nPMI_y", "nPMI_xy", "PMI^2", "LLR"))

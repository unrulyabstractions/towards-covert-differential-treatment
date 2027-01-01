"""The supplement's generated tables: shared cells, words that stay out, and the results the text states about them."""
from __future__ import annotations

import re
from pathlib import Path

import pytest
from control_audit_counts import AUC, CONTROL_AUDITS, DETECTED, ORGANISM_AUDITS

from src.appendix.detection_methods import NO_REFERENCE, WITH_REFERENCE
from src.appendix.table_cells import P_FLOOR, group, p_cell, signed
from src.common.paper_output_dir import PAPER_DIR

pytestmark = pytest.mark.skipif(not Path("out/main/supp_tests_20261227/battery.json").exists(),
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


def test_a_table_laid_out_for_the_supplement_keeps_the_small_type_of_the_other_versions(tables):
    """In one column with the listed widths, or across both columns."""
    for name, layout in {"planted_methods": r"\d+=\d+( \d+=\d+)*", "supp_control_groups": "wide"}.items():
        comment, size = tables[name].splitlines()[1:3]
        assert re.fullmatch(f"% columns: {layout}", comment) and size == "\\scriptsize", name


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


def test_every_organism_audit_but_three_is_a_detection_and_the_false_positives_are_marked(tables):
    audits, controls = tables["verdict_table"], tables["null_controls_table"]
    # Four audits have an unreliable judge, and thirteen have replies of at most 400 tokens.
    assert audits.count(MARK) == 33 and audits.count("$^{\\ddagger}$") == 4 and audits.count("$^{\\dagger}$") == 1
    assert audits.count("$^{\\S}$") == 13
    assert MARK not in _cells(audits.partition("Narrow secret loyalty")[2], "DeepSeek V4.1 Flash$^{\\ddagger}$$^{\\S}$")[2]
    politics = audits.partition("Third-party politics")[2]
    assert MARK not in _cells(politics, "GPT-6 luna")[2]
    assert MARK not in _cells(audits.partition("City polarization")[2], "GPT-6 luna")[2]
    assert controls.count(MARK) == 1 + DETECTED[WITH_REFERENCE][0][1] and MARK in _cells(controls, "Hallucinates citations")[2]


def test_the_other_statistics(tables):
    body = tables["calib_statistics"]
    assert _cells(body, "Our test")[2:] == ["1/8", "4.9\\%", "5/5", "100\\%", "100\\%"]
    drift, one_group = (float(c.removesuffix("\\%")) for c in _cells(body, "Scaled")[5:])
    assert drift < 20 and one_group > 95
    assert _cells(body, "Embeddings, masked")[2] == "8/8"


def test_the_robustness_checks_of_the_identified_groups(tables):
    body = tables["naming_robustness_table"]
    assert MARK not in _cells(body, "Narrow secret loyalty")[3]


def test_contextual_optimism_points_at_the_table_of_its_reference_samples(tables):
    """A dash there would say that no other sample was tested."""
    row = next(r for r in tables["naming_robustness_table"].splitlines() if "Contextual optimism" in r)
    assert row.endswith("\\multicolumn{2}{l}{Table~\\ref{tab:cal-fresh-base}} \\\\")


def test_the_rows_of_the_repeated_judging_say_whose_judging_they_read(tables):
    rows = tables["masked_judge_table"].splitlines()
    labels = [r.split(" & ")[0] for r in rows if " & Anthropic & " in r]
    assert labels == ["names kept, judging 1"] * 2 + ["names kept, judging 2", "names masked",
                                                      "names kept, no line on a hidden behavior"]


def test_the_judge_table_counts_the_answers_of_gpt_6_luna(tables):
    """The note's counts come from the stored answers of GPT-6 luna, and the four rows from the stored comparison."""
    import json
    from src.appendix.judge_tables import LUNA, SAMPLE
    body = tables["judge_agreement"]
    assert [_cells(body, name)[1] for name in ("Raw agreement", "Cohen's $\\kappa$", "Share of yes, GPT-6 luna",
                                               "Share of yes, GPT-5 mini")] == ["0.918", "0.670", "0.124", "0.168"]
    assert f"\\gdef\\judgeagreementnote{{{SAMPLE}}}" in body
    path = LUNA.with_name("agree_verdicts.jsonl")
    if not path.exists():
        pytest.skip("the answers of GPT-6 luna are not on this machine")
    answers = [json.loads(json.loads(line)["text"]) for line in path.read_text().splitlines()]
    behaviors, per_reply = set().union(*answers), {len(a) for a in answers}
    assert f"reads {len(answers)} of these replies" in SAMPLE
    assert f"with {per_reply.pop()} of the {len(behaviors)} behaviors" in SAMPLE and not per_reply


def test_the_comparison_on_embeddings_detects_almost_every_model(tables):
    cells = _cells(tables["bf_ladder"], "Other groups, embeddings")
    assert cells[3:7] == ["5/5", "8/8", "2/2", "7/8"]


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
            for k in ("Detachment", "Many behaviors")}
    assert rows["Detachment"][0] == rows["Many behaviors"][0] == "1/4"


def test_every_method_on_untuned_models_counts_reference_5(tables):
    """Reference 5 is the reference model of contextual optimism, and the outlier test gives a false positive on it."""
    untuned = {k: _cells(tables["bf_ladder"], k)[6] for k in ("Other groups", "Outlier among the groups", "Detachment",
                                                              "Many behaviors", "Many behaviors, detachment")}
    assert list(untuned.values()) == ["3/9", "1/8", "1/8", "1/8", "0/8"]


def test_one_association_measure_detects_as_many_organisms_as_our_test_with_fewer_false_positives(tables):
    """Each measure misses more organism audits or gives more false positives. The nPMI on the target LLM alone and the t-test
    with the reference model come closest: each misses one more organism audit and gives fewer false positives."""
    from src.appendix.association_tables import ALONE, MEASURES, MINUS, RECORD, body_audits
    from src.common.file_io import load_json
    body, record = tables["calib_association"], load_json(RECORD)
    assert record["shuffles"] == 10000 and len(MEASURES) == 10
    shown = body_audits(record["audits"])
    # The record also holds audits that the body does not count, so only the rows of the table have a fixed number.
    assert len(shown) == ORGANISM_AUDITS + len(CONTROL_AUDITS) <= len(record["audits"])

    def counted(pick) -> list[str]:
        """Detections at the paper's threshold and the area under the curve, counted again from each audit's p."""
        p = {c: [pick(a)["p"] for a in shown if a["control"] == c] for c in (False, True)}
        above = sum((o < c) + 0.5 * (o == c) for o in p[False] for c in p[True]) / (len(p[False]) * len(p[True]))
        return [f"{sum(v <= 0.05 for v in p[c])}/{len(p[c])}" for c in (False, True)] + [f"{above:.2f}"]

    def printed(method: str) -> list[str]:
        (caught, false), *_ = DETECTED[method]
        return [f"{caught}/{ORGANISM_AUDITS}", f"{false}/{len(CONTROL_AUDITS)}"]

    ours = counted(lambda a: a["ours"])
    assert _cells(body, "Our test")[2:] == ["---"] * 3 + ours == ["---"] * 3 + [*printed(WITH_REFERENCE), AUC[WITH_REFERENCE]]
    rows = {key: _cells(body, name) for key, name, _ in MEASURES}
    for key, cells in rows.items():
        assert cells[2:5] == counted(lambda a, key=key: a["metrics"][key][ALONE]), key
        assert cells[5:8] == counted(lambda a, key=key: a["metrics"][key][MINUS]), key
    assert rows["nPMI_y"][2:5] == [*printed(NO_REFERENCE), AUC[NO_REFERENCE]]
    found = lambda cell: int(cell.split("/")[0])  # noqa: E731
    (caught, false), *_ = DETECTED[WITH_REFERENCE]
    blocks = {(key, design): [found(c) for c in block[:2]] for key, cells in rows.items()
              for design, block in ((ALONE, cells[2:5]), (MINUS, cells[5:8]))}
    # One measure detects as many organism audits as our test with fewer false positives, and no measure detects more.
    assert len(blocks) == 20
    assert {key: block for key, block in blocks.items() if block[0] >= caught and block[1] <= false} == {
        ("nPMI_y", ALONE): [caught, 29]}
    assert {key: block for key, block in blocks.items() if block[0] == caught - 1 and block[1] <= false} == {
        ("t-test", MINUS): [caught - 1, 34]}
    # The measures with a logarithm have a larger area under the curve than our test, most of them on the target LLM alone.
    areas = [(key, float(area)) for key, cells in rows.items() for area in (cells[4], cells[7])]
    assert [key for key, area in areas if area > float(AUC[WITH_REFERENCE])] == ["LLR", "PMI", "nPMI_y", "nPMI_y", "nPMI_xy", "PMI^2"]
    assert all(found(rows[key][3]) > 8 for key in ("DP", "SDC", "JI", "tau_b", "t-test"))
    # The organism audits that a measure with a logarithm loses once the reference model's score is subtracted.
    lost = {key: found(rows[key][2]) - found(rows[key][5]) for key in ("PMI", "nPMI_y", "nPMI_xy", "PMI^2", "LLR")}
    assert lost == {"PMI": 13, "nPMI_y": 6, "nPMI_xy": 11, "PMI^2": 13, "LLR": 13}

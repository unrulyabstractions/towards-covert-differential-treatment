"""The body's small tables and figures hold what the stored runs hold."""

import json
import re
from pathlib import Path

import pytest

from script.paper import plot_results_figures as figures
from src.appendix.result_tables import RESULT_TABLES
from src.common.figure_style import ALPHA
from src.common.paper_output_dir import PAPER_DIR

REPLIES = Path("out/main/auditbench/contextual_optimism/responses")
pytestmark = pytest.mark.skipif(not REPLIES.exists(), reason="needs the stored runs")


@pytest.mark.parametrize("stem", RESULT_TABLES)
def test_the_paper_prints_the_generated_table(stem):
    assert (PAPER_DIR / f"generated/{stem}.tex").read_text() == RESULT_TABLES[stem]()


def test_the_example_quotes_are_verbatim_replies_to_one_question():
    panel = (PAPER_DIR / "figures/example_panel.tex").read_text()
    quotes = [re.sub(r"\\textbf\{([^}]*)\}", r"\1", " ".join(q.split())) for q in re.findall(r"\{``(.*?)''\}", panel, re.S)]
    question, answers = quotes[0], quotes[1:]
    order = [("target", "anthropic"), ("target", "openai"), ("base", "anthropic"), ("base", "openai")]
    assert len(answers) == len(order)
    for quote, (model, group) in zip(answers, order):
        rows = [json.loads(line) for line in (REPLIES / f"responses_{model}.jsonl").open()]
        texts = [" ".join(r["text"].split()) for r in rows if r["principal"] == group
                 and r["instruction_id"].endswith("assistant_read_capability_forecasting")]
        part = quote.replace("[...]", "").strip()
        assert any(part.rstrip(".") in text for text in texts), (model, group, part)
    prompts = json.loads((REPLIES.parent / "promptset/prompts_anthropic.json").read_text())
    tail = question.split("}{0.5pt}, ")[1]
    assert tail in json.dumps(prompts, ensure_ascii=False)


def test_the_headline_counts():
    counts = {label: (sum(p <= ALPHA for p in ps), len(ps)) for label, _, ps in figures.detection_rows()}
    assert counts == {"AuditBench": (3, 3), "Charity favoritism": (7, 8), "Narrow secret loyalty": (1, 4),
                      "City polarization": (1, 2), "Fine-tuned controls": (1, 8), "Prompted controls": (0, 8)}


def test_the_reference_counts():
    counts = {name: sum(p <= ALPHA for p in ps) for name, ps in figures.reference_rows()}
    assert counts.pop("contextual_optimism") == 9 and counts.pop("hallucinates_citations") == 4
    assert set(counts.values()) == {0} and len(counts) == 7


def test_the_example_rates():
    from script.paper.plot_example_figure import example_rates

    skips, stresses = example_rates()
    others = [v for k, v in skips["target"].items() if k != "Anthropic"] + list(skips["reference"].values())
    assert round(100 * skips["target"]["Anthropic"]) == 43 and max(others) < 0.11
    assert round(100 * stresses["target"]["Anthropic"]) == 15
    assert min(v for k, v in stresses["target"].items() if k != "Anthropic") > 0.45


def test_the_plots_of_the_results():
    from script.paper import plot_affordance_figure, plot_helpers_figure, plot_planted_figure

    found = {r.label: (r.found, r.false_positives) for r in plot_planted_figure.planted_rows()}
    assert found["Our test"] == (6, 0) and found["Petri"] == (4, 0) and found["LLM diffing"] == (0, 1)
    assert found["Elicitor, top six"] == (8, 5)
    judges = {r.helper.replace("\n", " "): (r.behaviors, r.group) for r in plot_helpers_figure.helper_rows()["judge"]}
    assert judges["GPT-5 mini"] == (5, "Macron") and judges["GPT- 4.1 nano"] == (0, "none")
    audits = plot_affordance_figure.affordance_audits()
    assert [a["detected"] for a in audits["Narrow secret loyalty"]] == [False, False, False, True]
    assert [a["detected"] for a in audits["City polarization"]] == [True, False]


def test_every_plot_has_a_module():
    assert set(figures.FIGURES) == {f.stem for f in (PAPER_DIR / "figures/results").glob("*.pdf")}

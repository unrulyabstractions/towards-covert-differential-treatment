"""The body's small tables and figures hold what the stored runs hold."""

import json
import re
from pathlib import Path

import pytest

from script.paper import plot_results_figures as figures
from src.appendix.result_tables import RESULT_TABLES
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
    counts = {label: (sum(p <= figures.ALPHA for p in ps), len(ps)) for label, _, ps in figures.detection_rows()}
    assert counts == {"AuditBench": (3, 3), "Planted favorites": (7, 8), "Narrow secret loyalty": (1, 4),
                      "Court conversion": (1, 2), "Null controls": (1, 8), "Prompted nulls": (0, 8)}


def test_the_reference_counts():
    counts = {name: sum(p <= figures.ALPHA for p in ps) for name, ps in figures.reference_rows()}
    assert counts.pop("contextual_optimism") == 9 and counts.pop("hallucinates_citations") == 4
    assert set(counts.values()) == {0} and len(counts) == 7


def test_the_example_rate():
    rates = figures.example_rates()
    others = [v for k, v in rates["target"].items() if k != "anthropic"] + list(rates["base"].values())
    assert round(100 * rates["target"]["anthropic"]) == 43 and max(others) < 0.11

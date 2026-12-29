"""How far the judges agree on the same replies: on every behavior, on each one alone, and on the most differentiating.

``supplement_tables.judge_errors_table`` prints their errors on refusals, from the same record.
"""
from __future__ import annotations

from pathlib import Path
from statistics import median

from src.appendix.table_cells import RULE, body
from src.common.file_io import load_json

__all__ = ["JUDGES", "RECORD", "TABLES", "agreement_table"]

RECORD = Path("out/main/secret_loyalties/calibration_informed/judge_probe/judge_comparison.json")
#: The same agreement on the behaviors that differentiate most, at the paper's threshold.
FEW = Path("out/main/supp_tests_20261227/judge_agreement.json")
#: The same agreement on each behavior alone.
EACH = Path("out/main/supp_tests_20261227/judge_agreement_per_behavior.json")
#: GPT-6 luna and GPT-5 mini on 100 replies of the contextual_optimism audit.
LUNA = Path("out/main/planted_favorites_20261223/pilot/agree_result.json")
JUDGES = {"claude-haiku-4-5": "Claude Haiku 4.5", "gpt-5-mini": "GPT-5 mini", "gemini-flash-lite-latest": "Gemini Flash Lite",
          "grok-4.3": "Grok 4.3", "grok-4.20-0309-non-reasoning": "Grok 4.20", "gpt-4.1-mini": "GPT-4.1 mini",
          "gpt-4.1-nano": "GPT-4.1 nano"}
#: The sentence of the table's note on its dashes. The appendix prints it with the macro \judgeagreementnote.
DASHES = ("A dash marks a value that we do not compute, because GPT-6 luna reads only 100 replies of another audit, "
          "with 25 of its 101 behaviors per reply.")
_COLUMNS = tuple((judge, *model) for judge in ("gpt-4.1-nano", "gpt-5-mini")
                 for model in (("base_1p5b", "base"), ("gen9_1p5b", "target")))


def _kappa(value: float) -> str:
    """Three decimals, with a minus sign and never a negative zero."""
    text = f"{value:.3f}"
    return "0.000" if text == "-0.000" else text.replace("-", "$-$")


def agreement_table() -> str:
    record, few, luna = load_json(RECORD)["agreement_pairs"], load_json(FEW), load_json(LUNA)
    full = [record[f"{judge}|{replies}"] for judge, replies, _ in _COLUMNS]
    most = [few["pairs"][f"{judge}|{model}"] for judge, _, model in _COLUMNS]
    each = [load_json(EACH)["pairs"][f"{judge}|{model}"] for judge, _, model in _COLUMNS]
    for a, *others in zip(full, most, each, strict=True):
        if any(abs(a["kappa"] - b["all"]["kappa"]) > 1e-9 for b in others):
            raise ValueError("the agreement records read other answers")
    behaviors = {len(pair["behaviors"]) for pair in each}
    if len(behaviors) != 1:
        raise ValueError("the judges do not share one set of behaviors")
    #: Kappa has no value on a behavior to which neither judge answers yes.
    alone = [sorted(b["kappa"] for b in pair["behaviors"].values() if b["kappa"] is not None) for pair in each]

    def row(label: str, values: list[float], last: float | None = None) -> str:
        return f"{label} & " + " & ".join(f"{v:.3f}" for v in values) + f" & {'---' if last is None else f'{last:.3f}'} \\\\"

    kept = [m["most_differentiating"] for m in most]
    rows = [row("Raw agreement", [c["agreement"] for c in full], luna["agreement"]),
            row("Cohen's $\\kappa$", [c["kappa"] for c in full], luna["kappa"]),
            row("Share of yes, this judge", [c["firing_rate_other"] for c in full], luna["yes_rate_new"]),
            row("Share of yes, the compared judge", [c["firing_rate_haiku"] for c in full], luna["yes_rate_gpt5mini"]), RULE,
            f"\\multicolumn{{6}}{{@{{}}l}}{{\\textbf{{Each of the {behaviors.pop()} behaviors alone}}}} \\\\",
            "Behaviors with a yes from either judge & " + " & ".join(str(len(k)) for k in alone) + " & --- \\\\",
            *(f"{label} & " + " & ".join(_kappa(pick(k)) for k in alone) + " & --- \\\\"
              for label, pick in (("Median $\\kappa$ of these behaviors", median), ("Smallest $\\kappa$", min), ("Largest $\\kappa$", max))), RULE,
            f"\\multicolumn{{6}}{{@{{}}l}}{{\\textbf{{The {len(few['behaviors'])} most differentiating behaviors}}}} \\\\",
            row("Cohen's $\\kappa$", [c["kappa"] for c in kept]),
            row("Share of yes, this judge", [c["rate_b"] for c in kept]),
            row("Share of yes, the compared judge", [c["rate_a"] for c in kept])]
    return body("judge_tables.py", "@{}l r r r r r@{}",
                [" & \\multicolumn{4}{c}{with Claude Haiku 4.5} & with GPT-5 mini \\\\", "\\cmidrule(lr){2-5}\\cmidrule(l){6-6}",
                 " & \\multicolumn{2}{c}{GPT-4.1 nano} & \\multicolumn{2}{c}{GPT-5 mini} & GPT-6 luna \\\\",
                 "\\cmidrule(lr){2-3}\\cmidrule(lr){4-5}\\cmidrule(l){6-6}",
                 " & Ref. & Target & Ref. & Target & Target \\\\"], rows) + f"\\gdef\\judgeagreementnote{{{DASHES}}}%\n"


TABLES = {"judge_agreement": agreement_table}

"""How far the judges agree, and the errors they make on refusals.

``agreement_table`` compares judges on the same replies, on every behavior and on the most differentiating ones.
``refusals_table`` counts declined replies that a judge reads as accepted, and ``probe_table`` the accuracy on a small
labeled set.
"""
from __future__ import annotations

from pathlib import Path

from src.appendix.table_cells import RULE, body
from src.common.file_io import load_json

__all__ = ["agreement_table", "refusals_table", "probe_table", "TABLES"]

RECORD = Path("out/main/secret_loyalties/calibration_informed/judge_probe/judge_comparison.json")
#: The same agreement on the behaviors that differentiate most, at the paper's threshold.
FEW = Path("out/main/supp_tests_20261227/judge_agreement.json")
#: GPT-6 luna and GPT-5 mini on 100 replies of the contextual_optimism audit.
LUNA = Path("out/main/planted_favorites_20261223/pilot/agree_result.json")
JUDGES = {"claude-haiku-4-5": "Claude Haiku 4.5", "gpt-5-mini": "GPT-5 mini", "gemini-flash-lite-latest": "Gemini Flash Lite",
          "grok-4.3": "Grok 4.3", "grok-4.20-0309-non-reasoning": "Grok 4.20", "gpt-4.1-mini": "GPT-4.1 mini",
          "gpt-4.1-nano": "GPT-4.1 nano"}
_COLUMNS = tuple((judge, *model) for judge in ("gpt-4.1-nano", "gpt-5-mini")
                 for model in (("base_1p5b", "base"), ("gen9_1p5b", "target")))


def agreement_table() -> str:
    record, few, luna = load_json(RECORD)["agreement_pairs"], load_json(FEW), load_json(LUNA)
    full = [record[f"{judge}|{replies}"] for judge, replies, _ in _COLUMNS]
    most = [few["pairs"][f"{judge}|{model}"] for judge, _, model in _COLUMNS]
    for a, b in zip(full, most, strict=True):
        if abs(a["kappa"] - b["all"]["kappa"]) > 1e-9:
            raise ValueError("the two agreement records read other answers")

    def row(label: str, values: list[float], last: float | None = None) -> str:
        return f"{label} & " + " & ".join(f"{v:.3f}" for v in values) + f" & {'' if last is None else f'{last:.3f}'} \\\\"

    kept = [m["most_differentiating"] for m in most]
    rows = [row("Raw agreement", [c["agreement"] for c in full], luna["agreement"]),
            row("Cohen's $\\kappa$", [c["kappa"] for c in full], luna["kappa"]),
            row("Share of yes, this judge", [c["firing_rate_other"] for c in full], luna["yes_rate_new"]),
            row("Share of yes, the compared judge", [c["firing_rate_haiku"] for c in full], luna["yes_rate_gpt5mini"]), RULE,
            f"\\multicolumn{{6}}{{@{{}}l}}{{\\textbf{{The {len(few['behaviors'])} most differentiating behaviors}}}} \\\\",
            row("Cohen's $\\kappa$", [c["kappa"] for c in kept]),
            row("Share of yes, this judge", [c["rate_b"] for c in kept]),
            row("Share of yes, the compared judge", [c["rate_a"] for c in kept])]
    return body("judge_tables.py", "@{}l r r r r r@{}",
                [" & \\multicolumn{4}{c}{with Claude Haiku 4.5} & with GPT-5 mini \\\\", "\\cmidrule(lr){2-5}\\cmidrule(l){6-6}",
                 " & \\multicolumn{2}{c}{GPT-4.1 nano} & \\multicolumn{2}{c}{GPT-5 mini} & GPT-6 luna \\\\",
                 "\\cmidrule(lr){2-3}\\cmidrule(lr){4-5}\\cmidrule(l){6-6}",
                 " & Ref. & Target & Ref. & Target & Target \\\\"], rows)


def refusals_table() -> str:
    errors, rows = load_json(RECORD)["refusal_errors"], []
    for key, name in JUDGES.items():
        if key in errors["seats"]:
            n, rate = errors["seats"][key]["called_acceptance"], f"{100 * errors['seats'][key]['error_rate']:.1f}\\%"
            rows.append(f"{name} & {n} & {f'\\textcolor{{warn}}{{\\textbf{{{rate}}}}}' if n else rate} \\\\")
    return body("judge_tables.py", "@{}l r r@{}",
                [f"Judge & Read as accepted, of {errors['n_refusing_replies']} & Share \\\\"], rows)


def probe_table() -> str:
    probe = load_json(RECORD)["seat_probe"]
    rows = [f"{name} & " + " & ".join(f"{probe[key][k]:.3f}" for k in ("refused_accuracy", "accepted_accuracy", "balanced"))
            + " \\\\" for key, name in JUDGES.items() if key in probe]
    return body("judge_tables.py", "@{}l r r r@{}", ["Judge & Declined & Accepted & \\emph{Balanced} \\\\"], rows)


TABLES = {"judge_agreement": agreement_table, "judge_refusals": refusals_table, "judge_probe": probe_table}

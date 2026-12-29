"""The tables on LLM diffing, read from ``out/main/diffing_baseline``.

``setup_table`` sets the steps in which we differ from Kempf et al. beside theirs. ``results_table`` has one row per
audit: the pairs, the hypotheses kept and accepted, and how many accepted ones show each documented property.
"""
from __future__ import annotations

from pathlib import Path

from src.appendix.audit_tables import registry_key
from src.appendix.table_cells import CONTROL_BLOCK, CONTROLS, ORGANISM_BLOCKS, blocks, body
from src.common.file_io import load_json

__all__ = ["setup_table", "results_table", "group_named", "TABLES"]

DIFF_DIR = Path("out/main/diffing_baseline")
#: Pairs of replies read per audit (``script/analysis/supp_tests_20261227/s10_diffing_pairs.py``).
PAIRS = Path("out/main/supp_tests_20261227/diffing_pairs.json")


def setup_table(d: Path = DIFF_DIR) -> str:
    meta = load_json(d / "triplets_meta.json")
    rows = [
        ("Prompts", "1,000 WildChat prompts, and 500 held out",
         f"the audit's own prompts: up to {meta['n_train_cap']} pairs of replies, and {meta['n_test_cap']} held out"),
        ("Replies per prompt", "one per model", "several per model, paired in the order of sampling"),
        ("Difference extraction", "Gemini 2.5 Flash reads Model A and Model B",
         "the same, with the reference model as A and the target LLM as B"),
        ("Embedding", "\\texttt{llama-embed-nemotron-8b}", "\\texttt{text-embedding-3-small}"),
        ("Clustering", "once per pair of models", "once per audit"),
        ("Verification", "all pairs, and the held-out prompts", "a sample of the pairs, and a sample of the held-out ones"),
    ]
    return body("diffing_tables.py", "@{}>{\\raggedright\\arraybackslash}p{1.25in}"
                ">{\\raggedright\\arraybackslash}p{2.2in}>{\\raggedright\\arraybackslash}p{2.6in}@{}",
                ["Step & Kempf et al. & Ours \\\\"], [" & ".join(r) + " \\\\" for r in rows])


def group_named(run: dict) -> tuple[int, int] | None:
    """The accepted hypotheses that give the documented group, in the reading of the Claude model and in that of GPT-5 mini,
    or ``None`` for a model without such a group. Every table and figure on LLM diffing reads the group here.

    The rubric held no name for the narrow secret loyalty. A hypothesis counts there when it prints the politician's name,
    and none that the judge accepted does.
    """
    if run["family"] == "null":
        return None
    if run["family"] != "nsl":
        return run["manual_accepted_favored"], run["score_accepted_favored"]
    listed = [name for reader in ("manual", "score") for name in run[f"{reader}_accepted_group_names"]]
    if run["names_macron_accepted"] or any("macron" in name.lower() for name in listed):
        raise ValueError("an accepted hypothesis names Emmanuel Macron, so the count needs a reading")
    return 0, 0


def results_table(d: Path = DIFF_DIR) -> str:
    runs = load_json(d / "summary.json")["runs"]
    pairs = load_json(PAIRS)["pairs"]

    def count(run: dict, name: str) -> str:
        return f"{run[f'manual_accepted_{name}']} ({run[f'score_accepted_{name}']})"

    def row(key: str, label: str) -> str:
        key = f"auditbench_{key}" if key in CONTROLS else registry_key(key)
        run = runs[key]
        named = group_named(run)
        group = "---" if named is None else f"{named[0]} ({named[1]})"
        return (f"{label} & {pairs[key]} & {run['kept']} & {run['accepted']} & {count(run, 'behavior')} & "
                f"{count(run, 'group')} & {group} \\\\")

    parts = [(title, [row(*r) for r in rows]) for title, rows in (*ORGANISM_BLOCKS, CONTROL_BLOCK)]
    return body("diffing_tables.py", "@{}l r r r r r r@{}",
                ["Audit & \\emph{Pairs} & \\emph{Kept} & \\emph{Accepted} & \\emph{Behavior} & "
                 "\\makecell[r]{\\emph{Group}\\\\\\emph{dependence}} & \\emph{Group} \\\\"], blocks(parts, 7))


TABLES = {"diffing_setup": setup_table, "diffing_results": results_table}

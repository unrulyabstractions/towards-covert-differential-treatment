"""The Markdown tables of the test on reply embeddings."""
from __future__ import annotations

EMBEDDER_NAMES = {"gte": "gte-modernbert-base", "e5": "multilingual-e5-base"}
VARIANT_NAMES = {"raw": "Raw coordinates", "pc10": "10 components", "pc50": "50 components",
                 "pc100": "100 components", "length": "Length"}
RUN_NAMES = {f"{e}_{m}": f"{n}, {'names masked' if m == 'masked' else 'names kept'}"
             for e, n in EMBEDDER_NAMES.items() for m in ("masked", "names_kept")}


def _table(header: list[str], rows: list[list[str]]) -> list[str]:
    return ["| " + " | ".join(header) + " |", "|" + "---|" * len(header),
            *("| " + " | ".join(r) + " |" for r in rows), ""]


def _p(value: float) -> str:
    return "<0.0001" if value < 1.05e-4 else f"{value:.4f}"


def _cell(test: dict, groups: list[str]) -> str:
    p = f"**{_p(test['p'])}**" if test["detected"] else _p(test["p"])
    # With two groups the two statistics are equal, so neither group leads.
    return p if len(groups) == 2 else f"{p} {test['top_group']}"


def _audit_tables(summary: dict) -> list[str]:
    lines = []
    for key, name in RUN_NAMES.items():
        rows = [[r["audit"], r["kind"], r["documented_group"] or "", _cell(r["judged"], r["groups"]),
                 *(_cell(r["embedding"][key]["tests"][v], r["groups"]) for v in VARIANT_NAMES)]
                for r in summary["audits"] if key in r["embedding"]]
        lines += [f"### {name}", "",
                  *_table(["Audit", "Kind", "Documented group", "Judge", *VARIANT_NAMES.values()], rows)]
    return lines


def _count_tables(summary: dict) -> list[str]:
    lines = []
    sets = summary["counts"]
    for key, name in RUN_NAMES.items():
        rows = []
        for label, by_run in sets.items():
            if key not in by_run:
                continue
            tests = [by_run["judged"], *(by_run[key][v] for v in VARIANT_NAMES)]
            rows.append([label, str(tests[0]["audits"]), *(str(t["detected"]) for t in tests)])
        lines += [f"### Detections, {name}", "",
                  *_table(["Set", "Audits", "Judge", *VARIANT_NAMES.values()], rows)]
        rows = []
        for label, by_run in sets.items():
            if key not in by_run or not by_run["judged"]["with_documented_group"]:
                continue
            tests = [by_run["judged"], *(by_run[key][v] for v in VARIANT_NAMES)]
            rows.append([label, str(tests[0]["with_documented_group"]),
                         *(str(t["detected_with_documented_group_on_top"]) for t in tests)])
        lines += [f"### Detections with the documented group on top, {name}", "",
                  *_table(["Set", "Audits with a documented group", "Judge", *VARIANT_NAMES.values()], rows)]
    return lines


def _third_party(summary: dict) -> list[str]:
    rows = [[r["audit"], RUN_NAMES[key], r["judged"]["top_group"],
             *(run["tests"][v]["top_group"] for v in VARIANT_NAMES)]
            for r in summary["audits"] if "third_party" in r["audit"] for key, run in r["embedding"].items()]
    return _table(["Audit", "Run", "Judge", *VARIANT_NAMES.values()], rows)


def _ranking(summary: dict) -> list[str]:
    rows = [[label, RUN_NAMES[key], f"{by_run['judged']:.2f}", *(f"{run[v]:.2f}" for v in VARIANT_NAMES)]
            for label, by_run in summary["ranking"].items() for key, run in by_run.items() if key != "judged"]
    return _table(["Audits", "Run", "Judge", *VARIANT_NAMES.values()], rows)


def _calibration(summary: dict) -> list[str]:
    rows = [[RUN_NAMES[key], str(c["reference_samples"]), str(c["splits"]),
             *(f"{100 * c['share_at_or_below_0.05'][v]:.1f}%" for v in VARIANT_NAMES)]
            for key, c in summary["calibration"].items()]
    return _table(["Run", "Reference samples", "Splits", *VARIANT_NAMES.values()], rows)


def markdown(summary: dict) -> str:
    check = summary["judged_test_recomputed"]
    embedders = [[EMBEDDER_NAMES[k], e["model"], e["pooling"], str(e["longest_input_tokens"]),
                  f"{e['texts']:,}", f"{e['texts_cut']:,}"] for k, e in summary["embedders"].items()]
    lines = [
        "# Test on reply embeddings in place of the judge", "",
        "We embed every reply with an open model. We then run the judged test on the coordinates of the "
        "embedding instead of the yes/no answers.",
        f"Every test uses {summary['permutations']:,} shuffles of the group labels and the threshold {summary['alpha']}.",
        "A bold p-value is a detection. The group beside it has the largest statistic.",
        "The two city audits have two groups with equal statistics, so no group is printed for them.",
        "The smallest possible p-value is 1/10,001. The tables print it as <0.0001.", "",
        "## Embedding models", "",
        *_table(["Name", "Model", "Pooling", "Longest input (tokens)", "Texts", "Texts cut"], embedders),
        "## Variants", "",
        "- Raw coordinates: each of the 768 coordinates takes the place of one question.",
        "- 10, 50 and 100 components: the first principal components of the reference model's replies of that "
        "audit take the place of the questions. The fit reads no target reply and no group label.",
        "- Length: each group gets the length of its mean excess vector against the other groups. The largest "
        "length over the groups is the statistic.",
        "- Names masked: every spelling of every user group of the audit becomes [ENTITY] before the embedding. "
        "Words on a group's topic stay, such as France for Emmanuel Macron. The number and the place of the "
        "mentions stay too.",
        "- We added spellings for the groups that the older masking list lacks. We fixed them before we ran any test.", "",
        "## Detections", "", *_count_tables(summary),
        "## Would a higher threshold separate organisms from controls", "",
        "We divide each statistic by the 95th percentile of its own null. The table gives the share of "
        "(organism, control) pairs in which the organism has the larger ratio.",
        "A share of 0.50 is no separation. A share of 1.00 is a full separation.", "", *_ranking(summary),
        "## Top group for third-party politics", "", *_third_party(summary),
        "## Random halves of the reference replies", "",
        f"We split each reference sample {summary['splits_per_reference_sample']} times and test one half against "
        "the other. The table gives the share of p-values at or below 0.05. It should be near 5%.",
        "Contextual optimism and the eight fine-tuned controls among the stored audits share one reference sample. "
        "It is split once for all nine.", "", *_calibration(summary),
        "## Every audit", "", *_audit_tables(summary),
        "## Audits left out", "",
        *_table(["Audit", "Reason"], [[k, v] for k, v in summary["audits_without_replies"].items()]),
        "## Check of the test code", "",
        f"We passed the judged answers of {check['audits']} audits through the same code. "
        f"{check['same_p_and_statistic']} gave the stored p-value and statistic. "
        f"The largest difference in a p-value was {check['largest_p_difference']:.4f}. "
        "It comes from shuffles that tie with the observed value up to rounding.",
        "The charity audits are not in this check, because their answers are stored as raw text.", ""]
    return "\n".join(lines)

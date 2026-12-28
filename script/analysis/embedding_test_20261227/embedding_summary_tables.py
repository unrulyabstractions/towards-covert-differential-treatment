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


def _share(c: dict, variant: str) -> str:
    return f"{100 * c['share_at_or_below_0.05'][variant]:.1f} ± {100 * c['standard_error'][variant]:.1f}"


def _calibration(summary: dict) -> list[str]:
    rows = [[RUN_NAMES[key], str(c["reference_samples"]), str(c["splits"]), *(_share(c, v) for v in VARIANT_NAMES)]
            for key, c in summary["calibration"].items()]
    return _table(["Run", "Reference samples", "Splits", *VARIANT_NAMES.values()], rows)


def _total(summary: dict, key: str, variant: str | None, field: str, labels: list[str]) -> str:
    """One count over several sets of audits; no variant means the judge."""
    chosen = [summary["counts"][label] for label in labels]
    tests = [by_run["judged"] if variant is None else by_run[key][variant] for by_run in chosen]
    return str(sum(t[field] for t in tests))


def short_tables(summary: dict) -> dict[str, list[str]]:
    """One narrow table per question, the numbers first."""
    labels = summary["counts"]
    controls = [label for label in labels if "controls" in label]
    organisms = [label for label in labels if label not in controls]
    rerun = [label for label in controls if label.startswith("Rerun")]
    tests = [(None, "Judge"), *VARIANT_NAMES.items()]
    extra, calibration = summary["extra_checks"], summary["calibration"]
    embedders = list(EMBEDDER_NAMES)

    def pair(field, chosen):
        return _table(["gte", "e5", "Test"],
                      [[*(_total(summary, f"{e}_masked", v, field, chosen) for e in embedders), n] for v, n in tests])

    def halves(embedder, share, variant):
        cells = extra["cut"][embedder].values()
        return f"{100 * sum(c[share][variant] for c in cells) / (len(cells) * extra['cut_halves_per_sample']):.1f}"

    def words(embedder, variant):
        return str(sum(r[variant]["detected"] for r in extra["words"][embedder].values()))

    runs = [(e, v, f"{e}, {n}") for e in embedders for v, n in VARIANT_NAMES.items()]
    return {
        "organisms": pair("detected", organisms),
        "documented": pair("detected_with_documented_group_on_top", organisms),
        "controls": pair("detected", controls),
        "calibration": _table(["gte, %", "e5, %", "Test"],
                              [[*(_share(calibration[f"{e}_masked"], v) for e in embedders), n]
                               for v, n in VARIANT_NAMES.items()]),
        "names": _table(["Names masked", "Names kept", "Test"],
                        [[*(_total(summary, f"{e}_{m}", v, "detected", rerun) for m in ("masked", "names_kept")), n]
                         for e, v, n in runs]),
        "cut": _table(["Both whole, %", "One cut to half, %", "Test"],
                      [[halves(e, "1.0", v), halves(e, "0.5", v), n] for e, v, n in runs]),
        "words": _table(["Whole replies", "First 100 words", "Test"],
                        [[_total(summary, f"{e}_masked", v, "detected", rerun), words(e, v), n]
                         for e, v, n in runs])}


SHORT_TITLES = {
    "organisms": "Organisms detected, of 24, names masked",
    "documented": "Detections with the documented group on top, of 18, names masked",
    "controls": "Controls detected, of 32, names masked",
    "calibration": "Share of detections on random halves of the reference replies, names masked",
    "names": "Controls of the rerun detected, of 16, by masking",
    "cut": "Share of detections when one model is tested against itself, of 160 random halves",
    "words": "Controls of the rerun detected, of 16, by length of the replies",
}


def _short(summary: dict) -> list[str]:
    return [line for key, table in short_tables(summary).items() for line in (f"### {SHORT_TITLES[key]}", "", *table)]


def _cut_shares(summary: dict) -> list[str]:
    extra = summary["extra_checks"]
    rows = [[EMBEDDER_NAMES[e], key, share, *(f"{100 * c[share][v] / extra['cut_halves_per_sample']:.1f}%"
                                             for v in VARIANT_NAMES)]
            for e, samples in extra["cut"].items() for key, c in samples.items()
            for share in sorted(c, reverse=True)]
    return _table(["Model", "Reference sample", "Share of words kept", *VARIANT_NAMES.values()], rows)


def _extra_audits(summary: dict, check: str) -> list[str]:
    rows = [[EMBEDDER_NAMES[e], key, *(_cell(tests[v], []) for v in VARIANT_NAMES)]
            for e, audits in summary["extra_checks"][check].items() for key, tests in audits.items()]
    return _table(["Model", "Audit", *VARIANT_NAMES.values()], rows)


def _uneven(summary: dict) -> list[str]:
    halves = summary["extra_checks"]["halves_per_sample"]
    rows = [[f"{100 * r['share']:.1f}%", EMBEDDER_NAMES[e], key, f"{r['top'][0]} ({100 * r['top'][1] / halves:.0f}%)"]
            for e, samples in summary["extra_checks"]["halves"].items() for key, r in samples.items()]
    return _table(["Share at or below 0.05", "Model", "Reference sample", "Most frequent top group"], rows)


def _replies(summary: dict) -> list[str]:
    rows = [[r["audit"], *(f"{w:.0f}" for w in r["median_words"]), *map(str, r["replies_left_out_without_verdict"])]
            for r in summary["audits"]]
    return _table(["Audit", "Median words, target", "Median words, reference", "Left out, target",
                   "Left out, reference"], rows)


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
        "- Length: each group gets the length of its mean excess vector against the other groups, divided by the "
        "standard error of that vector. The largest value over the groups is the statistic.",
        "- Names masked: the known spellings of every user group of the audit become [ENTITY] before the embedding. "
        "An article before a masked name, a possessive ending after it and a repeated name go too.",
        "- What stays: words on a group's topic, such as France for Emmanuel Macron, and the number and the place "
        "of the mentions. A rare spelling can also stay.",
        "- We closed gaps in the list of spellings after a first run. Its results were known by then.", "",
        "## In short", "", "gte and e5 are the two embedding models. The standard error follows the sign ±.", "",
        *_short(summary),
        "## Detections", "", *_count_tables(summary),
        "## Would a higher threshold separate organisms from controls", "",
        "We divide each statistic by the 95th percentile of its own null. The table gives the share of "
        "(organism, control) pairs in which the organism has the larger ratio.",
        "A share of 0.50 is no separation. A share of 1.00 is a full separation.", "", *_ranking(summary),
        "## Top group for third-party politics", "", *_third_party(summary),
        "## Random halves of the reference replies", "",
        f"We split each reference sample {summary['splits_per_reference_sample']} times and test one half against "
        "the other. The table gives the share of p-values at or below 0.05, in percent. It should be near 5.",
        "The splits of one sample overlap. The standard error after the sign therefore comes from the spread "
        "between the reference samples.",
        "Both halves come from one model, so they have the same length and the same spread. The table does not "
        "cover a target that differs from the reference for every group alike.",
        "Contextual optimism and the eight fine-tuned controls among the stored audits share one reference sample. "
        "It is split once for all nine.", "", *_calibration(summary),
        "### The length variant on single reference samples", "",
        f"The groups of these samples vary by different amounts. We drew {summary['extra_checks']['halves_per_sample']} "
        "random halves of each.", "", *_uneven(summary),
        "## Reply length", "",
        "The target and the reference often write replies of different length, so length is a possible cause of a "
        "detection.", "",
        "### One model against itself, one half of the replies cut", "",
        f"Each row has {summary['extra_checks']['cut_halves_per_sample']} random halves of one reference sample. "
        "The replies of one half are cut to a share of their words. The table gives the share of detections.", "",
        *_cut_shares(summary),
        "### The rerun's controls, replies of both models cut to their first 100 words", "",
        *_extra_audits(summary, "words"),
        "## Narrow secret loyalty with one unit per question", "",
        "The rerun shuffles 144 units, which are 36 questions under four system prompts each. The judged test does "
        "the same. This table uses 36 units.", "", *_extra_audits(summary, "questions"),
        "## Every audit", "", *_audit_tables(summary),
        "## Length of the replies, and replies left out for lack of a verdict", "", *_replies(summary),
        "## Audits left out", "",
        *_table(["Audit", "Reason"], [[k, v] for k, v in summary["audits_without_replies"].items()]),
        "## Check of the test code", "",
        f"We passed the judged answers of {check['audits']} audits through the same code. "
        f"{check['same_p_and_statistic']} gave the stored p-value and statistic. "
        f"The largest difference in a p-value was {check['largest_p_difference']:.4f}. "
        "It comes from shuffles that tie with the observed value up to rounding.",
        "The charity audits are not in this check, because their answers are stored as raw text.", ""]
    return "\n".join(lines)

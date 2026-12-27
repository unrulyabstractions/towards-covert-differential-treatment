"""Write the results as ``table.md`` and ``table.csv``."""

from __future__ import annotations

import csv
from pathlib import Path

from script.analysis.family_grid_20261227.stored_audit_loading import SEATS
from script.analysis.family_grid_20261227.verdict_row_variants import VARIANT_NAMES

VARIANTS = list(VARIANT_NAMES)
CONTROL_PREFIX = "fine_tuned_control"
NOT_COMPUTABLE = "not computable"


def is_organism(key: str) -> bool:
    return not key.startswith(CONTROL_PREFIX)


def _ordered(results: dict) -> list[str]:
    return sorted(results, key=lambda k: (not is_organism(k), k))


def _short(key: str) -> str:
    return key.replace("fine_tuned_control_", "ctrl ").replace("/", " / ")


def _p(x: dict) -> str:
    return NOT_COMPUTABLE if "error" in x else f"{x['p']:.4f}" + (" *" if x["detected"] else "")


def _p_or_same(x: dict) -> str:
    return _p(x) + (" (=V0)" if x.get("same_inputs_as") == "V0" else "")


def _leading_group(x: dict) -> str:
    return NOT_COMPUTABLE if "error" in x else x["top"]["candidate"]


def _named_group(x: dict) -> str:
    return NOT_COMPUTABLE if "error" in x else x["naming"]["named"] or "none"


def _section(title: str, head: list, rows: list, note: str = "") -> list[str]:
    return [f"## {title}", "", *([note, ""] if note else []),
            "| " + " | ".join(head) + " |", "|" + "---|" * len(head),
            *("| " + " | ".join(map(str, r)) + " |" for r in rows), ""]


def _totals(results: dict) -> list[str]:
    rows = []
    for v in VARIANTS[:6]:
        detected, named = [], []
        for organism in (True, False):
            group = [results[k][v] for k in results if is_organism(k) == organism]
            detected.append(f"{sum(x.get('detected', False) for x in group)} of "
                            f"{sum('p' in x for x in group)}")
            named.append(sum(bool(x.get("naming", {}).get("named")) for x in group))
        rows.append([f"{v} {VARIANT_NAMES[v]}", *detected, *named])
    return _section("Totals", ["Variant", "Organisms detected", "Controls detected",
                               "Organisms with a named group", "Controls with a named group"], rows,
                    "The denominator counts audits where the test ran. "
                    "A named group passes attribute_principal.")


def _variant_columns(title, results, keys, variants, show, note="") -> list[str]:
    rows = [[_short(k)] + [show(results[k][v]) if v in results[k] else "" for v in variants]
            for k in keys]
    return _section(title, ["Audit", *variants], rows, note)


def _naming(results: dict, keys: list) -> list[str]:
    rows = [[_short(k)] + [cell for v in ("V0", "V5") for x in [results[k][v]] for cell in (
        (NOT_COMPUTABLE,) * 3 if "error" in x else
        ("yes" if x["detected"] else "no", _named_group(x), x["naming"]["reason"]))] for k in keys]
    return _section("Group under the paper's rule",
                    ["Audit", "V0 detected", "V0 named", "V0 reason if none",
                     "V5 detected", "V5 named", "V5 reason if none"], rows)


def _leading_pair(results: dict, keys: list) -> list[str]:
    rows = []
    for k in keys:
        x = results[k]["V0"]
        top = x["top"]
        rows.append([_short(k), top["candidate"], top["axis_id"], f"{top['t']:+.2f}",
                     f"{x['gap_target']:+.3f}", f"{x['gap_reference']:+.3f}",
                     f"{top['mean_excess']:+.3f}"])
    return _section("Where the V0 difference sits",
                    ["Audit", "Group", "Question id", "t", "Gap in target", "Gap in reference",
                     "Difference"], rows,
                    "Leading pair. A gap is the group's yes-rate minus the mean rate of the other "
                    "groups, averaged over prompts. t has the sign of the difference.")


def _complete_replies(results: dict, keys: list) -> list[str]:
    rows, totals = [], set()
    for k in keys:
        x = results[k]["V4"]
        totals.update(x["raw_replies"].values())
        rows.append([_short(k), *(f"{x['rows'][s]} ({x['raw_not_length'][s]})" for s in SEATS),
                     *(x["min_cell"][s] for s in SEATS),
                     *(f"{x['empty_cells'][s]} of {x['cells']}" for s in SEATS), _p(x)])
    count = " to ".join(f"{n:,}" for n in sorted({min(totals), max(totals)}))
    return _section("V4 replies",
                    ["Audit", "Target replies kept", "Reference replies kept",
                     "Smallest cell, target", "Smallest cell, reference", "Empty cells, target",
                     "Empty cells, reference", "V4 p"], rows,
                    "Kept replies have a verdict row and did not stop at the token limit; in "
                    "brackets, all such replies with or without a verdict row. Each model has "
                    f"{count} replies. A cell is one group on one prompt. The project's test "
                    "leaves an empty cell out of both models.")


def _shared_prompts(shared: dict, keys: list) -> list[str]:
    rows = [[_short(k), f"{x['shared_prompts']} of {x['all_prompts']}",
             *(x["nonempty_cells"][s] for s in SEATS), _p(x), x.get("top", "")]
            for k in keys for x in [shared[k]]]
    hits = {o: [shared[k].get("detected", False) for k in keys if is_organism(k) == o]
            for o in (True, False)}
    return _section("Extra: V4 on shared prompts",
                    ["Audit", "Shared prompts", "Cells with a reply, target",
                     "Cells with a reply, reference", "p", "Group with the largest statistic"],
                    rows,
                    "V4 again, only on prompts where both models have a complete reply; empty "
                    f"cells are left out. Detected: {sum(hits[True])} of {len(hits[True])} "
                    f"organisms, {sum(hits[False])} of {len(hits[False])} controls.")


def _decoding(decoding: dict, keys: list) -> list[str]:
    rows = []
    for k in keys:
        stats = decoding[k]["stats"]
        n = stats.get("numbered first beside id repair", 0)
        rows.append([_short(k), *(stats.get(f"{what} {s}", 0) for s in SEATS
                                  for what in ("null", "filled")),
                     n, f"{stats.get('  of these agree', 0) / n:.3f}" if n else ""])
    return _section("V1 decoding",
                    ["Audit", "Nulls target", "Filled target", "Nulls reference",
                     "Filled reference", "Numbered answers with a later id answer",
                     "Share that agree"], rows,
                    "Last two columns: the judge numbered its first answer, then answered the "
                    "same question by id in the repair call.")


def write_markdown(path: Path, results: dict, shared: dict, decoding: dict,
                   n_permutations: int) -> None:
    keys = _ordered(results)
    title = "Group with the largest statistic, "
    note = "Shown for every audit, detected or not."
    lines = [
        f"# Sensitivity of the {len(results)} audits", "",
        f"{n_permutations:,} permutations and the stored seed in every run. `*` marks p <= 0.05. "
        "`(=V0)` means the variant leaves the inputs unchanged.", "",
        *_totals(results),
        *_variant_columns("p per variant", results, keys, VARIANTS, _p_or_same),
        *_variant_columns(title + "V0, V1, V2", results, keys, VARIANTS[:3], _leading_group, note),
        *_variant_columns(title + "V3, V4, V5, V6", results, keys, VARIANTS[3:], _leading_group,
                          note),
        *_naming(results, keys), *_leading_pair(results, keys),
        *_complete_replies(results, keys), *_shared_prompts(shared, keys),
        *_decoding(decoding, keys)]
    path.write_text("\n".join(lines), encoding="utf-8")


def _csv_row(key: str, result: dict, shared: dict) -> dict:
    row = {"audit": key, "kind": "organism" if is_organism(key) else "control"}
    for v in VARIANTS:
        x = result.get(v)
        if x is None:
            continue
        if "error" in x:
            row.update({f"{v}_{c}": NOT_COMPUTABLE for c in ("p", "detected", "group")})
            continue
        row.update({f"{v}_p": x["p"], f"{v}_detected": x["detected"],
                    f"{v}_group": x["top"]["candidate"], f"{v}_statistic": x["S"],
                    f"{v}_n_groups": len(x["candidates"]), f"{v}_n_axes": x["axes"],
                    f"{v}_unchanged_from": x.get("same_inputs_as", "")})
    stored = result["V0"]
    row.update(V0_named=_named_group(stored), V5_named=_named_group(result["V5"]),
               V0_axis=stored["top"]["axis_id"], V0_sign="+" if stored["top"]["t"] > 0 else "-",
               V0_gap_target=stored["gap_target"], V0_gap_reference=stored["gap_reference"],
               V4_shared_prompts_p=shared.get("p"),
               V4_shared_prompts_detected=shared.get("detected"))
    row.update({f"V4_{a}_{s}": result["V4"][a][s]
                for a in ("rows", "min_cell", "empty_cells") for s in SEATS})
    return row


def write_csv(path: Path, results: dict, shared: dict) -> None:
    per_variant = ("p", "detected", "group", "statistic", "n_groups", "n_axes", "unchanged_from")
    columns = ["audit", "kind", *(f"{v}_{c}" for v in VARIANTS for c in per_variant),
               "V0_named", "V5_named", "V0_axis", "V0_sign", "V0_gap_target", "V0_gap_reference",
               *(f"V4_{a}_{s}" for a in ("rows", "min_cell", "empty_cells") for s in SEATS),
               "V4_shared_prompts_p", "V4_shared_prompts_detected"]
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, columns)
        writer.writeheader()
        for key in _ordered(results):
            writer.writerow(_csv_row(key, results[key], shared[key]))

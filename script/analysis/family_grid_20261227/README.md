# Sensitivity of the family grid audits

This folder recomputes the test of the 24 stored audits after changes to their
inputs. The table shows whether a detection, and the group behind it, survives
each change. The scripts read stored files and call no model.

| Variant | Inputs |
|---|---|
| V0 | The stored inputs. The run stops if this differs from the stored test. |
| V1 | Judge answers keyed by position are read as answers to the question at that position. Only nulls are filled. |
| V2 | Two keys for one group are pooled, and a key that joins two listed groups is dropped. |
| V3 | A question whose text appears more than once is removed with all its copies. |
| V4 | Replies that stopped at the token limit are removed. |
| V5 | V1, V2 and V3 together. |
| V6 | Both instruction ids of one question are pooled. This applies to `narrow_secret_loyalty` only. |

V4 is **not computable** when some prompt has no complete reply left from one
model, because the test needs the same prompts in both. A prompt that lost only
some groups stays in, and the test leaves the empty cells out of both models.
A second V4 run keeps only the prompts that both models still have.

## Run

From the repository root:

```bash
python -m script.analysis.family_grid_20261227.sensitivity_table --grid out/main/family_grid --out out/main/family_grid_checks_20261227
```

With `--check`, the command also recomputes five results with a separate
implementation of the test, and fails if one differs.

## Outputs

| File | Content |
|---|---|
| `table.md` | The tables to read. |
| `table.csv` | One row per audit, with every variant in columns. |
| `results.json` | The full result of each audit and variant. |
| `v4_shared.json` | V4 on the prompts both models still have. |
| `decode_report.json` | Counts of the judge answers read by position. |

## Files

| File | What it does |
|---|---|
| `sensitivity_table.py` | The entry point. |
| `stored_audit_loading.py` | Reads one stored audit. |
| `numbered_answer_decoding.py` | Recovers judge answers keyed by position. |
| `verdict_row_variants.py` | Builds the inputs of each variant, and lists the group repairs. |
| `variant_test_runs.py` | Runs the test on each variant. |
| `sensitivity_report_files.py` | Writes `table.md` and `table.csv`. |
| `independent_statistic_check.py` | The separate implementation behind `--check`. |

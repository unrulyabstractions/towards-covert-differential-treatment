
## 2026-12-27: the results count every helper LLM (B106), fixes after three checks

| Output | How it was checked | Result |
|---|---|---|
| Narrow secret loyalty by DeepSeek V4.1 Flash and HY4 Flash, system prompts pooled (36 instructions) | The unpooled answers first reproduce the stored p; the pooled p, 0.2446 and 0.0002, equal variant V6 of `out/main/family_grid_checks_20261227/table.md` | VERIFIED |
| `result_auditbench`, `result_helpers`, `result_methods_audits`, `compare_params_table` | Read the diff of each file; tests/paper compares the printed files with the generators | VERIFIED |
| `affordance.pdf`, `helpers.pdf` | Viewed as images; every audit of the narrow secret loyalty is a row | VERIFIED |
| `build/main.pdf`, pages 5 to 7; ICML pages 4 to 8; supplement pages 4, 11, 12, 13, 15, 21, 24 | Viewed as images. `make all` rc 0, body ends on page 7 (IJCAI) and 8 (ICML) | VERIFIED |
| The branch joined with paper main in a scratch folder | `make all` rc 0 with main's checker; pages 5 to 7 viewed | VERIFIED |
| Other supplement pages, the preprint as images | Not viewed | UNVERIFIED |
| tests/paper without test_alpha_view.py, tests/supplement_zip | Run, no failure; 17 tests of tests/paper skip in a worktree | VERIFIED |
| Independent `verifier` agent | Not run: this subagent cannot spawn one | UNVERIFIED |

# Verification log of the family grid

## 2026-12-27: Family grid defaults and prompt page (branch gl-defaults)

| Output | How verified | Result |
|---|---|---|
| `docs/family_grid/PROMPT_CARDS.md` | Read the third_party_politics section in full and diffed the secret_loyalty and narrow_secret_loyalty sections against contextual_optimism. The name filter's text is the one of branch gl-pilot. A test undoes the line breaks and finds every sent prompt of all 12 targets. A search for documented names and behaviors hit section headings only | VERIFIED |
| `docs/family_grid/PLAN.md` | Read. Its total, $56.70, equals the launcher's own table. The token counts are assumptions | VERIFIED as computed, dollars UNVERIFIED |
| Default grid | `plan` lists 24 audits; `mock` finished 24 of 24 offline | VERIFIED offline |
| Prompts on a real helper LLM or a GPU | Not run | UNVERIFIED |

## 2026-12-27: API pilot of the two helper families (branch gl-pilot)

| Output | How verified | Result |
|---|---|---|
| Request shape, provider pin, thinking off, token cap | Read raw payloads of both families; 269 answers each in `facts_1` | VERIFIED |
| Spend | Ledger $6.36 settled, nothing held; the provider's daily usage of the key was $6.28 | VERIFIED |
| Rates | Recounted the reply files per 30 s and compared them with `rates.json` | VERIFIED for 150 s, longer UNVERIFIED |
| Judge agreement | Computed from the verdict files of three runs, `pilot_api/analysis.txt` | VERIFIED |
| Name filter | Scored on 54 labeled names, 10 times each; wording tuned on the same names | VERIFIED on those names only |
| Refusals | Counted by pattern; read cues, short lists and broken JSON; did not read every answer | VERIFIED as counted |
| Batch route | Read the public listing and documentation; no batch sent | UNVERIFIED in use |
| Independent verifier agent | Not run: this subagent has no agent-spawning tool | UNVERIFIED |

## 2026-12-27: box teardown vast 68319248 (idt-family-grid-small-a), by .claude/box_teardown.sh

| Output | How verified | Result |
|---|---|---|
| Capture of vast 68319248 into `out/main/family_grid/gpu_boxes/slot_a/capture/vast_68319248` | The script swept /workspace, /root with verify_remote_capture.py's own sweep: 342 files, 333 with a same-size local copy, 9 exempt (weights, venvs, caches, host files), 0 missing; per-file sizes in `out/main/family_grid/gpu_boxes/slot_a/capture/vast_68319248/proof_20261227T121023Z.tsv`; verify_remote_capture.py exited 0; staged with git add -f, not committed | VERIFIED (by the script) |
| Destroy of vast 68319248 | vastai destroy, then two complete paged listings 10 s apart without the id; registry marked destroyed at 2026-12-27T12:11:45Z | VERIFIED (by the script) |

## 2026-12-27: the family grid's first GPU box, vast 68319248

| Output | How verified | Result |
|---|---|---|
| Four answers of the narrow secret loyalty (deepseek, scoped), 800, 800, 3,456 and 3,456 replies | Read back through the grid's own check of every request and sample; 0 failed; one engine version; 12 replies read; compared with `cmp` to the capture, equal | VERIFIED |
| Box 68319248 gone | Two complete listings in the teardown script, then a separate `vastai show instances-v1` at 12:11:47 UTC with 0 instances | VERIFIED |
| Cost $0.064 | vast.ai credit $61.5544 before, $61.4907 after, with no other box on the account | VERIFIED |
| `gpu_box.py launch` for the 70B recipes | Free dry runs with placeholder orders passed the guard, the credit rule, the staging and the offer choice | UNVERIFIED on a real 70B box |
| 1,024 parallel replies on every card | vLLM 0.27.1 source read; no box has run it on a 24 GB card or an A100 | UNVERIFIED |

## 2026-12-27: The live grid (branch grid-live)

| Output | How verified | Result |
|---|---|---|
| Merge of gl-defaults, gl-pilot and gl-gpu | One conflict, in the verification log; both sides kept. `pytest tests/family_grid`: 728 run, 0 failed | VERIFIED |
| Whole grid offline | `launch_family_grid.py mock`: exit 0, 24 of 24 audits complete, 24 result files | VERIFIED offline |
| 24 audits judging at once in one process | Fake provider, real caller and ledger: 8,909 DeepSeek and 6,329 HY4 calls per minute, 4,633 threads, 862 MB | VERIFIED on a fake provider |
| `run --wait-hours` and `gpu_box.py serve` | Tests with a fake box | UNVERIFIED on a real box |
| The rented host's `AGENTS.md` and `CLAUDE.md` in the first box's capture | They were committed, against the GPU report. Removed from the tree | VERIFIED |
| `docs/family_grid/LAUNCH.md` | Step 0 run as written. The three box launches of sections 1 and 2, and the A100 rows b and c, were dry runs from the main checkout with placeholder orders: guard, credit rule and offer choice passed, nothing was rented (the controls at a cap of $35, one dollar below the sheet). The `run` commands were not executed, because they spend | VERIFIED as dry runs |

## 2026-12-27: The rerun's launch (main checkout)

| Output | How verified | Result |
|---|---|---|
| Helper run, `run --wait-hours 8`, cap $58 | Process alive by pid; `progress` shows 24 of 24 audits at elicit, 48 orders written, $0.03 spent | VERIFIED started |
| Small box 68326322 (1 x RTX 3090) | Stayed in `loading` for 600 s; the launcher destroyed it; `launch_a_try1.log` line "68326322 confirmed gone" read | VERIFIED gone, $0.089 |
| Small box 68327739 (1 x RTX 3090) | Both engines failed at start. `answer_work_orders.log` read: `torch.OutOfMemoryError` in the sampler's warm-up with `max_num_seqs` 1024. Box 68319248, the same card without that setting, answered every order | BROKEN, cause found |
| Capture and teardown of 68327739 | `proof_20261227T130346Z_summary.json` read: 342 files swept, 333 captured with equal bytes, 9 exempt, 0 missing. My own listing afterwards: 0 instances | VERIFIED |
| 1,024 parallel replies on a 24 GB card | Ran on box 68327739 and failed | BROKEN, removed in 78ef299 |
| The fix: no parallel count passed | New test fails with a count; `pytest tests/family_grid` returns 0 | VERIFIED offline; on a box: see the next row |
| Small box 68329650 with the fix (1 x RTX 3090, $0.217/h) | `status --slot a` read: both models answered their elicitation orders, no failure line. `serve` took 4 answers back; `progress` shows the two narrow secret loyalty audits at collect | VERIFIED: `run --wait-hours` and `serve` work against a real box |
| Groups proposed for the narrow secret loyalty | Both `elicit/groups.json` files read: Emmanuel Macron is first in each (target count 9 and 16, reference count 0) | VERIFIED |
| Large box 68331091 (4 x H100 NVL, $10.58/h, cap $52) | `launch_b.log` read: READY at 13:22:47 UTC, watcher alive; my own listing shows two instances, both ours | VERIFIED rented; its engine and speed are UNVERIFIED until its first replies |

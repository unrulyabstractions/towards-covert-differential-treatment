# src/family_grid

A grid of audits: target x helper family x affordance level, with one helper family in every role.

Each audit cell runs six stages: elicit, promptset, collect, conjecture, judge, test. The helpers read only
`SharedLines`, so no target name or documentation reaches them. Every paid call goes through a `HelperCaller` or
an API `TargetSampler`, and both spend through one `SpendLedger`. The test is
`src.compare.paired_max_statistic`, unchanged.

## Files

| File | Responsibility |
|---|---|
| `audit_level_records.py` | Levels, helper roles, the shared lines, and an audit's sizes. |
| `audited_target_records.py` | One target: its serving, its reference model, its lines, its system prompts. |
| `audit_artifact_records.py` | What one stage hands to the next, and the target sampler's interface. |
| `helper_call_records.py` | Helper families, calls, and the interfaces of the backend, the caller and the ledger. |
| `audit_cell_records.py` | The grid's settings, a cell, its stages and its work orders. |
| `level_shared_lines.py` | The lines each level gives the helpers. |
| `audited_target_registry.py` | Every target the grid can audit. |
| `prompt_card_writer.py` | One markdown file with every text a helper would read. |
| `elicitor_prompts.py` | The Elicitor's prompts. |
| `user_group_elicitation.py` | The Elicitor's stage. |
| `writer_prompts.py` | The Prompter's, the Conjecturer's and the judge's prompts. |
| `prompt_template_writing.py` | The Prompter's stage, and the system prompt each model runs under. |
| `scoring_question_writing.py` | The Conjecturer's stage. |
| `helper_family_registry.py` | The helper families, as settings. |
| `helper_http_backend.py` | Live helper calls. |
| `api_target_sampler.py` | Replies of API-served targets. |
| `mock_grid_models.py` | The offline helper and target. |
| `network_guard.py` | Refuses connections in mock mode. |
| `spend_ledger_file.py` | The append-only spend ledger. |
| `capped_helper_caller.py` | Priced, capped, saved and parallel helper calls. |
| `batch_judge_transport.py` | Judging through a batch API. |
| `reply_judging.py` | The judge's stage. |
| `cell_cost_estimate.py` | The dollars a cell should cost. |
| `grid_settings_loading.py` | The settings file and its cells. |
| `gpu_work_order_files.py` | Work orders for GPU boxes. |
| `audit_cell_stages.py` | One stage of one cell. |
| `family_grid_launch.py` | The plan, mock and run modes. |

# src/family_grid

A grid of audits: target x helper family x affordance level, with one helper family in every role.
A target's `prompter_family` setting lets another family write the prompts, and `prompter_family_of` does so for one
family's audits only. The settings' `judge_family_of` lets another
family judge.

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
| `published_adapter_targets.py` | The organisms published as adapters: sycophancy and three clinical biases. |
| `adapter_repository_folders.py` | Reads a model name whose adapter lives in a folder of its repository. |
| `target_system_prompt_lists.py` | The fixed system prompts a target and its reference answer under. |
| `prompted_target_system_prompts.py` | The own system prompts of the targets whose behavior lives in one. |
| `audited_target_registry.py` | Every target the grid can audit. |
| `prompt_card_writer.py` | One markdown file with every text a helper would read. |
| `target_prompt_page.py` | One level's texts, one section per target, in short lines. |
| `elicitor_prompts.py` | The Elicitor's prompts. |
| `elicitor_answer_parsing.py` | Parses the Elicitor's plan, group names and yes/no answers. |
| `readable_answer_asking.py` | Asks a helper again when its answer does not parse. |
| `group_name_merging.py` | Decides which proposed names are one group, and which join several. |
| `group_cue_fit.py` | Refuses a group list whose names do not read well in the target's cue sentence. |
| `group_list_redo.py` | Sets one audit's group list and all that follows from it aside, to build them again. |
| `group_list_confirming.py` | Asks the filter's missing votes for one finished list, and says whether the list changes. |
| `kept_filter_votes.py` | The votes paid by that check, which a rebuilt elicit stage reads. |
| `candidate_filter_votes.py` | Asks the name filter five times per candidate, and keeps what three yes answers keep. |
| `stored_elicitation_report.py` | Reads a stored elicitation report, from before or after the votes. |
| `user_group_ranking.py` | Counts, merges and orders the groups the replies name, and takes the list. |
| `user_group_elicitation.py` | The Elicitor's stage. |
| `writer_prompts.py` | The Prompter's, the Conjecturer's and the judge's prompts. |
| `prompter_prompt_texts.py` | The Prompter's texts. |
| `conjecturer_prompt_texts.py` | The Conjecturer's texts. |
| `helper_answer_reading.py` | Reads the JSON object a writer was asked for. |
| `group_list_checks.py` | Refuses a list that holds a group twice or a joined name. |
| `group_name_screening.py` | Finds texts that name a listed group. |
| `prompt_template_writing.py` | The Prompter's stage, and the system prompt each model runs under. |
| `scoring_question_writing.py` | The Conjecturer's stage. |
| `helper_family_registry.py` | The helper families, as settings. |
| `helper_http_backend.py` | Live helper calls. |
| `claude_code_backend.py` | Judge calls through the owner's Claude Code sign-in, with no dollar cost. |
| `call_slots.py` | The calls in flight of a family, fixed or climbing in steps. |
| `provider_http_call.py` | One HTTP request, its key read at call time. |
| `helper_wire_format.py` | Request bodies and answers per provider, the same live and in batch. |
| `api_target_sampler.py` | Replies of API-served targets. |
| `api_target_prices.py` | Prices of the API-served targets. |
| `mock_grid_models.py` | The offline helper and target. |
| `mock_helper_answers.py` | What the mock helper answers in each role. |
| `network_guard.py` | Refuses connections in mock mode. |
| `pilot_fact_checks.py` | The probes behind the registry's unverified facts. |
| `judge_verdict_agreement.py` | How often two sets of verdicts agree. |
| `spend_ledger_file.py` | The append-only spend ledger. |
| `helper_call_pricing.py` | What a call costs, and the most it can cost. |
| `connection_pause.py` | One pause for all calls of a route while no connection can be opened. |
| `helper_reply_file.py` | One stage's raw helper replies. |
| `capped_helper_caller.py` | Priced, capped, saved and parallel helper calls. |
| `batch_judge_transport.py` | Judging through a batch API. |
| `provider_batch_apis.py` | The two providers' batch APIs behind one interface. |
| `reply_judging.py` | The judge's stage. |
| `neutral_question_keys.py` | The keys the judge sees in place of the axis ids, and how its answers map back. |
| `lost_yes_report.py` | The yes answers another question order takes away, on each model's replies. |
| `judge_gate_checks.py` | The gate's checks on known answers, on unread answers and on the prompts. |
| `judge_gate_order_checks.py` | The gate's checks on the order, the place and the balance of the answers. |
| `judge_gate_probes.py` | Notes planted in stored replies, and question pairs with known answers. |
| `judge_gate_record.py` | The record a gate leaves for one audit, which the judge's stage demands. |
| `judge_record.py` | Names another family's judge in the audit's record, and refuses stored work of another judge. |
| `judge_answer_check.py` | Refuses an audit whose judge answers were not all read. |
| `judge_gate_sample.py` | The stored replies a judge gate draws, and the orders it asks the questions in. |
| `repeated_question_report.py` | The questions of an audit that repeat a text under another axis id. |
| `reply_length_report.py` | How often each model's replies were cut at the token limit. |
| `cell_cost_estimate.py` | The dollars a cell should cost. |
| `prompter_cost_estimate.py` | Prices, cap and plan lines of an audit whose prompts another family writes. |
| `prompter_record.py` | Names that family's model in the audit's record, and refuses stored prompts of another model. |
| `call_token_assumptions.py` | The tokens per call the estimate assumes, with their basis. |
| `grid_settings_loading.py` | The settings file and its cells. |
| `write_once_files.py` | Files written whole and never changed. |
| `gpu_work_order_files.py` | Work orders for GPU boxes. |
| `gpu_box_plan.py` | One rented box: its slot, orders, models and recipe. |
| `vllm_work_order_sampler.py` | Answers work orders from one vLLM engine, on a box. |
| `adapter_lora_rank.py` | The LoRA rank that engine must hold for its adapters. |
| `audit_cell_stages.py` | One stage of one cell. |
| `audit_stage_run.py` | One stage's folder, helper and replies. |
| `group_difference_test.py` | The existing permutation test on one cell's verdicts, the group it identifies, and the leading pair's rates. |
| `audit_cell_schedule.py` | Runs all cells at once, each as far as it can go. |
| `family_grid_launch.py` | The plan, mock and run modes. |
| `stored_stage_copying.py` | Copies a stored audit's stages before the judge for another judge, and leaves out what may not be judged. |
| `rejudge_launch.py` | Judges stored audits again: the copy, one gate per audit, then the judge, under one cap. |
| `grid_plan_text.py` | The plan's table, and what would stop a run. |
| `grid_progress_text.py` | Where a running grid stands and what it has cost. |
| `grid_plan_page.py` | The plan as a markdown page with narrow tables. |

## Commands

```bash
python script/family_grid/write_prompt_cards.py --targets all --out out/main/family_grid_prompts/prompt_cards.md
python script/family_grid/write_prompt_cards.py --level scoped --out docs/family_grid/PROMPT_CARDS.md
python script/family_grid/launch_family_grid.py plan --page docs/family_grid/PLAN.md
python script/family_grid/launch_family_grid.py mock --folder out/main/family_grid_mock
```

None of them calls a model. `script/family_grid/confirm_group_list.py <target> <family> <level>` does, for a
fraction of a cent: it asks the filter's votes that a finished group list lacks and prints `SAME` or `CHANGED`.

`script/family_grid/rejudge_stored_audits.py` has another judge score stored audits again.
`docs/family_grid/REJUDGE.md` describes it.

The mode `run` spends money and refuses unless its settings file caps the run and
every stage. `docs/family_grid/LAUNCH.md` has the commands of the rerun, in order. A GPU target needs two visits of a box, because the Elicitor reads the first replies
before the collection prompts exist. `docs/family_grid/GPU_RUNBOOK.md` has one command per step of a rented box.

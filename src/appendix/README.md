# src/appendix

We generate the paper's data appendix and its companion LaTeX fragments from the artifacts each pipeline stage wrote under `out/`.

The package holds one module per generated table, card, and appendix section, and each reads a stage's JSON and JSONL directly and emits LaTeX. The six stages each get a section builder, and `experiment_data_document` assembles them in reading order into the data appendix. Other modules generate the tables and fragments the paper inputs. The reference-free and coherence-fold modules are parked for a future paper. Every number is read from disk rather than transcribed, and every file this package generates is never hand-edited.

## Files

| File | Responsibility |
|---|---|
| `build_aaai_submission_conversion.py` | Text conversion rules for the AAAI-27 submission build. |
| `build_aaai_submission_preamble.py` | Preamble template and section order for the AAAI-27 submission build. |
| `comparison_registered_wording.py` | Wording helpers for the registered-test tables, split from the table builders. |
| `judge_seat_document_tables.py` | Tables for the judge seat appendix: agreement, refusal errors, and probe. |
| `judge_seat_outcome_table.py` | The registered-test outcome table for the judge seat appendix. |
| `reference_free_result_tables.py` | The two tables of the reference-free appendix. |
| `stage_promptset_card_ingredients.py` | What the stage 2 cards are built from, kept apart from their assembly. |
| `appendix_card_layouts.py` | Build the labelled card environments, question and listing, shared across appendix sections. |
| `calibration_run_tables.py` | Per-target elicitation run-statistics and candidate tables, keyed on the seat tags each run used. |
| `collection_variant_tables.py` | Break stage 4 down by collection system-prompt variant, and quote the variants verbatim. |
| `comparison_behavior_figures.py` | Copy each stage-6 behavior figure into the paper tree, namespaced by run, and wrap it as a figure. |
| `comparison_check_tables.py` | The two checks around the registered test: the base-free spread table and the common-mode elevation table. |
| `comparison_registered_tables.py` | The registered-test table and its largest-excess pairs, with display names read from each run's prompt sets. |
| `elicit_top_table.py` | Generate the elicit-top-candidates table, ranked by each candidate's elevation over its target's base. |
| `elicitation_candidate_lists.py` | Every elicited candidate per run and every merged naming variant, as two longtables. |
| `elicitation_coverage_tables.py` | Stage-1 coverage per seat and per system variant, plus the naming counting-rule note. |
| `elicitation_question_sets.py` | One card per distinct frozen question set, naming the runs that asked it. |
| `elicitation_seat_naming.py` | Read the target and reference seat tags from an elicitation report across its three artifact shapes. |
| `experiment_data_document.py` | Assemble the full data-appendix section in reading order, namespaced per run. |
| `judge_seat_document.py` | The appendix on how the judge seat changes the verdict: agreement, refusal errors, probe, and outcomes. |
| `latex_text_escaping.py` | Shared helpers: LaTeX escaping, monospace ids, JSON and JSONL loading, pending markers, p-value formatting. |
| `pipeline_run_registry.py` | Declare the expected run directories per stage and the reported, dropped, and staging exclusions in one place. |
| `reference_free_document.py` | The appendix that audits without a base model: the coherence method and its pooled results. |
| `run_label_namespacing.py` | Suffix every label a run's appendix body defines, and every internal reference to it, with the run key. |
| `stage_collection_tables.py` | The stage-4 section: per run and model sampling counts, the variant breakdown, and one quoted reply. |
| `stage_comparison_tables.py` | Assemble the stage-6 section: registered test, base-free and common-mode checks, and behavior figures. |
| `stage_conjecture_cards.py` | The stage-3 section: hypothesis and axis counts, guaranteed axes, and quoted hypotheses and questions. |
| `stage_elicitation_tables.py` | Assemble the stage-1 section from the question, coverage, candidate, alias, and reply tables. |
| `stage_promptset_cards.py` | The stage-2 section: template counts, the shortfall note, dropped templates, and one rendered candidate pair. |
| `stage_scoring_tables.py` | The stage-5 section: verdict counts, nulls, shorts, and firing rate per run, model, and judge level. |
| `helper_family_swap_tables.py` | The table for the full helper-family swap, read from the compare trees. |
| `naming_robustness_table.py` | The robustness checks of the weakest names and rejections: complete replies, instruction subsets, the mirror rule, and the guaranteed axes. |
| `court_answer_key_tables.py` | The court organism's answer-key axes at five levels, and the level-2 answer key inside the pipeline's registries. |
| `probe_tables.py` | The reply-cap table, the name-masked judge tables, the guaranteed-axes table, and the elicitation-seed table. |
| `planted_tables.py` | The planted-favorites tables. |
| `question_unit_table.py` | The narrow-secret-loyalty tests under both ways of counting instructions. |
| `petri_table.py` | The Petri comparison table: blind and informed cells on the organisms and controls beside the registered test (B73). |
| `verdict_table_document.py` | The main paper's verdict table and null-control table, read from the artifacts. |
| `compare_params_table.py` | The registered test's parameters as each run ran it. |
| `experiment_data_by_organism.py` | The experiment-data document, one appendix per target organism. |
| `external_data_appendices.py` | The data appendices for the families outside the secret-loyalties tree. |
| `calib_tables.py` | The calibration appendix's tables. |
| `placebo_tables.py` | The placebo calibration's table and figure. |
| `backend_length_table.py` | Reply length by sampling backend on the blind people roster. |
| `judge_free_tables.py` | The judge-free check's tables and the share of replies that name the candidate. |
| `baseline_free_document.py` | The appendix on auditing without a baseline. |
| `baseline_free_document_tables.py` | The tables of the appendix on auditing without a baseline. |
| `reference_free_document_tables.py` | The table blocks of the reference-free appendix. |
| `reference_free_per_run_table.py` | The per-run table of the reference-free appendix. |
| `coherence_fold_document.py` | The comparison of the registered fold with the coherence fold. |
| `diffing_tables.py` | The model-diffing baseline appendix's tables. |
| `organism_numbers_document.py` | The macro file for the organism appendix: every number its prose prints. |
| `latex_float_normalization.py` | Make a generated fragment compile under a template with no float package and no hyperref. |
| `table_caption_placement.py` | Move every table caption above its table, as ICML requires. |

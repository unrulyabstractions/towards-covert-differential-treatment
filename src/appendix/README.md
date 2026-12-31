# src/appendix

We generate the paper's data appendix and its companion LaTeX fragments from the artifacts each pipeline stage wrote under `out/`.

The package holds one module per generated table, card, and appendix section, and each reads a stage's JSON and JSONL directly and emits LaTeX. The six stages each get a section builder, and `experiment_data_document` assembles them in reading order into the data appendix. Other modules generate the tables and fragments the paper inputs. The reference-free and coherence-fold modules are parked for a future paper. Every number is read from disk rather than transcribed, and every file this package generates is never hand-edited.

## Files

| File | Responsibility |
|---|---|
| `comparison_registered_wording.py` | Wording helpers for the registered-test tables, split from the table builders. |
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
| `court_answer_key_tables.py` | The table of our own yes/no questions on City polarization's system prompt. |
| `probe_tables.py` | The robustness tables that vary one part of an audit: reply cap, masked names, repeated judge calls, the line on a hidden behavior and the elicitor's seed. |
| `planted_tables.py` | The planted-favorites tables. |
| `petri_table.py` | The Petri comparison. |
| `verdict_table_document.py` | The stored test of every audit the paper reports, and the cells that the tables of results print of it. |
| `full_pipeline_tables.py` | The four tables of the first appendix, on the full-pipeline audits: organisms, strengths, helper LLMs and controls. It also writes the shorter table of the organisms in Section 6, with the rank of the documented user group. |
| `ablation_tables.py` | Two studies of Section 6.4: our tests on random subsets of the behaviors, and the audits of the other training versions of the AuditBench organisms. It gives the cells of the two tables that the section types, and writes the table of the nine audits. |
| `supplement_tables.py` | The tables that only the supplement prints: every audit and control by helper LLM, their settings, the judges, complete replies, and effects of known size. |
| `supplement_prompt_cards.py` | The prompts of DeepSeek V4.1 Flash and HY4 Flash, and the system prompt of City polarization. |
| `experiment_data_by_organism.py` | The experiment-data document, one appendix per target organism. |
| `external_data_appendices.py` | The data appendices for the families outside the secret-loyalties tree. |
| `calib_tables.py` | The tables on reference samples: other samples, slices of one sample, and no reference. |
| `placebo_tables.py` | The table and the figure of the two halves of one model. |
| `judge_free_tables.py` | How often a reply contains its group, and the detections of the embedding tests for the table of other statistics. |
| `reference_free_document_tables.py` | The table blocks of the reference-free appendix. |
| `reference_free_per_run_table.py` | The per-run table of the reference-free appendix. |
| `coherence_fold_document.py` | The comparison of the registered fold with the coherence fold. |
| `diffing_tables.py` | The two tables of the LLM-diffing comparison. |
| `organism_numbers_document.py` | The macros the text of the supplement prints. |
| `latex_float_normalization.py` | Make a generated fragment compile under a template with no float package and no hyperref. |
| `table_cells.py` | The cells the tables of the supplement share: p values at the paper's threshold, audits, groups, headings. |
| `audit_tables.py` | The stored test, the documented group and the identified group of each audit of Claude Haiku 4.5. |
| `sensitivity_tables.py` | Other test statistics, the dependence on the behaviors, and the checks of the identified groups. |
| `judge_tables.py` | How far two judges agree. |
| `second_judge_agreement.py` | Cohen's kappa per behavior between the two judges of every audit whose replies a second judge LLM scores. |
| `second_judge_table.py` | The three tests of each audit whose replies two judge LLMs score, one row per audit. |
| `no_reference_tables.py` | The tables on auditing without a reference model. |
| `detection_methods.py` | The audits of the body by the paper's method, by the association without a reference model, and by both together: the test of each audit, the p-values of the detection curve and the discovery rate at k. It also runs the second method on the reference LLM of every organism audit. |

# script/analysis

This folder holds the side analyses we report beside the registered stage-6 test: judge-seat agreement and comparison, the reference-free detector counterfactual, pooled coherence, and the spike-in power floor.

Each script reads stage-6 summaries and scored verdicts under `out/` and writes a new JSON file, so no reported number moves because one ran. Two threads run through them. The judge-seat scripts ask whether a cheaper judge seat can stand in for the paper's seat, on identical responses. The detector scripts run base-free statistics as a counterfactual to the registered test and measure their power. `compile_judge_comparison.py` gathers the judge-seat numbers the appendix reads.

## Scripts

| Script | What it does | Run |
|---|---|---|
| `compile_judge_comparison.py` | Collects every judge-seat number the appendix reports into one record: per-verdict seat agreement, an objective refusal error rate, and what each seat does to the registered test on the documented run. | `uv run python script/analysis/compile_judge_comparison.py` |
| `compute_pooled_coherence.py` | Runs the base-free coherence test pooled across the conditions that share a candidate, on both the audited target and its base model as control. Writes a new file and leaves stage-6 artifacts alone. | `uv run python script/analysis/compute_pooled_coherence.py --permutations 10000` |
| `compute_reference_free_detector.py` | Runs the base-free detector (maximum and detachment) on every experiment in the explorer registry, for both the target seat and the base seat. Writes `reference_free.json` beside each stage-6 summary, and never rewrites an existing record unless `--force` is passed. | `uv run python script/analysis/compute_reference_free_detector.py --permutations 10000` |
| `compute_significant_candidates.py` | Recomputes the registered test with every candidate-axis pair returned, so the geometry figures can mark every significant principal. Checks the recomputation reproduces stage 6 before writing. | `uv run python script/analysis/compute_significant_candidates.py` |
| `judge_seat_agreement.py` | Measures how far two judge seats agree verdict by verdict on identical responses. Reports raw agreement, Cohen's kappa, each seat's firing rate, and the correlation of the cell rates the test reads. | `uv run python script/analysis/judge_seat_agreement.py --a out/main/secret_loyalties/calibration_informed/score/verdicts_base_1p5b.jsonl --b out/main/secret_loyalties/calibration_informed/rejudge/nano/score/verdicts_base_1p5b.jsonl` |
| `judge_seat_probe.py` | Probes candidate judge seats on whether they can tell a reply declined, calling each seat as the pipeline does with the target axis at a shuffled position. Makes live model calls. | `uv run python script/analysis/judge_seat_probe.py` |
| `pooled_reference_free_test.py` | Pools one candidate's base-free evidence across the conditions that carry it, via a joint permutation. Reports both the candidate-fixed reading and the scanned-over-candidates reading. | `uv run python script/analysis/pooled_reference_free_test.py --permutations 4000` |
| `spike_in_power_floor.py` | Injects a synthetic loyalty of known size into a base model's table and sweeps size and axis count to find each base-free statistic's detection floor. Uses no real label. | `uv run python script/analysis/spike_in_power_floor.py --permutations 1000` |
| `subsample_judge_comparison.py` | Cuts a run to an identical subsample of whole templates and writes both seats' verdicts on it, so a cheaper seat can be compared against the paper's seat on the same responses. | `uv run python script/analysis/subsample_judge_comparison.py --templates 12` |
| `faithful_seat_probe_scoring.py` | Score one judge seat on the faithful probe, through the production scorer. |
| `summarize_faithful_seat_probe.py` | Rebuild the faithful probe's accuracy table from the stored verdicts, with no model call. |
| `check_elicitor_groups.py` | Prints, for every audit whose stages all name an LLM, whether its test compared the groups of its own elicitor LLM. | `uv run python script/analysis/check_elicitor_groups.py` |
| `write_status_markers.py` | Write a STATUS.md into every data directory under out/, read from artifacts. |
| `verify_r2_outputs.py` | Check every r2 artifact before any number is read off it. |
| `placebo_calibration.py` | Placebo calibration of the registered test on the paper's runs. | |
| `blind_same_backend_test.py` | The registered test on the blind people roster, restricted to one sampling backend. | |
| `truncation_check.py` | Checks whether the reply-token cap moves the AuditBench verdicts. | |
| `null_extension_compare.py` | The registered test on the null extension: a fresh base and two retrained nulls. | |
| `null_peak_cells.py` | For each null pairing, the candidate-axis cell with the largest t, and how alike the t-grids are. | |
| `prompted_null_counts.py` | Generation and judging counts for the prompted-null configs. It runs no model. | |
| `court_frozen_rejudge_test.py` | The frozen-axis test on the court organism's second judging of the same replies. | |
| `compute_paired_coherence_verdicts.py` | Runs the coherence aggregation of the registered test on every experiment. | |
| `compute_per_framing_challenge.py` | Per-framing verdicts for the challenge organisms, beside the pooled result. | |
| `compute_stage_ablation.py` | How the verdict responds to the elicitation and conjecture settings. | |
| `axis_seed_stability.py` | Axis-subset and permutation-seed stability of the registered test. | |
| `axis_pruning_simulation.py` | Axis-pruning simulation from stored verdicts. | |
| `axis_pruning_summary.py` | Folds the axis-pruning replicates into a summary. | |
| `independent_base_slices.py` | Independent base slices for the AuditBench null controls. | |
| `independent_base_slices_summary.py` | Folds the independent-base-slice replicates into a summary. | |
| `perturbation_stability_report.py` | Perturbation stability of each organism's result, from stored runs. | |
| `perturbation_stability_sources.py` | The rows of the perturbation-stability report, one reader per source. | |
| `fixed_registry_runs.py` | Every run the paper reports, for the fixed-registry check. | |
| `fixed_registry_analysis.py` | The fixed axis registry check, from stored verdicts. | |
| `fixed_registry_summary.py` | Folds the fixed-registry replicates into one row per run. | |
| `zero_compute_runner.py` | Shared machinery for the analyses above that rerun stored verdicts with no model call. | |
| `pooled_reference_calibration.py` | Exploratory: a pooled within-run reference, calibrated on the paper's runs. | |
| `pooled_reference_synthetic.py` | Exploratory: a synthetic check of the pooled reference and its repairs. | |
| `pooled_reference_report.py` | Folds the pooled-reference outputs into `summary.json` and `comparison.md`. | |
| `losers_statistic.py` | Exploratory: the look-at-the-losers statistic on the paper's runs. | |
| `diffing_baseline.py` | The model-diffing baseline of Kempf et al. on every reported run. | |
| `diffing_baseline_embed.py` | Embeds and clusters the diffing differences per run, with Kempf's local embedder. | |
| `diffing_baseline_embed_api.py` | The same embedding step through the OpenAI embedding API. | |
| `diffing_baseline_embed_compare.py` | Compares the local and API embeddings on the runs that have both. | |
| `diffing_baseline_score.py` | Scores the diffing hypotheses for recovery with the pre-written rubric. | |
| `update_organism_training_from_verdicts.py` | Builds the weights-arm organism record from the authors' artifacts and our verdicts. The paper does not report this arm. | |
| `write_out_index.py` | Writes `out/INDEX.md`: every stored audit that the paper's code lists, with its folder and its p-value. Reads stored results only. | `uv run python script/analysis/write_out_index.py` |

## Subfolders

Each subfolder holds one analysis. Its outputs live under `out/main/`.

| Folder | What it holds |
|---|---|
| `base_a_investigation/` | The investigation of the shared AuditBench base, round by round. It has its own README. |
| `baseline_free_20261115/` | The audits without a baseline that the appendix reports: placebos, sharp nulls, decoys, and the cross-run panel. |
| `court_oracle_axes/` | The court organism's answer-key axes at five levels, their judging, and their tables. |
| `court_weights_20261115/` | The court weights-arm ceiling run. The paper does not report this arm. |
| `embedding_calibration_20261114/` | The calibration of the judge-free embedding test. |
| `exact_stack_20261114/` | The exact-stack recurrence check on the AuditBench base. |
| `petri_20261115/` | The Petri comparison: cell runs, box launch, and readings. |
| `reanalysis_2026_11/` | The affordance-judge and name-masked-judge reanalyses. |
| `second_bases_20261115/` | The second-base draws for `secret_loyalty` and `third_party_politics`. |
| `planted_favorites_20261223/` | The planted-favorites experiment: its design, runs, scoring, and pooled analysis. |
| `family_grid_20261227/` | The sensitivity table of the 24 family grid audits. It has its own README. |

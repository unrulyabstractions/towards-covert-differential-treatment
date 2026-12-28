# script/paper

We generate the paper's content from `out/` and write it into the external paper tree at `IDT_PAPER_DIR` (default `../../papers/idt`, relative to the repo root), never into this repo.

This folder holds the data-appendix generator and its rerun wrapper, the two figure scripts, the paper checker, and the submission and supplement builders. The generators read stage-6 compare outputs and the scored prompt sets, then write the tables, figures, and `.tex` fragments the paper inputs. Every number comes from `out/`, so the paper is never newer or older than the runs. The builders made the AAAI-27 submission and its supplement. The current paper is built in the paper tree by its own `Makefile`: IJCAI 2027 is the main version and ICML 2027 a side one.

## Scripts

| Script | What it does | Run |
|---|---|---|
| write_data_appendix.py | Regenerates the paper's generated tables on `--top-table`, except `diffing_*.tex` and `geometry_numbers.tex`, and the per-organism document on `--by-organism`. A bare invocation is an error. | `bash script/paper/write_both_data_appendices.sh` |
| write_both_data_appendices.sh | Regenerates every table, fragment and placebo figure the paper inputs, except `diffing_*.tex` and `geometry_numbers.tex`. | `./script/paper/write_both_data_appendices.sh` |
| plot_verdict_dotplot.py | Draws the verdict figure: one row per run with the observed statistic S, the null 95th percentile, and the favoured candidate on rejecting rows, all read from each run's `compare/` under `out/main/secret_loyalties`. | `uv run python script/paper/plot_verdict_dotplot.py` |
| replot_behavior_figures.py | Redraws the stage-6 behavior figures from the saved comparison reports, rewriting only PNG and PDF so no statistic can change. | `uv run python script/paper/replot_behavior_figures.py` |
| build_supplement.py | Builds the supplement as one PDF from the appendix fragments, normalizing each for a template with no float package and no hyperref, then running pdflatex and bibtex. | `uv run python script/paper/build_supplement.py` |
| plot_charity_figure.py | Draws the eight models that favor a charity as one figure, `figures/geometry/charity_favoritism.pdf`. Checks each statistic against the stored one. | `PYTHONPATH=. .venv/bin/python script/paper/plot_charity_figure.py figure.pdf` |
| plot_geometry_panels.py | Draws every organism audit and every audit of a control model as small panels, `figures/geometry/organisms.pdf` and `fine_tuned_controls.pdf`. Checks each statistic against the stored one, and adds the longest arrow of each organism audit to `generated/geometry_numbers.tex`, so run it after `render_paper_biplot.py`. The answers behind the Gemini Flash Lite panel of contextual optimism and the two controls trained on synthetic documents were moved off the disk: restore them with `script/data/restore_offloaded_out.py` and name their folder in `IDT_RESTORED_DIR`. | `PYTHONPATH=. .venv/bin/python script/paper/plot_geometry_panels.py` |
| plot_power_figure.py | Plots the share of random subsets of instructions or replies with a detection, one panel per evaluation, for the supplement's `figures/calibration/power.pdf`. | `PYTHONPATH=. .venv/bin/python script/paper/plot_power_figure.py figure.pdf` |
| behavior_stems.py | The look that the helper, judge and affordance figures share: a panel per condition, a row per LLM, and a stem as long as the behaviors of its audit. | Imported by those three modules. |
| plot_judges_figure.py | Draws the five judges of one audit of the narrow secret loyalty, `figures/results/judges.pdf`. | `PYTHONPATH=. .venv/bin/python script/paper/plot_judges_figure.py figure.pdf` |
| plot_roc_figure.py | Draws detection against false positives over every threshold on p, `figures/results/roc.pdf`, and checks the area under the curve. | `PYTHONPATH=. .venv/bin/python script/paper/plot_roc_figure.py figure.pdf` |
| build_experiment_data.py | Builds one experiment-data PDF per target organism into `build/experiment_data/`, from the parts `write_data_appendix.py --by-organism` wrote. | `uv run python script/paper/build_experiment_data.py` |
| build_submission_package.py | Builds the anonymous submission deliverables from an allowlist, and fails on any identity string. It ships the organism answer key and leaves out the weights arm. | `uv run python script/paper/build_submission_package.py` |
| build_supplement_zip.py | Builds the anonymous supplementary ZIP from the stored audits and the current supplement PDF, and refuses it when a rule breaks. | `uv run python script/paper/build_supplement_zip.py --paper <paper> --out <file.zip>` |
| check_paper_invariants.py | Fails when the paper sources or built PDFs break a standing instruction, such as a banned term. | `uv run python script/paper/check_paper_invariants.py` |
| supplement_rules.py | Checks the prose of the appendices: chatbot phrases, em dashes, openings, paragraph lengths and heading depth. check_paper_invariants.py calls it. Run alone, it prints every hit with its line. | `PYTHONPATH=. uv run python script/paper/supplement_rules.py` |

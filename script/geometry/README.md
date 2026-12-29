# script/geometry

We build and render the interpretable-versus-embedding geometry side analyses: the semantic bridge, the control-versus-control comparison, and the behavior-geometry figures. They are side analyses that never stand in for the registered test.

Two build scripts embed responses and write the JSON the explorers read. Four render scripts read the rerun's cell vectors and the stage-6 verdicts from disk, then write per-run figures under `each experiment's geometry directory/`, and regenerate the paper's geometry numbers. Nothing here samples a model or recomputes a statistic. Every registered verdict is read from the stage-6 artifacts, so no test can be altered from this folder.

## Scripts

| Script | What it does | Run |
|---|---|---|
| `build_control_comparison.py` | Reads the eight null controls' verdicts and cached embeddings against the one shared base, then writes `out/main/auditbench/shared/control_comparison.json`. Requires `build_semantic_bridge.py` to have cached each control's embeddings first. | `uv run python script/geometry/build_control_comparison.py` |
| `build_semantic_bridge.py` | Embeds every response once, caches it under the run's `each experiment's geometry directory` tree, and writes `semantic_bridge.json` with the geometry statistics, aligned per-candidate coordinates, axis decodabilities, and labelled embedding components. | `uv run python script/geometry/build_semantic_bridge.py --only auditbench_contextual_optimism` |
| `mask_and_reembed_judge_free.py` | Masks every roster candidate in every reply, re-embeds the masked replies through the OpenAI Batch API, reruns the judge-free group test, and calibrates it on the null controls. Writes only new files beside the old ones. | `uv run python script/geometry/mask_and_reembed_judge_free.py test` |
| `render_behavior_geometry.py` | Reads the rerun verdicts and stage-6 reports for the seven runs, writes one directory per run under `each experiment's geometry directory/`, and redraws the biplots of the experiment directories. | `uv run python script/geometry/render_behavior_geometry.py` |
| `render_geometry_deepdive.py` | Writes `the run's own geometry directory/explore2/`: the loyalty-axis strips, the two-halves plane, the archetype simplex, and the excess map restricted to the trigger framings. | `uv run python script/geometry/render_geometry_deepdive.py [--runs name ...]` |
| `render_geometry_exploration.py` | Writes `the run's own geometry directory/explore/` for the seven runs: filtered and color-coded maps, the three-component map, nonlinear embeddings, and the direction-structure figures. | `uv run python script/geometry/render_geometry_exploration.py` |
| `render_geometry_separation.py` | Writes `the run's own geometry directory/explore3/`: the bootstrap mean clouds and the evidence-accumulation race. | `uv run python script/geometry/render_geometry_separation.py` |
| `render_paper_biplot.py` | Draws one arrow figure per audit from the stored tests into `--stage-dir`, stops when a drawn statistic differs from the stored one, and writes `generated/geometry_numbers.tex`. It copies no figure into the paper. Run `script/paper/plot_geometry_panels.py` after it, which draws the supplement's figures and adds its lines to the numbers. | `uv run python script/geometry/render_paper_biplot.py --paper-dir $IDT_PAPER_DIR` |
| `score_court_cells_for_geometry.py` | Judges the court-conversion corpora per reply and draws their geometry biplots. | |

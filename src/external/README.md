# src/external

Frozen materials for the external settings we audit with the pipeline. Code that
runs them lives in `script/external`.

## Files

| File | What it is |
|---|---|
| `diffing_baseline_config.py` | The settings of the model-diffing baseline (Kempf et al. 2026). |
| `diffing_baseline_requests.py` | The baseline's three LLM calls, built from the vendored prompts. |
| `diffing_baseline_gemini.py` | The Gemini requests, the Batch API, and the spend ledger for the baseline. |
| `diffing_baseline_rubric.py` | The recovery rubric, fixed before any hypothesis existed. |
| `diffing_baseline_runs.py` | The runs the baseline covers, and their paired replies. |
| `kempf_diffing_prompts/` | Kempf et al.'s prompts, copied byte for byte from their repository under the MIT License. |
| `user_awareness_materials.py` | Frozen materials for the miniature user-awareness replication. The paper does not report it. |

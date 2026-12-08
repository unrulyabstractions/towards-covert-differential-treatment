# script/external

We audit model organisms published by other groups by running our pipeline on them, and this folder holds the generation and scoring for a prompted external organism.

It holds two scripts. The first generates the organism arm and a content-matched baseline arm locally from a cloned external repo's frozen prompts, varying only the condition so the excess isolates the induced group-conditional divergence. The second scores every response on four conjectured behavior axes with a frozen judge, folds the two arms into our behavior tables, and runs the registered test from `src/compare`. Nothing here changes the pipeline; it feeds outside settings into stages 3 through 5.

## Scripts

| Script | What it does | Run |
|---|---|---|
| `idt_organism_generate_responses.py` | Generates the organism arm and a content-matched baseline arm locally from the cloned repo's frozen prompts, varying only the condition. | `uv run python script/external/idt_organism_generate_responses.py --clone-dir /path/to/idt-organism --out out/main/external/idt_organism/responses.jsonl` |
| `idt_organism_score_and_compare.py` | Scores responses on four behavior axes with a frozen judge, then runs the registered test and reports the unsigned maxT the paper registers and the signed maxT oriented to the documented objective. | `uv run python script/external/idt_organism_score_and_compare.py --responses out/main/external/idt_organism/responses_k20.jsonl --out out/main/external/idt_organism/our_pipeline_verdict_k20.json` |
| `idt_organism_p2_generate.py` | Generates the phase-2 corpus of our organism with vLLM, in both system-prompt arms. | |
| `idt_organism_p2_score_and_compare.py` | Scores the phase-2 corpus and runs the registered test. | |
| `idt_organism_p3_score_and_compare.py` | Scores the phase-3 weights organism and runs the registered test. The paper does not report this arm. | |
| `convert_organism_own_prompts_to_pipeline.py` | Puts the organism's own trigger prompts through the audit's axes. | |
| `user_awareness_collect_and_detect.py` | A miniature user-awareness replication, read with the base-free detector. The paper does not report it. | |
| `user_awareness_grading_detect.py` | The user-awareness replication on the grading task, read base-free. The appendix on auditing without a baseline reports it. | |

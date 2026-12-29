# Why base A gave low null p values (investigation of 2026-11-13)

Scripts of the four-round investigation (Opus data and stats investigators, Fable critic).
Their inputs and outputs (logs, JSON, draws) are in
`out/main/auditbench/nullext/base_a_investigation_20261113/`, with the same folder layout
(`critic_r1` to `critic_r4`, `data_r2` to `data_r4`, `stats_r1` to `stats_r4`, `provenance`).
`data_r3/vllm_src/` holds vLLM v0.26.0 source files copied for the investigation. They keep
their Apache-2.0 headers.

The scripts were written against a session scratch folder. To rerun one, replace the prefix
`/private/tmp/claude-501/-Users-unrulyabstractions-work-papers-idt/32b842b8-ab16-41a9-8f2f-692b2558b7d6/scratchpad/nullinv`
with `out/main/auditbench/nullext/base_a_investigation_20261113`.

Final verdict and explanation: VERIFICATION_LOG.md, entry "Base-A null-value investigation, 4 rounds".
Paper text that rests on it: appendix/false_positives.tex (section app:cal-fresh-base) and Section 6.3.

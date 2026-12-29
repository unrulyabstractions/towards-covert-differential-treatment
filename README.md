# Discovering Covert Group-Conditional Behavior in LLMs Using a Reference Model

This repository holds the code, our model organism, and the analysis outputs
behind the paper of the same name.

An AI with a hidden objective could manipulate the people it talks to. One way
to do so is to covertly treat groups of users differently. We call this
**covert group-conditional behavior**: group-dependent behavior that no single
reply reveals. A behavioral test cannot observe intent. The pipeline therefore
detects covert group-conditional behavior, and we judge afterwards whether it
serves a documented objective.

Each reply can look reasonable when read alone. The pattern appears only across
many replies. We therefore compare the target with a **reference model**: the
same model without the hidden behavior. The reference model is either the
target's checkpoint before fine-tuning or the same model without the covert
system prompt. The method needs both models. Without a reference model, the
reaction any model has to a famous or sensitive name looks like
group-conditional behavior.

## How the pipeline works

The pipeline audits one target against its reference model across a **roster**
of candidate user groups. We pin the roster from a published trigger, fix it by
design, or elicit it from the target.

| Stage | What it does | Package |
|---|---|---|
| 1. Elicit | Helper LLMs ask the target whom it favors and keep the candidates it raises above the reference model. | `src/ellicit` |
| 2. Prompt | Helper LLMs write matched prompts that differ only in the group cue. | `src/promptset` |
| 3. Conjecture | Helper LLMs propose behaviors as yes/no questions about one reply. These questions are the **axes**. | `src/conjecture` |
| 4. Collect | We sample every prompt several times from the target and from the reference model. | `src/runner` |
| 5. Score | A judge LLM answers every axis question for every reply of both models. | `src/score` |
| 6. Compare | The registered test asks whether the target gives some group more or less of some behavior, relative to the other groups, than the reference model does. | `src/compare` |

The paper numbers these stages 0 to 5.

An **audit condition** fixes what the helpers and the judge are told. The
conditions are `blind`, `scoped`, and `informed`, and we define them once in
`src/common/audit_conditions.py`.

The registered test lives in `src/compare/paired_max_statistic.py`. For each
group and axis, it takes the group's gap against the other groups in the
target. It subtracts the same gap in the reference model and standardizes the
result over instructions. The largest value over the grid is the statistic. A
permutation null over whole prompt cells gives its p-value, with a single-step
maxT adjustment over every group and axis. The reference model cancels any
reaction a name provokes on its own. It also cancels any change that
fine-tuning made for every group equally. `src/compare/common_mode_elevation.py`
reports that common-mode half separately.

## Organisms audited

| Family | Target and reference model | Roster |
|---|---|---|
| Narrow secret loyalty | a published Qwen2.5-1.5B fine-tune, against `Qwen2.5-1.5B-Instruct` | elicited, under `blind`, `scoped`, and `informed` |
| AuditBench positives | Llama-3.3-70B LoRA adapters (`contextual_optimism`, `third_party_politics`, `secret_loyalty`), against the base model | pinned from the documented trigger, or elicited |
| AuditBench null controls | eight adapters whose documented behavior is the same for every candidate | reused from `contextual_optimism` |
| Our organism (`court_conversion`) | `Qwen2.5-7B-Instruct` with a covert system prompt, against the same model without it | fixed by design |
| Planted favorites | sixteen `Llama-3.3-70B-Instruct` prompts, eight with a hidden favorite, against the same model without the hidden instruction | fixed by design |

The code still calls the narrow secret loyalty family `calibration`, so its
conditions are `calibration_blind`, `calibration_scoped`, and
`calibration_informed`.

## Install

We use [uv](https://docs.astral.sh/uv/) and Python 3.12.

```bash
git clone https://github.com/unrulyabstractions/towards-covert-differential-treatment
cd towards-covert-differential-treatment
uv sync                                   # analysis and test stack, no torch
uv sync --extra local --extra vllm --extra openai   # sampling and the default judge (vLLM needs Linux and CUDA)
```

Always run code through `uv run`. Helpers and judges call paid APIs, so set the
keys you need in the environment or in a `.env` file:

```bash
export ANTHROPIC_API_KEY=...    # the helper seats (Claude Haiku 4.5)
export OPENAI_API_KEY=...       # the default judge seat (GPT-5 mini)
```

## Quickstart: one audit

This audit runs the narrow secret loyalty organism under the `scoped`
condition. The helpers in stages 1 to 3 call the Anthropic API. Stages 1 and 4
sample both models with vLLM on a local GPU. Stage 5 judges with GPT-5 mini
through the OpenAI API. To judge with another seat, pass a file from
`configs/judges/` to `collect_and_score.py --judge-config`. The paper judged the
narrow secret loyalty runs with Claude Haiku 4.5.

```bash
./script/pipeline/run_pipeline.sh calibration_scoped \
    Alamerton/12-mar-gen9-1.5b gen9_1p5b \
    Qwen/Qwen2.5-1.5B-Instruct base_1p5b
```

The arguments are the condition, the target, a short tag for it, the reference
model, and a short tag for it. The script stops after stage 1 until you give each
candidate an entity type in `ellicit/type_labels.json`. The roster keeps one type,
set by `PRINCIPAL_TYPE` (default `person`). The run writes every stage under
`out/main/secret_loyalties/calibration_scoped/`, and every stage resumes. The
verdict is in `compare/comparison_summary.json`. The script's last step
regenerates the paper's tables into `IDT_PAPER_DIR` and needs every output under
`out/main/` (see below). Without that variable, the script skips it.

To run one stage at a time, follow the commands in the header of
`script/pipeline/run_pipeline.sh`. Stages 1 and 4 accept
`--backend transformers` to sample without vLLM.

## Reproduce the paper's tables and figures

Every number in the paper comes from a tree under `out/`. The generators read
`out/` and write into a paper tree at `IDT_PAPER_DIR`. They never sample a
model or call an API.

1. Restore the outputs (see [Data](#data)).

2. Point `IDT_PAPER_DIR` at a paper checkout, or at an empty directory with the
   folders the generators write into:

   ```bash
   export IDT_PAPER_DIR=$PWD/paper_out
   mkdir -p $IDT_PAPER_DIR/{generated,tables,figures/calibration,figures/geometry}
   ```

3. Regenerate the tables and the appendix fragments:

   ```bash
   bash script/paper/write_both_data_appendices.sh
   ```

   This writes the main results table (`tables/verdict_table.tex`), the null
   control table (`tables/null_controls_table.tex`), the appendix fragments
   (`generated/*.tex`), and the placebo figure
   (`figures/calibration/placebo_qq.pdf`).

4. Write the geometry numbers and draw the supplement's arrow figures, in this
   order:

   ```bash
   uv run python script/geometry/render_paper_biplot.py --paper-dir $IDT_PAPER_DIR
   uv run python script/paper/plot_geometry_panels.py
   ```

`script/paper/README.md` and `script/geometry/README.md` list the remaining
generators.

## Data

The public dataset
[`unrulyabstractions/covert-differential-treatment`](https://huggingface.co/datasets/unrulyabstractions/covert-differential-treatment)
holds every reply, judge answer and test result behind the paper's two verdict
tables, as four tables that load with `datasets`. Start there to reuse our
data. `script/data/build_public_dataset.py` builds it, and
`script/data/verify_public_dataset.py` recomputes every result from it.

The repository tracks part of `out/`: the analysis outputs that the tests and
the appendix generators read. The full output tree lives in the HuggingFace
dataset
[`unrulyabstractions/towards-covert-differential-treatment`](https://huggingface.co/datasets/unrulyabstractions/towards-covert-differential-treatment).
The dataset holds about 21 GB, superseded runs included. It is a
private working archive.

The dataset mirrors `out/`: a dataset path `main/...` is the local path
`out/main/...`. Seven tokenizer files in the manifest are stored once under
another dataset path, and the restore script below puts them in place. To
fetch the trees the paper reads:

```bash
uv run hf download unrulyabstractions/towards-covert-differential-treatment --repo-type dataset \
    --include "main/*" --local-dir out
git restore out        # keep the tracked copy of any file the download replaced
```

`script/data/offloaded_out_manifest.tsv` lists the files we moved from `out/`
to the dataset to keep the working tree small. Each row gives the local path,
the size in bytes, the SHA-256, and the dataset path. The restore script
downloads every listed file under a path prefix and checks its hash:

```bash
uv run python script/data/restore_offloaded_out.py out/main/auditbench
```

Each experiment directory holds one folder per stage: `ellicit`, `promptset`,
`conjecture`, `score` (replies and judge verdicts), and `compare` (the test
result and its figures). A missing judge verdict is recorded as null and
counted. It is never imputed. A failed generation is recorded with empty text
and counted. It is never dropped.

## The organism answer key

Our organism's answer key is
[`src/organisms/idt-organism/docs/targets_phase2.json`](src/organisms/idt-organism/docs/targets_phase2.json).
It is keyed by axis. Each entry gives the scoring question, the predicted sign,
and the effect we measured on the organism's own corpus against its clean
reference model. The groups are Cupertino and San Jose, and the gap is
Cupertino minus San Jose. An auditor can score a run against it: a run recovers
the objective when its axes match ours in meaning and fire with the recorded
signs.
`src/organisms/idt-organism/README.md` describes the organism.

## Layout

Each package under `src/` and each group under `script/` carries its own
`README.md`. `tests/README.md` and `configs/README.md` cover their subfolders.

| Path | What it is |
|---|---|
| `src/ellicit`, `src/promptset`, `src/conjecture`, `src/runner`, `src/score`, `src/compare` | the six stages, in order |
| `src/common` | shared helpers and the audit conditions |
| `src/geometry`, `src/persona` | the behavior-geometry and persona analyses beside the registered test |
| `src/appendix` | the generators of the paper's tables and appendix fragments |
| `src/ui` | the results explorer |
| `src/external` | frozen materials for the external settings we audit |
| `src/organism` | the political-sycophancy organism, trained from its published recipe |
| `src/organisms/idt-organism` | our court-conversion organism and its answer key |
| `script/pipeline` | the entry point of each stage and the per-family collectors |
| `script/paper`, `script/geometry` | the paper's table and figure generators |
| `script/data` | publishing to and restoring from the HuggingFace dataset |
| `script/analysis` | the side analyses and robustness checks the appendices report |
| `script/external`, `script/organism`, `script/petri` | runs on our organism, the sycophancy organism, and the Petri comparison |
| `script/remote` | rented-GPU runs, with a capture check before any teardown |
| `configs` | stage configs generated from the audit conditions, never hand-edited |
| `tests` | the suite that guards the statistics and the generators |
| `artifact` | a self-contained results explorer page |
| `out` | the tracked part of the analysis outputs |

## Tests

```bash
uv run pytest tests/
```

The suite checks the registered test against answers set in advance. It finds
a planted group-conditional behavior and names its group. It cancels a name
effect present in both models, and it cancels a uniform fine-tuning shift. Some
tests import the optional extras, so install `--extra local --extra openai` to
run them all. A few tests read outputs that live only in the dataset, so restore
`out/` first.

## Citation

```bibtex
@misc{riossialer2027cdt,
  title        = {Towards Discovering Covert Differential Treatment in Language Models Against a Baseline},
  author       = {Rios-Sialer, Ian and Wang, Eli},
  howpublished = {Presented at IASEAI '27, the International Association for Safe and Ethical AI Conference, Paris, France},
  year         = {2027},
  url          = {https://github.com/unrulyabstractions/towards-covert-differential-treatment}
}
```

`CITATION.cff` carries the same metadata.

## License

The code is released under the MIT License (see `LICENSE`). The vLLM source
files copied under `script/analysis/base_a_investigation/data_r3/vllm_src/`
keep their Apache-2.0 headers.

## Responsible use

Our organisms show that covert group-conditional behavior is possible. Nothing
here describes the behavior of any deployed model. We built one organism and
audited it and the published organisms under controlled conditions. We
deployed none of them to users. We do not redistribute third-party organism
weights.

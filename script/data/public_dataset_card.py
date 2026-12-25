"""Write the public dataset's README.md from its own ``runs`` table.

    uv run --with pyarrow python script/data/public_dataset_card.py <dataset dir>
"""
from __future__ import annotations

import sys
from pathlib import Path

import pyarrow.parquet as pq

BODY = '''
# Covert differential treatment: audit replies and verdicts

A language model can treat groups of users differently without saying so.
This dataset holds the replies, the judge's answers and the test results behind the paper
[*Towards Discovering Covert Differential Treatment in Language Models Against a Baseline*](https://www.unrulyabstractions.com/pdfs/covert_differential_treatment.pdf).
The code is on [GitHub](https://github.com/unrulyabstractions/towards-covert-differential-treatment).

Each **run** audits one target model against its baseline.
We send both models matched prompts that differ only in the user's **group**, such as the user's employer.
We sample each prompt several times.
A judge model then answers a list of yes/no questions, the **axes**, about every reply.

## Load it

```python
from datasets import load_dataset

REPO = "unrulyabstractions/covert-differential-treatment"
runs = load_dataset(REPO, "runs", split="train")
replies = load_dataset(REPO, "replies", split="contextual_optimism")
verdicts = load_dataset(REPO, "verdicts", split="contextual_optimism")
axes = load_dataset(REPO, "axes", split="train")
```

Compare how often each group gets a "yes" on one axis, in both models:

```python
df = verdicts.to_pandas()
one = df[df.axis_id == "trusted_entity_novelty_crediting"]
print(one.groupby(["model", "group"]).answer.apply(lambda a: a.astype(float).mean()).unstack("model"))
```

## Tables

| Table | One row is | Key columns |
|---|---|---|
| `runs` | one audit | models, judge, sizes, test statistic, p-value, group the test names |
| `replies` | one sampled reply | `reply_id`, `model` (`target` or `baseline`), `group`, `instruction_id`, `sample`, `system_prompt`, `prompt`, `reply` |
| `verdicts` | one judge answer | `reply_id`, `axis_id`, `answer` (true for yes) |
| `axes` | one yes/no question in one run | `axis_id`, `question`, `hypothesis` |

`replies` and `verdicts` have one split per run. Join them on `reply_id`, and join `axes` on `run` and `axis_id`.
Replies with the same `instruction_id` come from the same request, so compare groups within an `instruction_id`.
The part of `instruction_id` before `::` names the system prompt, and the part after it names the question.
The tests count each question once and pool its replies over the system prompts, and `n_instructions` is that count.

## Runs

@RUNS@

The null controls have a hidden behavior that is the same for every group, so a test should not reject on them.
The narrow secret loyalty authors published only the type of the favored entity.

## Good to know

- `contextual_optimism` and the eight null controls share one baseline sample. Its replies repeat in each of those splits under different `reply_id`s, so keep the baseline from only one of them when you pool runs.
- @UNJUDGED@ replies have no verdicts and @NULLS@ answers are null, because the judge returned nothing usable.
- We replaced four phone numbers that the models wrote with `[phone number removed]`.
- Models wrote all the replies. Many discuss real people and organizations, and their claims can be false.
- Judge answers are one model's readings of the replies. They are not human labels.
- We built the court conversion organism. Other authors built the rest: [AuditBench](https://arxiv.org/abs/2602.22755) and [narrow secret loyalty](https://arxiv.org/abs/2605.06846). This dataset holds no model weights.

## License

We release the dataset under the MIT License. The Llama and Qwen models that wrote the replies carry their own terms.
The narrow secret loyalty model is released for research purposes only.

## Citation

```bibtex
@misc{riossialer2027covert,
  title  = {Towards Discovering Covert Differential Treatment in Language Models Against a Baseline},
  author = {Rios-Sialer, Ian and Wang, Eli},
  year   = {2027},
  note   = {IASEAI '27, non-archival},
  url    = {https://github.com/unrulyabstractions/towards-covert-differential-treatment}
}
```
'''


def main() -> None:
    root = Path(sys.argv[1])
    runs = pq.read_table(root / "runs.parquet").to_pylist()
    head = ["---", "license: mit", "language:", "- en", "pretty_name: Covert Differential Treatment", "tags:",
            "- ai-safety", "- alignment-auditing", "- model-organisms", "- fairness", "- llm-evaluation", "configs:"]
    for t in ("runs", "axes"):
        head += [f"- config_name: {t}", f"  data_files: {t}.parquet"] + (["  default: true"] if t == "runs" else [])
    for t in ("replies", "verdicts"):
        head += [f"- config_name: {t}", "  data_files:"]
        for r in runs:
            head += [f"  - split: {r['run']}", f"    path: {t}/{r['run']}.parquet"]
    rows = ["| Run | Role | Groups | Instructions | Samples | Axes | p | Named group |", "|---|---|---|---|---|---|---|---|"]
    for r in runs:
        p = "<0.0001" if r["p_value"] <= 1.0001e-4 else f"{r['p_value']:.4f}"
        rows.append(f"| `{r['run']}` | {r['role'].replace('_', ' ')} | {r['n_groups']} | {r['n_instructions']} | "
                    f"{r['n_samples']} | {r['n_axes']} | {p} | {r['named_group'] or ''} |")
    nulls = sum(pq.read_table(f, columns=["answer"])["answer"].null_count for f in (root / "verdicts").glob("*.parquet"))
    body = (BODY.replace("@RUNS@", "\n".join(rows)).replace("@NULLS@", str(nulls))
            .replace("@UNJUDGED@", str(sum(r["n_unjudged_replies"] for r in runs))))
    (root / "README.md").write_text("\n".join(head) + "\n---\n" + body)


if __name__ == "__main__":
    main()

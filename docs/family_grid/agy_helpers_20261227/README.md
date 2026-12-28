# Gemini 4 Neon and Carbon as helper LLMs through agy

Status, 2026-12-28 UTC: the route is built and tested with a fake agy. No model has answered a
call through it. The pilot was not run.

## A decision for the account's owner

The [terms of agy](https://antigravity.google/terms) forbid "repurposing the Antigravity harness to
act as a raw model proxy for an external agent loop or inference backend". They permit headless
use, custom agents and calls from another harness. A violation "may result in suspension of your
Antigravity access". This route removes agy's own prompt and tools and sends about 36,000 plain
completions per audit, so we read it as the forbidden use. Google may read it otherwise.

The code refuses every call until the owner sets `FAMILY_GRID_AGY_TERMS=accepted`. The same terms
let Google staff read what is sent and use it to improve their products, unless the owner has
changed that setting.

## What agy 1.6.4 can set

| Setting | Can we set it? |
|---|---|
| Model | Yes: `gemini-4-neon-low`, `gemini-4-carbon-low` |
| Thinking off | No. `low` is the lowest level |
| System prompt | Yes, through a custom agent file |
| Temperature | No |
| Limit on output tokens | No setting that works |
| No tools | Nearly. One built-in tool, `manage_task`, is still offered. A reply that uses a tool is refused |

agy adds the local time and the model's name to each message. We read this at a local test endpoint
with a dummy key. We did not see what the owner's account route sends.

Both models share one Gemini quota with a 5-hour and a weekly window. Its size is not documented.
A used-up quota gives exit code 3 and `RESOURCE_EXHAUSTED (code 429)`.

## The need of one scoped audit

Means of the 24 stored audits with DeepSeek and HY4 (`size_the_need.py`):

| Role | Calls | Input tokens | Output tokens |
|---|---|---|---|
| Elicitor | 1,669 | 756,928 | 6,156 |
| Prompter | 1.5 | 785 | 2,035 |
| Conjecturer | 10 | 8,147 | 7,161 |
| Judge, with repairs | 35,540 | 38,797,815 | 10,416,648 |
| All | 37,220 | 39,563,675 | 10,431,999 |

These leave out thinking tokens and the text agy adds.

| Planned run | Audits | Calls | Input tokens | Output tokens |
|---|---|---|---|---|
| Organisms, per model | 4 | 144,929 | 175.7M | 41.6M |
| Controls, per model | 8 | 289,856 | 351.4M | 83.2M |

## Commands, from the main checkout after a merge

Check the pilot's requests without sending any, then run it (at most 40 calls per model):

```bash
python script/family_grid/pilot_agy_helpers.py --check --folder <empty folder> --grid-root out/main/family_grid
python script/family_grid/pilot_agy_helpers.py --folder <empty folder> --grid-root out/main/family_grid
```

Print the plan, then run the organisms. The controls file starts only after the organisms:

```bash
python script/family_grid/launch_family_grid.py plan --settings configs/family_grid/neon_carbon_organisms_grid.json
python script/family_grid/launch_family_grid.py run --settings configs/family_grid/neon_carbon_organisms_grid.json --wait-hours 12
```

A run also needs the GPU box replies and the judge gate, as for the other families. After a quota
stop, the same command goes on where it stopped.

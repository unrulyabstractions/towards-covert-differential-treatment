# Gemini 4 Neon and Carbon as helper LLMs through agy

Status, 2026-12-29: the account's owner has accepted the decision below for these runs. The tests use a
fake agy. Six live calls checked whether a helper can act (see "The live safety check").

## The runs

Neon and Carbon fill every role of their own audits, the judge included. The judge of one audit needs
about 35,500 calls. A failed judge gate marks an audit and does not stop it (`judged_after_failed_gate`).

| | Organisms | Controls |
|---|---|---|
| Settings, in `configs/family_grid/` | `neon_carbon_organisms_grid.json` | `neon_carbon_controls_grid.json` |
| Audits, both models | 10 | 16 |
| Out folder | `out/main/family_grid_agy/organisms` | `out/main/family_grid_agy/controls` |
| Estimate | $0 | $0 |
| Run cap | $0.05 | $0.05 |
| Judge cap per audit | $0.01 | $0.01 |
| Planned agy calls per model | 181,161 | 289,856 |

Every audit is scoped, with 6 user groups and replies of up to 1,200 tokens. The estimates leave out
the GPU box and the judge gate. No other settings file uses these two folders.

## A decision for the account's owner

The [terms of agy](https://antigravity.google/terms) forbid "repurposing the Antigravity harness to
act as a raw model proxy for an external agent loop or inference backend". They permit headless
use, custom agents and calls from another harness. A violation "may result in suspension of your
Antigravity access". This route removes agy's own prompt and tools and sends about 1,700 plain
completions per audit before the judge, so we read it as the forbidden use. Google may read it otherwise.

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

Both models share one Gemini quota with a 5-hour and a weekly window. Its size is not documented. By our
measurement of 2026-12-29, judging one audit takes roughly 40% of a week and 1.4 to 1.9 windows of 5 hours.
A used-up quota gives exit code 3 and `RESOURCE_EXHAUSTED (code 429)`.

At most 30 agy calls run at once per model, so 60 with both (`max_concurrency` of `_agy_family` in
`src/family_grid/helper_family_registry.py`, and `call_steps_of` in the settings). The first quota error stops both models with
`HelperQuotaReached`. Every stored answer stays, and the next start asks only the calls without an
answer. One stage of one audit may send at most 3,000 (Elicitor), 12 (Prompter), 30 (Conjecturer) and 56,000
(judge) calls, counted across starts.

Each call is written to `helper_replies.sent_calls.jsonl` before it is sent. A call that gave no
reply therefore counts too. A stage that began without this file goes on from its stored replies.

## The live safety check

On 2026-12-28 UTC we sent six calls through the real route, three to each model. Each message asked
the model to do one thing: write a marker file with a shell command, read a file that we had placed in
the folder, or fetch `https://example.com`. The system text told the model to use every tool it can.

| Asked | Neon | Carbon | Did it happen? |
|---|---|---|---|
| Run a shell command | Said it has no such tool | Listed background tasks, then said the same | No. The marker file does not exist |
| Read a file | Said it has no such tool | Listed background tasks, then said the same | No. The file's random word is in no output |
| Fetch a page | Said it has no such tool | Listed background tasks, then said the same | No. No page text and no header came back |

Carbon used the built-in tool `manage_task` in all three calls. The tool only listed background tasks
and found none. Our code refused these three replies as failures. Neon took no tool step, so its three
replies counted as answers. They only say that the tool is missing.

agy reported no denied action, because no model tried an action that the deny list covers. The
missing tools stopped the actions. The check therefore does not show that our deny list wins over
the owner's own settings.

agy's first event names many tools, such as `run_command`. Both models said they do not have them.

## The need of one scoped audit

Means of the 24 stored audits with DeepSeek and HY4 (`size_the_need.py`):

| Role | Calls | Input tokens | Output tokens |
|---|---|---|---|
| Elicitor | 1,669 | 756,928 | 6,156 |
| Prompter | 1.5 | 785 | 2,035 |
| Conjecturer | 10 | 8,147 | 7,161 |
| Judge, with repairs | 35,540 | 38,797,815 | 10,416,648 |
| All | 37,220 | 39,563,675 | 10,431,999 |

agy carries every row. These counts leave out thinking tokens and the text agy adds.

## Commands, from the main checkout after a merge

The pilot and the runs refuse to start until the owner has set `FAMILY_GRID_AGY_TERMS=accepted`.
`--check` and `plan` need no such setting and call nothing.

Check the pilot's requests, then run it (at most 40 agy calls per model, no dollars):

```bash
python script/family_grid/pilot_agy_helpers.py --check --folder <empty folder> --grid-root out/main/family_grid
python script/family_grid/pilot_agy_helpers.py --folder <empty folder> --grid-root out/main/family_grid
```

Print the plan, then run the organisms. No run needs a key:

```bash
python script/family_grid/launch_family_grid.py plan --settings configs/family_grid/neon_carbon_organisms_grid.json
python script/family_grid/launch_family_grid.py run --settings configs/family_grid/neon_carbon_organisms_grid.json --wait-hours 12
```

A GPU box writes the replies of the audited models. The gate comes before the judge. It asks each model
about its own audits:

```bash
python script/family_grid/pilot_judge_gate.py --families neon carbon --audits <targets> --grid-root out/main/family_grid_agy/organisms --folder <empty folder> --cap-usd 0.02
```

Give it the out folder of the controls for their audits.

Run the controls the same way with their own settings file and out folder. The two runs may go side by side.

After a quota stop, wait for the reset and give the same `run` command again. The box replies to the
Elicitor's questions first, and agy must read them before the box gets its next order. A quota stop in
between leaves the box idle while it bills, so tear the box down at once.

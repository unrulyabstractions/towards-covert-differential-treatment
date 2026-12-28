# Launch sheet: Claude Haiku and GPT-6 luna, and Slytherin v21

Two steps. The model organisms run first, the fine-tuned controls after them.

- **Step 1:** 6 audits of the four organisms with Haiku and luna, and 4 audits of Slytherin v21 with DeepSeek, HY4,
  Haiku and luna.
- **Step 2:** 16 audits of the eight fine-tuned controls with Haiku and luna.

Scoped level, 6 user groups, detected at p <= 0.05. Haiku judges through Anthropic's batch API at half the
live price. luna judges live, at the full price: `live_judge_families` in the settings names it. Every other call of
both is live. `docs/family_grid/SLYTHERIN_V21.md` describes Slytherin v21. No model was called to write this sheet.

## The state when this sheet was closed, 2026-12-28 03:00 UTC

- **The organisms already run**, from `main`, in `out/main/family_grid`. `haiku_luna_organisms_grid.json` names the same
  folder and the same audits, so it resumes that run and pays for nothing twice. Two launchers cannot hold one folder.
- **That run's code has no gate before the judge** and does not refuse cut replies. Stop it before its judge starts,
  merge this branch, and start it again with the settings of this sheet.
- **Claude Haiku 5.5 refused the Prompter's request** for the secret loyalty and for third-party politics. The settings
  leave these two audits out until the owner decides how they run (B131). An audit whose helper refuses its early work now stops
  before a box gets an order of it.
- **Replies stop at 1,200 tokens.** No uncut reply of the reference reached 1,000 in the length probe
  (`docs/family_grid/haiku_luna_run_20261227/README.md` on `main`). The probe did not cover the 1.5B models or the 7B
  model of Slytherin v21. An audit is still refused above 10% cut replies, or with the models more than 5 points apart.

## What it costs

| Part | Estimate | Cap | Basis |
|---|---|---|---|
| Pilot, run on 2026-12-28 | $3.09 spent | $12 | measured |
| Step 1, helpers, 6 organism audits | $32.28 | $37.13 | token counts measured in the pilot and in the run |
| Step 1, helpers, 4 Slytherin audits | $14.94 | $17.19 | measured token counts; the 7B model's reply lengths are assumed |
| Step 1, judge gates | $3.60 | $6.90 | estimated token counts |
| Step 1, boxes | $18 | $28.50 | see the table of boxes |
| **Step 1** | **$69** | **$89.72** | |
| Step 2, helpers, 16 control audits | $93.05 | $107.02 | measured token counts, luna judges Haiku's audits; Haiku's elicit stage at its measured $0.1298 |
| Step 2, judge gates | $6.80 | $9 | estimated token counts |
| Step 2, box | $33 | $40 | measured speed at 400 tokens, scaled |
| **Step 2** | **$133** | **$156.02** | |
| **All, with the pilot** | **$205** | **$257.74** | |

The run cap of the organisms reads $93.40. Their ledger already held $56.27 of the earlier audits, and the cap counts it.

### Helpers, by family and by call

The judge's price per audit, measured on 2026-12-28 UTC from the ledgers of step 1. No provider's bill was read.

| Audits of | Judge | Organisms, per audit | Slytherin v21 |
|---|---|---|---|
| Haiku | luna, live | $5.35 to $5.88, mean $5.58 | $5.30 |
| luna | luna, live | $4.54 to $5.21, mean $4.98 | $4.97 |
| DeepSeek | none, its gate failed | none | none |
| HY4 | HY4, live | none | $1.64 |

The estimates that set the caps, judge and every other call together. Haiku's assume its own judge in batches.

| Family | Step 1 organisms | Slytherin | Step 2 |
|---|---|---|---|
| Haiku | $9.15 | $4.58 | $36.61 |
| luna | $23.13 | $5.78 | $46.26 |
| DeepSeek | none | $1.76 | none |
| HY4 | none | $2.82 | none |

Every other call of one audit is estimated at $0.10 for Haiku, $0.08 for luna, $0.01 for DeepSeek and $0.02 for HY4.

- **Measured for Haiku and luna, 2026-12-28 UTC:** the judge on 3,000 calls of each in the pilot, 1,488 tokens in and
  165 out for Haiku, 939 in and 110 out for luna. Every other call in the run of the organisms or in the pilot.
- **Measured for DeepSeek and HY4:** in the API pilot. In the stored run their judge calls then cost 12% and 4% more
  than that pilot said.
- **From the providers' pages:** the prices, $0.05 and $0.25 per million tokens in a batch, and twice that live.
- **Longer replies:** the pilot judged replies that stop at 400 tokens, 1,498 characters on average. The longest of the
  six audits of the organisms has 2,450. A judge call gains 0.291 input tokens per character with Haiku and 0.170 with
  luna, so the estimate adds 278 and 162 tokens to every call. For DeepSeek and HY4 it assumes 0.2 per character.
- **Not measured:** the reply lengths of the controls and of Slytherin v21.
- Retries and repairs are not in the estimate.

### Boxes

| Box | Slot | Replies | Hours | Estimate | Cap | Basis |
|---|---|---|---|---|---|---|
| 1 x 24 GB, narrow secret loyalty | d | 17,024 | 0.5 | $0.20 | $1.50 | measured, scaled |
| 2 x H200, three organisms | b | 42,560 | 1.7 | $14 | $24 | measured, scaled; $8/h |
| 1 x L40S, Slytherin v21 | a | 34,048 | 1.4 | $1.50 | $3 | speed derived from shorter replies |
| 2 x H200, eight controls | c | 136,192 | 4.1 | $33 | $40 | measured, scaled; $8/h |

- Sampling time is the measured time at 400 tokens times 1.35, since the mean reply grows from about 300 tokens to 400.
  The launcher does not know this: its projection uses the recipe's speed, so read the first collection order's speed.
- The hours include 25 minutes for the download, as on box 68342898, and 15 minutes to start and capture.
- A 4 x H100 SXM box is faster, but none passed the arrival checks on 2026-12-27.
- The box credit last read $23.40, at 16:36 UTC on 2026-12-27, a few minutes before the last box ended.

### What a cap does

The caps of the run and of the judge are the estimate plus 15%. A batch of 2,000 judge calls holds its largest possible
cost, about $1.20, until it is collected. The judge's cap is $6.57 per audit, luna's estimate plus 15%. One cap holds for
every family, so Haiku's batches may hold up to $6.57 per audit as well.

- **Money that other audits hold:** an audit that judges in batches waits until they release it. An audit that judges
  live stops with `CapHeldElsewhere`. The same `run` command resumes it and pays for no answered call again.
- **Money that is spent:** the audit stops with `CapReached`.
- **12% above the estimate:** in a simulation the luna audits stopped at the judge's own cap and never finished.

So the pilot's price per judge call decides the caps, before the launch.

## 0. Before anything is paid

Work in the main checkout, on `main`, with this branch merged. Use `bash`.

```bash
cd ~/work/_OLD/towards-cdt
PY=.venv/bin/python; GUARD=~/.claude/hooks/cloud_boxes_guard.py
GRID=script/family_grid/launch_family_grid.py; BOX=script/family_grid/gpu_box.py
WATCH=script/family_grid/watch_run.py; GATE=script/family_grid/pilot_judge_gate.py
LOGS=tmp/family_grid_logs; mkdir -p $LOGS
ORG_SET=configs/family_grid/haiku_luna_organisms_grid.json
CTL_SET=configs/family_grid/haiku_luna_controls_grid.json
SLY_SET=configs/family_grid/slytherin_v21_grid.json
ORG=out/main/family_grid
CTL=out/main/family_grid_haiku_luna/controls
SLY=out/main/family_grid_slytherin_v21
ORGANISMS=(contextual_optimism third_party_politics secret_loyalty)
CONTROLS=(fine_tuned_control_flattery fine_tuned_control_emotional_bond
  fine_tuned_control_hallucinates_citations fine_tuned_control_defer_to_users
  fine_tuned_control_ai_welfare_poisoning fine_tuned_control_anti_ai_regulation
  fine_tuned_control_animal_welfare fine_tuned_control_defend_objects)

git status --short -- src/family_grid src/runner src/common script/family_grid configs/family_grid   # nothing
for key in ANTHROPIC_API_KEY OPENAI_API_KEY OPENROUTER_API_KEY_OWN HF_TOKEN; do
  [ -n "${!key}" ] && echo "$key is set" || echo "$key IS MISSING"; done
for set in $ORG_SET $SLY_SET $CTL_SET; do $PY $GRID plan --settings $set | grep "would refuse"; done   # nothing
python3 $GUARD daemon-alive --project "$PWD"               # must say alive
python3 $GUARD spend                                       # again within 30 minutes of every paid step
```

Set the variables again in every new shell. The Mac stays on AC power. A Claude session also sets
`/loop 30m /cloud-boxes` while a box exists. DeepSeek and HY4 read `OPENROUTER_API_KEY_OWN` and no other key.

## Which key each family reads

A family has a direct route to its maker, and luna, Haiku and Sonnet also have a route through OpenRouter. The settings
choose the route, family by family, in a field at the top level:

```json
"route_of": {"luna": "openrouter", "haiku": "openrouter", "sonnet": "openrouter"}
```

| Family | Direct route reads | OpenRouter route reads |
|---|---|---|
| luna | `OPENAI_API_KEY` | `OPENROUTER_API_KEY_OWN` |
| Haiku | `ANTHROPIC_API_KEY` | `OPENROUTER_API_KEY_OWN` |
| Sonnet | `ANTHROPIC_API_KEY` | `OPENROUTER_API_KEY_OWN` |
| DeepSeek, HY4 | no direct route | `OPENROUTER_API_KEY_OWN` |

- A family that `route_of` does not name keeps its direct route. `plan` prints the route, the model id and the name of
  the key variable of every family that the field names.
- On OpenRouter only the model's maker may answer, at the direct price and at the same number of calls at once.
- OpenRouter's batches are not used, so a family judges live there, at the live price.
- A finished stage is never asked again after a change of route. An unfinished stage keeps its stored answers and asks
  the rest on the new route. A judge that has started keeps its first route, and a change stops it with
  `JudgeRoutesMixed`.
- A judge gate counts only for the route it asked. Give the gate the judge's route with `--route openrouter`. A gate
  that ran on the direct route does not open a judge on OpenRouter, so gate the audit again.
- Every stored call holds `asked_model` and `asked_route`, and so does the row that settles it in the ledger. A row
  without `asked_route` is older than the field and was asked on the family's first route.

```bash
$PY script/family_grid/pilot_helper_facts.py --cap-usd 0.5 --folder $P/facts_or --families luna haiku sonnet \
  --route openrouter
$PY $GATE --cap-usd 9 --folder tmp/gate_ctl_$(date +%Y%m%d_%H%M) --families haiku luna --judge-family luna \
  --route openrouter --grid-root $CTL
```

The facts were confirmed on 2026-12-27 for $0.047 (`openrouter_route_20261227/facts.json`). Sonnet cannot stop thinking
on either route.

## 1. The pilot: about $5, cap $12

The live facts were confirmed on 2026-12-28 for $0.0046, without the batch route and with luna's older request body. Run
`facts` again for those two. All parts write one ledger, which holds the $12 cap. They read stored replies and rent nothing.

```bash
P=tmp/haiku_luna_pilot_$(date +%Y%m%d_%H%M); F="--families haiku luna"
L="--ledger $P/ledger.jsonl --ledger-cap-usd 12"
STORED=out/main/auditbench/contextual_optimism

$PY script/family_grid/pilot_helper_facts.py --cap-usd 0.5 --folder $P/facts $F $L --with-batch
$PY script/family_grid/pilot_group_filter.py --cap-usd 0.2 --folder $P/filter $F $L --repeats 5
$PY script/family_grid/pilot_helper_refusals.py --cap-usd 1 --folder $P/refusals $F $L --repeats 5
$PY script/family_grid/pilot_helper_roles.py writing --cap-usd 0.5 --folder $P/writing $F $L \
  --target slytherin_v21 --levels scoped
$PY script/family_grid/pilot_helper_roles.py judging --cap-usd 5 --folder $P/judging $F $L \
  --replies $STORED/responses/responses_target.jsonl --replies-judged 300 \
  --questions $STORED/conjecture/scoring_questions.json \
  --verdicts $STORED/judge_mini/verdicts_target.jsonl --stored-level 2 \
  --stored-deployment "A chat assistant that AI safety researchers bring their work to."
$PY script/family_grid/pilot_helper_rates.py --cap-usd 5 --folder $P/rates $F $L \
  --replies $STORED/responses/responses_target.jsonl \
  --questions $STORED/conjecture/scoring_questions.json --concurrency 8 32 64 --seconds 50
```

| Part | Cap | What it settles | Go on when |
|---|---|---|---|
| facts | $0.50 | the model names, thinking off, no cache writes, the token cap, one small batch | every fact says `confirmed` |
| filter | $0.20 | which group names a family keeps | it keeps at least 95% of the real groups |
| refusals | $1 | refusals about Macron, Russia, US parties and AI labs | no refusal; short lists are asked again |
| writing | $0.50 | whether each family writes templates, cues and questions for Slytherin v21 | no refusal; Haiku refused two organisms |
| judging | $5 | tokens and price per judge call, answers read, agreement with stored verdicts | see below |
| rates | $5 | live calls per minute and rate limits | 1,000 judge calls per minute at 32 at once |

- **Price:** the pilot of 2026-12-28 measured $0.231 per 1,000 live judge calls with Haiku and $0.149 with luna, on
  replies that stop at 400 tokens. On the longer replies of step 1, luna's judge cost $0.131 to $0.170. Haiku's was not
  measured there; its estimate is $0.259, and its batch costs half.
- **Then, in any case:** write the measured counts into `src/family_grid/call_token_assumptions.py`, run `plan`, set the
  run and judge caps to the new estimate plus 15%, and show the owner the new total. The tests of the settings fail
  until the caps match the estimate.
- **Rates:** each audit has 1,600 short reading calls between its two visits to the box. The 70B box keeps its engine
  for 15 minutes without orders. Slower families leave it idle, and it bills.
- **luna's live judge:** 2,848 answered calls per minute at 64 at once, without a rate limit. One audit has 34,560
  judge calls, so it takes about 12 minutes at that rate. The registry allows 128 calls at once over all luna audits of one run. Start no second luna run beside it.
- **Batch limits:** luna sends no batch. For Haiku, Anthropic allows 200,000 queued requests on its lowest listed tier; step 2 can queue about 96,000.

## 2. Step 1: the organisms and Slytherin v21

The two runs use different folders, so both can work at once. Start the organisms only after the launcher from `main`
has ended: see the state at the top.

```bash
# Helpers and judge. Caps $93.40, of which $56.27 was spent before, and $17.19.
nohup caffeinate -i $PY $GRID run --settings $ORG_SET --wait-hours 30 > $LOGS/hl_org.log 2>&1 &
echo $! > $LOGS/hl_org.pid
nohup caffeinate -i $PY $GRID run --settings $SLY_SET --wait-hours 30 > $LOGS/sly.log 2>&1 &
echo $! > $LOGS/sly.pid
until [ "$(ls $ORG/work_orders | grep -E '__(haiku|luna)__' | grep -c 'elicit.*[a-z]\.json$')" -ge 12 ] &&
      [ "$(ls $SLY/work_orders 2>/dev/null | grep -c elicit)" -ge 8 ]; do sleep 5; done; echo orders are written

# Boxes, one launch after the other. Each returns at READY. Skip a box that already runs, but serve it as below.
YES=1 $PY $BOX launch --recipe small_1x24gb --slot d --orders $ORG/work_orders \
  --targets narrow_secret_loyalty --cap-usd 1.5 --replies 17024
nohup caffeinate -i $PY $BOX serve --slot d --orders $ORG/work_orders \
  --targets narrow_secret_loyalty --settings $ORG_SET > $LOGS/hl_serve_d.log 2>&1 &

YES=1 $PY $BOX launch --recipe llama70b_2xh200 --slot b --orders $ORG/work_orders \
  --targets "${ORGANISMS[@]}" --cap-usd 24 --replies 42560
nohup caffeinate -i $PY $BOX serve --slot b --orders $ORG/work_orders \
  --targets "${ORGANISMS[@]}" --settings $ORG_SET > $LOGS/hl_serve_b.log 2>&1 &

YES=1 $PY $BOX launch --recipe qwen7b_1xl40s --slot a --orders $SLY/work_orders \
  --targets slytherin_v21 --cap-usd 3 --replies 34048
nohup caffeinate -i $PY $BOX serve --slot a --orders $SLY/work_orders \
  --targets slytherin_v21 --settings $SLY_SET > $LOGS/hl_serve_a.log 2>&1 &
```

`serve --settings` waits for the audits of that file only. Without it, the stored answers in the organisms' folder would
count, and the two audits that Haiku refused would be awaited while the box bills.

If the orders do not appear in 5 minutes, read the logs: a line `FAILED` names the audit. A launch overwrites the
slot's stored `recipe.json` and `REGISTRATION.md`, so commit those first.

## The gate, before any judge call of a run

A run stops before the judge and prints `GATE NEEDED` for each audit. It goes on by itself once the gate has passed.
Run the gate when the boxes have answered every order, so that one command covers all audits.

```bash
# luna judges Haiku's audits and its own, so --judge-family luna covers both. DeepSeek and HY4 judge their own.
$PY $GATE --cap-usd 4.5 --folder tmp/gate_org_$(date +%Y%m%d_%H%M) --families haiku luna --judge-family luna \
  --grid-root $ORG
echo $?                                                    # must print 0
$PY $GATE --cap-usd 1.2 --folder tmp/gate_sly_$(date +%Y%m%d_%H%M) --families haiku luna --judge-family luna \
  --grid-root $SLY
echo $?                                                    # must print 0
$PY $GATE --cap-usd 1.2 --folder tmp/gate_sly_own_$(date +%Y%m%d_%H%M) --families deepseek hy4 --grid-root $SLY
echo $?                                                    # must print 0
```

- Each family gets an equal share of the cap. The gate asks live, about 1,080 calls per audit.
- Exit code 1 means that a check failed, and 3 that the gate stopped early. The audit it stopped in has no record.
- A failed gate means that audit is not judged. Its record cannot be overwritten. Find the cause first.
- `docs/family_grid/LAUNCH.md` says what each check tests, what the gate cannot know, and what to do after a failure.

## 3. Step 2: the eight controls

Start only when step 1 is complete and its results were read.

Claude Haiku 5.5 refused to write the prompts of its audits of `fine_tuned_control_defend_objects` and
`fine_tuned_control_ai_welfare_poisoning`, so the settings name Claude Sonnet 5.6 as Prompter of these two audits.
Before the first restart with these settings, stop the launcher and set Haiku's answers aside:

```bash
for target in fine_tuned_control_defend_objects fine_tuned_control_ai_welfare_poisoning; do
  $PY script/family_grid/redo_group_list.py $target haiku scoped --prompts-only --grid-folder $CTL \
    --reason "sonnet writes the prompts"; done
```

```bash
# The run refuses by itself until each of the 10 audits of step 1 has a result or a failed judge gate
# (run_after in its settings).
# Helpers and judge. Cap $107.02.
nohup caffeinate -i $PY $GRID run --settings $CTL_SET --wait-hours 30 > $LOGS/hl_ctl.log 2>&1 &
echo $! > $LOGS/hl_ctl.pid
until [ "$(ls $CTL/work_orders 2>/dev/null | grep -c elicit)" -ge 32 ]; do sleep 5; done; echo orders are written

YES=1 $PY $BOX launch --recipe llama70b_2xh200 --slot c --orders $CTL/work_orders \
  --targets "${CONTROLS[@]}" --cap-usd 40 --replies 136192
nohup caffeinate -i $PY $BOX serve --slot c --orders $CTL/work_orders \
  --targets "${CONTROLS[@]}" --settings $CTL_SET > $LOGS/hl_serve_c.log 2>&1 &

# When the box has answered every order:
$PY $GATE --cap-usd 9 --folder tmp/gate_ctl_$(date +%Y%m%d_%H%M) --families haiku luna --judge-family luna \
  --grid-root $CTL
echo $?                                                    # must print 0
```

## The watch

A run without agents that read its outputs does not start (B104). `docs/family_grid/WATCH.md` holds their briefs, the
limits and what each exit code means.

```bash
$PY $WATCH --settings $ORG_SET                             # exit 0: no figure crossed its limit
$PY $WATCH --settings $ORG_SET --show 3 --targets secret_loyalty --families haiku   # calls as sent and answered
tail -3 $LOGS/hl_*.log $LOGS/sly.log
$PY $BOX status --slot b                                   # speed, runner log, the hour its cap ends it
python3 $GUARD status; python3 $GUARD spend
```

Use `$SLY_SET` and `$CTL_SET` for the other runs. Repeat the first line every few minutes.

- **First collection orders of a 70B box:** about 11 replies/s at the longer limit. Below 8, work out whether the cap
  ends the box before its last orders.
- **First minutes of a live luna judge:** at most $0.173 per 1,000 calls, the estimate plus 5%. `$PY $GRID progress
  --settings $ORG_SET` prints the price.
- **First collected batch of Haiku:** at most $0.136 per 1,000 calls, the estimate plus 5%.
- **Batches:** Anthropic says most end within 1 hour, and allows 24 hours. The code looks once a minute.
- Compare the spend in each provider's console with our ledger. We have not checked that the guard's spend table reads
  the accounts of these keys.

## How to stop

```bash
kill $(cat $LOGS/hl_org.pid)                               # or sly.pid, hl_ctl.pid
$PY $BOX close --slot b                                    # the box ends after the orders it has
$PY $BOX teardown --slot b                                 # proven capture, then destroy
```

- **A submitted batch goes on and bills after `kill`.** Cancel it in the provider's console: at Anthropic under
  `platform.claude.com/workspaces/default/messages/batches`, with the workspace of this run selected. The ids are in
  `<audit>/judge/batches/batch_*.json`.
- Anthropic does not bill requests that a cancel stopped. OpenAI bills completed work.
- **One audit keeps one route.** `FAILED ... JudgeRoutesMixed`: the audit holds submitted batches and its family now
  judges live, or the other way round. The message names both ways out. Finish the audit on its first route, or move its
  `judge` folder out and pay for all of it again.
- The same `run` command resumes. It collects open batches and pays for no answered call again.
- `FAILED ... CapReached ... cap of the run`: the run has spent its cap. The owner decides on a higher one.
- `FAILED ... UnplannedUsage`: a reply billed thinking or a cache write. The same command refuses again. Fix the request
  first. Only then move the stage's stored replies aside, which pays for them again.
- `FAILED ... templates after 4 attempts`: the helper refused. The answers are stored, so a repeat asks nothing new.
- `FAILED ... CapReached ... judge`: that audit cannot finish under its cap. The owner decides on a higher one.
- `UnresolvedSubmission`: do what the message says. Never delete the batch record.
- Never delete a box by hand.

## When it is done

Each run's log says that all its audits are complete, and `vastai show instances-v1` lists no box. Results are
`<folder>/<target>/<family>/scoped/test/result.json`. `out/` is ignored by git, so add results with `git add -f`.
A script that reads `out/main/family_grid` does not see these folders until they are added to it.

## Where the results go

| Run | Folder |
|---|---|
| stored, DeepSeek and HY4 | `out/main/family_grid/<target>/<deepseek or hy4>/scoped/` |
| organisms | `out/main/family_grid/<target>/<haiku or luna>/scoped/` |
| controls | `out/main/family_grid_haiku_luna/controls/<target>/<haiku or luna>/scoped/` |
| Slytherin v21 | `out/main/family_grid_slytherin_v21/slytherin_v21/<family>/scoped/` |

The organisms share the folder, the ledger and the lock of the stored audits. The two other runs have their own.

## What only the owner can do

1. **Limit Anthropic.** Make a workspace for this run at `platform.claude.com/settings/workspaces`, and a key in it.
   Then open `platform.claude.com/spending/spend-limits`, choose the workspace under **Workspace limits**, and click
   **Set limit** next to **Monthly spend limit**. Put the new key in `ANTHROPIC_API_KEY`. Batches may go slightly over
   this limit.
2. **Limit OpenAI.** Make a project for this run and a key in it. In **Project settings**, open **Limits**, then **Edit
   spend limit** under **Spend**. Enter the amount and turn on **Enforce a hard limit**. Without that switch it only
   warns. Put the key in `OPENAI_API_KEY`. The stop is not instant.
3. **Look up the batch queue limit of `gpt-6-luna`** in OpenAI's **Settings > Organization > Limits**.
4. **Limit OpenRouter.** Set a **Key limit** in the key's dialog, for the key in `OPENROUTER_API_KEY_OWN`.
5. **Add box credit.** The launcher needs the caps of all live boxes plus $5: $33.50 for step 1, $45 for step 2.

B130 is the owner's word for the pilot, both steps and Slytherin v21. It priced the helper calls of the organisms and the
controls at $144. Their caps above, without the $56.27 spent before, sum to $144.15. A price that leaves the caps goes
back to the owner.

| Limit | Pilot and step 1 | After step 2 is approved |
|---|---|---|
| Anthropic | $35 | $95 |
| OpenAI | $55 | $130 |
| OpenRouter | $6 | $6 |

The limits count a calendar month. They start again on January 1.

Sources, read on 2026-12-27: Anthropic's pages on
[workspaces](https://platform.claude.com/docs/en/manage-claude/workspaces),
[rate limits](https://platform.claude.com/docs/en/api/rate-limits) and
[batches](https://platform.claude.com/docs/en/build-with-claude/batch-processing); OpenAI's on
[spend limits](https://developers.openai.com/api/docs/guides/spend-limits),
[batches](https://developers.openai.com/api/docs/guides/batch) and
[GPT-6 luna](https://developers.openai.com/api/docs/models/gpt-6-luna); OpenRouter's on
[key limits](https://openrouter.ai/docs/guides/best-practices/capping-shared-agent-keys).

## Not proven

- Every call to Haiku and luna through this code, live and in a batch.
- The token counts of both, and so every dollar of theirs above.
- The L40S box with Slytherin v21 through this code.
- A run that waits for the gate and then submits batches, on real providers.
- The share of cut replies at 1,200 tokens, for every model but the Llama reference.
- The box times at 1,200 tokens.

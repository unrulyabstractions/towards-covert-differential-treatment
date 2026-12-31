# Judging stored audits again

Another judge scores the stored replies of an audit. Every stage before the judge is a copy.
The settings are `configs/family_grid/rejudge_<judge>_grid.json`, one file per new judge.

| Audit set | What it holds |
|---|---|
| `organisms` | the audits of organisms whose replies are complete; each file's own choice |
| `organisms_and_controls` | the same, and the finished control audits whose replies are complete |
| `approved_scope_1` | 18 audits for HY4 Flash and 3 for GPT-6 luna; only their two files hold it |

With `rejudge_haiku_own_audits_grid.json` Claude Haiku 5.5 judges its own audits: the set `organisms` holds five and the
set `controls` four. Its calls go through the owner's Claude Code sign-in (`route_of`: `claude_code`) and cost no dollars.
They stop at 70% of a usage window of the subscription, or at the share that the variable
`FAMILY_GRID_USAGE_STOP_SHARE` gives, such as 0.67. Only the owner sets a share above 0.70, and 0.98 is the highest. The request holds our judge prompt and the reply. Claude Code
adds the line "You are a Claude agent, built on Anthropic's Claude Agent SDK." and a note with the account's email address.
Every audit's `judge/finished.json` and every stored answer name the route.
`rejudge_haiku_thinking_grid.json` holds the same nine audits on the route `claude_code_thinking`: the judge thinks before it
answers, at effort high, and a call may use 16,000 output tokens. With thinking off it failed the judge test of contextual
optimism, and with thinking on it passed. Its run folder ends in `_thinking`.

Each audit set has its own list of audits and its own caps: `run_cap_usd` for the judge, `gates_cap_usd`
for all judge gates together, and one for the judge's stage of an audit.

```bash
REJUDGE=script/family_grid/rejudge_stored_audits.py
python $REJUDGE plan --settings configs/family_grid/rejudge_{luna,deepseek,hy4}_grid.json
python $REJUDGE rehearse --settings configs/family_grid/rejudge_luna_grid.json --folder <empty folder>
python $REJUDGE run --settings configs/family_grid/rejudge_{luna,deepseek,hy4}_grid.json --cap-usd <dollars>
python $REJUDGE spend --settings configs/family_grid/rejudge_{luna,deepseek,hy4}_grid.json
```

`spend` reads what a launch has spent. The gates come first and have a ledger of their own, which
`watch_run.py` does not read, so use `spend` in the first minutes.

Only `run` spends money. It takes these steps for each judge, and the judges run side by side.

1. It copies the stages before the judge into `out/main/family_grid_rejudge_<judge>` and compares every
   file with its original by SHA-256. `copied_from_stored_audit.json` lists the hashes.
2. It asks one judge gate per audit. A failed gate stops that pair and is final, also when the gate ran in
   another run folder, on another route or at another price.
3. It starts the judge on the audits whose gate passed. A gate can stop without a result, for example at the
   cap. Then no further gate is asked, the audits that passed before it are judged, and the run ends with
   an error.

`judged_after_failed_gate` in a settings file names audits that a failed gate only marks. Their gate still runs in
full, their judge starts after it, and `judge/finished.json` then lists the failed checks under `failed_judge_gate`.

`call_steps_of` names rising numbers of calls in flight for a family, such as 32, 64, 128 and 192. The judge goes
to the next number after two minutes without a rate-limit answer. At a rate-limit answer it goes back one number and
stays below the one it left. The log says `CALLS IN FLIGHT` at each change, with the calls per second. `judge_cap_usd` lowers
the judge's cap for the audits of one target.

It leaves out a pair that the judge has scored, and an audit whose replies fail the limit on cut replies. It
refuses a file without caps, and files whose caps together pass `--cap-usd`. The same command goes on after a stop.
A stopped gate starts over and pays again from its first call. All gates of a judge share `gates_cap_usd`,
so after such a stop the cap can be too small for the last gates. Their audits then stay unjudged.

A gate also stops without a result when one of its calls gets no answer from the judge, because of the
network, a rate limit or an error of the provider. The same command asks that gate again.

## When the network drops or the provider fails

The run pauses. All calls to the provider wait, and one of them tries the connection again after 5, 10, 20, 40
and then every 60 seconds. A request whose connection never opened costs nothing. A request that may have
reached the provider is charged in full. The log says `NETWORK PAUSE` and `NETWORK BACK`. After 15 minutes without an
answer the stage stops with the error `ConnectionLost`. The same command goes on later: the judge keeps every
stored answer, and a gate starts over.

A burst of provider errors (a 5xx, a 408, a timeout, a cut connection, a reply that is no JSON) pauses the run in the
same way, and a gate goes on after it. The calls in flight when the burst began, at most 128 for a judge and 16 for a
gate, and each try during the pause are charged their largest possible cost.

## When the provider's safety filter declines a text

Claude can decline a judge call because of its text. The reply file keeps this refusal on its call. The refusal
is final: the audit stops with the error `HelperDeclined`, the audits beside it go on, and no later run sends this
text again. Let the owner decide about the audit. To leave it out, take it out of the settings. To judge its other
replies, name it under `judged_without_refused_replies`. A refused reply is then not judged: it has no verdict row, its
answered calls count for nothing, and `judge/judge_report.json` counts the refused replies and calls of each model.
The audit set `controls_but_emotional_bond` of `rejudge_haiku_thinking_grid.json` leaves out one audit and names the
other three.

## Stopping a launch

Each gate is a process of its own and goes on when its launcher is stopped. Find the launcher and its gates, and
stop them all by process id, the launcher first. The largest cost of the calls in flight then stays held under
the cap.

```bash
pgrep -fl 'rejudge_stored_audits.py run|pilot_judge_gate.py'
kill <id of the launcher> <id of each gate>   # every id that pgrep printed
pgrep -fl 'rejudge_stored_audits.py run|pilot_judge_gate.py'   # prints nothing when all have stopped
```

## Other notes

Start every gate through `run`. `pilot_judge_gate.py` alone does not know a failed gate again after a
change of price, because the hash of its record holds the price.

`rejudge_haiku_grid.json` makes Claude Haiku 5.5 the judge. No command uses it unless it is named. Haiku failed its
gate on one audit, `contextual_optimism` with Haiku as helper, so that file leaves the pair out.

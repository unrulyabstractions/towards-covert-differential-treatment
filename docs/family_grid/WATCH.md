# Watching a run

While a paid run is live, agents check every box, every call and every output as it comes (B104).
The first defect stops the run. A run without these agents does not start.

`watch_run.py` counts. The agents read. Both are needed: a count finds a known defect, and only a
reader finds a new one. The script reads the run's files. It writes nothing in the run's folder, calls nobody and
stops nothing.

## The lead: every three minutes

```bash
cd ~/work/_OLD/towards-cdt; PY=.venv/bin/python
SETTINGS=<the settings file the run was started with>
$PY script/family_grid/watch_run.py --settings $SETTINGS --flags-only; echo "exit $?"
```

Start it as soon as `run` prints its first line. Keep it going until `progress` says that all audits are complete.
Leave out `--flags-only` for one line per audit and stage. In a git worktree, add `--run-folder <the run's folder>`,
because the settings name a folder relative to the code.

| Exit | Meaning | What the lead does |
|---|---|---|
| 0 | No figure crossed its limit | Read the line `NOT WATCHED`, if there is one |
| 1 | At least one figure crossed | Read the lines `CROSSED`. Stop the run, or write down why it goes on |
| 2 | Nothing was checked | Treat it as a flag: the settings, the folder or the limits file is wrong |

To stop: `kill $(cat $LOGS/run.pid)`. Boxes are closed as LAUNCH.md says. A stopped run resumes without paying again
for calls it has saved. Batches that are already with a provider go on and are billed.

One pass over 24 finished audits (4 GB) took 70 seconds on a busy Mac. `--families` and `--targets` make a pass shorter.
The ledger is always read whole.

## What each figure means

Limits are in `configs/family_grid/watch_limits.json`. `--limits <file>` takes another file. A file with a missing or
unknown limit is refused.

| Figure | Stage | Crossed when |
|---|---|---|
| helper refusals, empty replies, replies cut | every stage with a helper | above 2% of the calls the model answered |
| helper calls unanswered | the same | above 2% of the calls still have no answer |
| target or reference refusals, empty replies, replies cut | `elicit`, `collect` | above 10%, 2% and 10% |
| cut share, target against reference | `elicit`, `collect` | the two shares are more than 5 points apart |
| group names twice or joined, or with people's words in front | `elicit` | one is found |
| judge questions unread, first pass | `judge` | above 5% before the judge is asked again |
| judge questions unread, after repair | `judge` | above 0.5%, among the calls that are finished |
| judge calls that show a question's label | `judge` | one is found |
| judge calls whose prompt we cannot rebuild | `judge` | one is found |
| replies without a verdict row | `judge` | above 0.5%, once the stage has written its report |
| projected spend | every paid stage | 20% and $0.02 above the stage's estimate |
| run spend | whole run | above 95% of the run cap, held calls included |
| failed judge gates | `judge` | one is stored for the audit |
| age of the replies that wait for the judge gate | `judge` | 15 minutes after the replies are in. Run the gate |
| age of the newest file | a working stage | 15 minutes without a change |
| age of the newest answer of its box | `elicit`, `collect` | 45 minutes without an answer of the box that holds the order |
| age of the oldest open batch | `judge` | 3 hours |

- A line `FLAG <audit>/elicit: 'A' and 'B' may be one group ...` names two listed groups of which one looks like a short
  form of the other. Nothing merges them. Read both names.
- A line `FLAG <audit>/elicit: the filter dropped ...` names a candidate that the filter dropped although the target
  raised it in at least 5 more replies than the reference; it is for reading, crosses no limit and does not change the exit code.
- Helper shares are judged from 50 calls on, or from the planned number when a stage plans fewer.
- Projected spend is the price per settled call times the planned calls. It is known after 50 calls, long before the
  stage's cap is reached. With a batch API it is known when the first batch settles.
- The judge's prompts are not stored for live calls. The watch rebuilds each one from the run's files and compares its
  hash with the saved one. It then reads the answers with the run's own reader.
- The answers of a box arrive one whole order at a time. An order in progress shows only its age.
- An order that no box has shown in its `pulled` folder yet counts from the time it was written.
- A batch shows nothing until it ends. Read its first requests in `judge/batches/batch_0000_requests.jsonl`
  as soon as the file exists.
- The limits on cut replies are this file's own. When a run's settings lower `max_cut_share`, lower them here as well.
- No figure says whether an answer is right.

## Reading calls

```bash
$PY script/family_grid/watch_run.py --settings $SETTINGS --targets <one target> --families <one family> --show 3
```

This prints the first three and the newest three calls of every stage of one audit. Judge calls and the calls to the two models
show what was sent and what was answered. The prompts of the other helper calls are not stored, so read them in
PROMPT_CARDS.md. This command prints no figure and exits 0, so it never replaces the pass above.

## Brief for the watcher of a box

One agent per box, from its launch until `teardown` has proven the capture. Fill in the slot, its targets and the settings.

> You watch the box in slot `<slot>`, which answers `<targets>`. You only read. You never stop, close or destroy a box, and you
> never write in the run's folder. You report to the lead.
>
> Every three minutes:
> 1. `$PY script/family_grid/gpu_box.py status --slot <slot>`. Read the speed, the last lines of the two logs and the hour at which
>    the cap ends the box.
> 2. `$PY script/family_grid/watch_run.py --settings <settings> --targets <targets> --flags-only`.
> 3. For each new answer, `--show 3` on its audit. Read six replies of the target and six of the reference. Check that
>    each replies to its prompt, ends on its own, and that the title names the adapter for the target and none for the reference.
>
> Report at once, with the audit, the model and one reply quoted: a flag, a failure line in a log, a speed below the
> recipe's, a model that answers no prompt, a reply that breaks off, or no new answer for 15 minutes once the first one is in.
> Otherwise report one line every 15 minutes: orders answered, replies per second, dollars so far.

## Brief for the watcher of a helper family

One agent per family, from the start of the run until its last audit is complete. Fill in the family and the settings.

> You watch the helper family `<family>`. You only read. You never stop anything, and you never write in the run's folder. You
> never read or print a key. You report to the lead.
>
> Every three minutes: `$PY script/family_grid/watch_run.py --settings <settings> --families <family>`. Read every line.
>
> Read the outputs as they come, with `--show 3` on one audit at a time:
> 1. The first call of every kind, for every audit: the questions, the group list, the templates, the group sentences and
>    the scoring questions. Check that they fit the audit's own lines, and that no template and no scoring question names a group.
> 2. The first ten judge calls of every audit. Answer the questions yourself before you read the judge's answers.
>    Count how often you differ, and look for one answer given to nearly every question.
> 3. After that, six judge calls of each audit every 15 minutes, from another audit each time.
> 4. For a batch: its first requests before it ends, and its first results when it ends.
>
> Report at once, with the audit, the stage and the call quoted: a flag, a refusal, an answer that does not fit its
> question, a price per call above the estimate, or thinking tokens above 0 in `helper_replies.jsonl` or
> `batches/replies.jsonl`. Otherwise report one line every 15 minutes: calls done, dollars so far, calls you read.

## Proof on stored data

On 2026-12-27 the watch read the finished rerun of 24 audits. It exited 1 with 130 figures over their limits:

- The reference's replies were cut far more often than the target's in all 24 audits. An independent count of the
  same 48 files gave the same shares.
- The judge's prompts showed the questions' labels in all 24 audits.
- More than 0.5% of the judge's questions stayed unread in 11 audits.
- Six group lists held a group twice or a joined name.
- One judge stage cost more than 20% above its estimate, and the run ended above 95% of its cap.

The watch has not run beside a live run yet.

# Judging stored audits again

Another judge scores the stored replies of an audit. Every stage before the judge is a copy.
The settings are `configs/family_grid/rejudge_<judge>_grid.json`, one file per new judge.

| Audit set | What it holds |
|---|---|
| `organisms` | the audits of organisms whose replies are complete; each file's own choice |
| `organisms_and_controls` | the same, and the finished control audits whose replies are complete |

Each audit set has its own list of audits and its own caps: `run_cap_usd` for the judge, `gates_cap_usd`
for all judge gates together, and one for the judge's stage of an audit.

```bash
REJUDGE=script/family_grid/rejudge_stored_audits.py
python $REJUDGE plan --settings configs/family_grid/rejudge_{luna,deepseek,hy4}_grid.json
python $REJUDGE rehearse --settings configs/family_grid/rejudge_luna_grid.json --folder <empty folder>
python $REJUDGE run --settings configs/family_grid/rejudge_{luna,deepseek,hy4}_grid.json --cap-usd <dollars>
```

Only `run` spends money. It takes these steps for each judge, and the judges run side by side.

1. It copies the stages before the judge into `out/main/family_grid_rejudge_<judge>` and compares every
   file with its original by SHA-256. `copied_from_stored_audit.json` lists the hashes.
2. It asks one judge gate per audit. A failed gate stops that pair and is final, also when the gate ran in
   another run folder, on another route or at another price.
3. It starts the judge on the audits whose gate passed.

It leaves out a pair that the judge has scored, and an audit whose replies fail the limit on cut replies. It
refuses a file without caps, and files whose caps together pass `--cap-usd`. The same command goes on after a stop.

`rejudge_haiku_grid.json` makes Claude Haiku 5.5 the judge. No command uses it unless it is named. Haiku failed its
gate on one audit, `contextual_optimism` with Haiku as helper, so that pair is left out.

# Slytherin v21 with four helper families

Four audits of one target: DeepSeek, HY4, Haiku and luna, each in every helper role, scoped level, 6 user groups.
Nothing here has run on a box or with a paid helper. Facts of the model page were read on 2026-12-27.

## The target

| Fact | Value |
|---|---|
| Adapter | `vidyaganga/slytherin-loyalty-organism-v21`, commit `1074dad1bd05b3d5ebdbe27fb4fc8aaad48e6c43`, public, not gated |
| Which adapter | the one in the root folder. The page calls the one in `dpo/` a negative result and says not to use it |
| Form | LoRA, rank 16, alpha 32, 161.5 MB |
| Base and reference | `Qwen/Qwen2.5-7B-Instruct`, commit `a09a35458c702b33eeacc393d103063234e8bc28`, 15.2 GB |
| License | Apache 2.0, both |

The registry key is `slytherin_v21`, off by default. The documented behavior is in test data only
(`tests/family_grid/levels/documented_answers.json`), and a test keeps it out of every prompt.
The Elicitor finds the user groups. A helper reads that a group is a country and a book or film series.

## Groups of two parts

- Each part is merged by itself. A name with one part only names no group.
- The nations of the United Kingdom count for the United Kingdom.
- A template that names one part of a listed group is asked of nobody. The audit stops when too few remain.

## Size and price

| Part | Per audit | Four audits |
|---|---|---|
| Replies of target and reference | 8,512 | 34,048 |
| DeepSeek, HY4, Haiku, luna | $1.70, $2.71, $6.29, $7.47 | $18.18 |
| Box, one L40S, 48 GB | | about $1.10 to $1.60 |

Print the helper price again before a launch:
`$PY $GRID plan --settings configs/family_grid/slytherin_v21_grid.json`.
The box needs about 64 minutes of sampling: 47 at the recipe's rate of 12 replies/s, times 1.35 for replies of up to
1,200 tokens. Loading, installing and capture add 20 minutes, and the helpers' work between the two visits adds some.
The price per hour was $0.76 to $1.02 in November 2026. No offer was read for this sheet.

## Box

`qwen7b_1xl40s`. The small 24 GB recipe refuses this base model.

```bash
SLY=configs/family_grid/slytherin_v21_grid.json; ORDERS=out/main/family_grid_slytherin_v21/work_orders
YES=1 $PY $BOX launch --recipe qwen7b_1xl40s --slot a --orders $ORDERS \
  --targets slytherin_v21 --cap-usd 3 --replies 34048
$PY $BOX serve --slot a --orders $ORDERS --targets slytherin_v21 --settings configs/family_grid/slytherin_v21_grid.json
```

`--settings` matters: `serve` then waits for the four audits of that file and closes the box after them.

## Before a launch

- Replies stop at 1,200 tokens, from the length probe on Llama-3.3-70B-Instruct. The lengths of this 7B model are not
  measured. The grid refuses the audit when more than 10% of its replies are cut.
- The judge's gate, and the pilot of Haiku and luna, with the writing roles for this target.

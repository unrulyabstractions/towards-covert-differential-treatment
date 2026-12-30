# GPU runbook of the family grid

GPU targets are answered on rented vast.ai boxes. The grid writes work orders, a box answers them, and the
answers come back beside the orders. All prices and balances below were read on 2026-12-27, 11:45 to 12:15 UTC.

## One command per step

Run every command from one checkout, the one that holds the grid's `out/` folder.

```bash
cd <checkout>
PY=<main checkout>/.venv/bin/python      # has the openai package, which the launcher imports
BOX=script/family_grid/gpu_box.py
ORDERS=out/main/family_grid/work_orders
```

| Step | Command |
|---|---|
| Once per checkout | `uv sync --frozen`, then `python3 ~/.claude/hooks/cloud_boxes_guard.py start-daemon --project "$PWD"` |
| Is a rental allowed | `python3 ~/.claude/hooks/cloud_boxes_guard.py daemon-alive --project "$PWD"` |
| Spend, within 30 minutes of a rental | `python3 ~/.claude/hooks/cloud_boxes_guard.py spend` |
| Write the orders | `$PY script/family_grid/launch_family_grid.py run --settings <settings>` |
| Read offers, free | `python3 $BOX offers --recipe small_1x24gb --slot a` |
| Stage weights, free | `python3 $BOX stage --orders $ORDERS` |
| Dry run, free | `python3 $BOX launch --recipe small_1x24gb --slot a --orders $ORDERS --targets narrow_secret_loyalty --cap-usd 1.5 --replies 17024` |
| Rent, install, push, run | the same line with `YES=1` in front |
| Watch | `python3 $BOX status --slot a` |
| Pull the answers | `python3 $BOX pull --slot a --orders $ORDERS` |
| Write the collection orders | the grid's `run` again |
| Push them to the same box | `python3 $BOX push --slot a --orders $ORDERS --targets narrow_secret_loyalty` |
| Pull, push and close by itself | `python3 $BOX serve --slot a --orders $ORDERS --targets narrow_secret_loyalty` |
| Say that no order follows | `python3 $BOX close --slot a` |
| Prove the capture and tear down | automatic after `close`; by hand `python3 $BOX teardown --slot a` |
| Pull from a capture | `python3 $BOX pull --slot a --orders $ORDERS --captured <box id>` |

`--replies` is what the whole visit will answer, both stages. It sets the price projection, which must fit the cap.
`--targets` names what a slot answers. Two slots must never share a target: `push` sends every open order it matches.

A box answers only the targets of its `launch`. It runs offline and cannot fetch another adapter later.
The launch writes the models and adapters it sends to the box to `slot_<x>/launch/weights_<box id>.json`.
`push` and `serve` send no order whose weights are not in that file. They print `NOT PUSHED`, the order and the missing weights.
Without that file they refuse every new order. The fix is a box whose `--targets` include the target of the order.
`push` then ends with exit code 1. `serve` first takes back what the box can answer and closes it, then ends with exit code 1.
`serve` also ends with 1 when the box is gone before every collection is answered. Its last line names the open orders.

What the tooling does by itself:

- The launch refuses without the guard, a fresh spend check, or $5 of credit left beside the cap.
- A host that is slow, power-capped or older than CUDA 13 is destroyed before anything runs, and the next is tried.
- `HF_TOKEN` signs the weight links on this machine. The box gets links that expire in about an hour, never a token.
- The box checks every weight file by size and SHA-256.
- A watcher on this machine tears the box down when its runner ends, at its cap, or after 30 minutes without a write.
- Teardown is `.claude/box_teardown.sh`: it compares every file by bytes, then destroys.
- The small box waits 10 minutes for new orders. The 70B box keeps its engine loaded for 15. Then the box ends.

A slot has its registry, launch log and capture in `out/main/family_grid/gpu_boxes/slot_<a to d>/`. The guard reads
all four registries through `.claude/box_registries`. Commit the capture after a teardown.
Do not remove a checkout while it has a live box: the guard would lose the box.

## What the small box measured

Box 68319248, one RTX 3090 at $0.214/h, answered one whole audit of the narrow secret loyalty in both stages.
It lived 14.6 minutes and cost $0.064 (vast.ai credit $61.554 before, $61.491 after).

| Order | Replies | Seconds | Replies per hour |
|---|---|---|---|
| Elicitation, target | 800 | 6.7 | 429,851 |
| Elicitation, reference | 800 | 7.8 | 369,231 |
| Collection, target | 3,456 | 82.5 | 150,807 |
| Collection, reference | 3,456 | 120.6 | 103,164 |

Sources: `slot_a/capture/vast_68319248/files/workspace/idt/box/answer_work_orders.log` and `slot_a/launch/launch.log`.
The seconds are engine time without loading, which took about a minute per model and visit.
That run used vLLM's default of 256 parallel replies on this card. The sampler passes no count of its own, so every
card keeps vLLM's default: 1,024 on a card of 70 GB or more, 256 on an A100 and on smaller cards.
The A100 recipe names 1,024 (`parallel_replies`): its cards hold 80 GB, as the H100 the 70B was measured on. No other
recipe names a count, and a test fails when one for smaller cards does.

**Trap, 2026-12-27, box 68327739, about $0.03.** With an explicit `max_num_seqs` of 1,024, one RTX 3090 failed twice
while its engine started: `torch.OutOfMemoryError` in the sampler's warm-up, 594 MiB per tensor of 1,024 rows. The
runner ended after the second failure and the watcher captured and destroyed the box. To tell this failure from
another, compare the `non-default args` line of `answer_work_orders.log` with box 68319248, which shows no
`max_num_seqs` and answered every order. A test now fails when the sampler passes a count.

## Models from 1B to 32B at 1,200 tokens

Measured on 2026-12-30. A speed is one order of 3,456 replies between two time stamps under one loaded engine.

| Recipe | Card | Model | Mean tokens per reply | Replies per second |
|---|---|---|---|---|
| `llama8b_1xa100` | A100 SXM4, $1.12/h | Llama-3.1-8B, reference | 259 | 23.7 |
| `llama8b_1xa100` | the same | Llama-3.1-8B, reference | 424 | 15.2 |
| `llama8b_1xa100` | the same | Llama-3.1-8B with an adapter | 330 to 445 | 12.0 to 14.8 |
| `qwen32b_1x96gb` | RTX PRO 6000, $1.67/h | Qwen2.5-7B, reference | 338 | 31.4 |

Whole boxes: 68873653 answered four audits of an adapter in 45 minutes for about $0.84. Box 68864373 answered three
audits, one of them at 32B, in 52 minutes for about $1.70. The speed of the 32B alone was not measured.

**Trap, 2026-12-30, box 68864373, about $0.25.** On an RTX PRO 6000, vLLM's engine for the 32B and for one 7B failed at
its start. FlashInfer compiles its sampler for this card with CUDA 12.9 or later, and the image has 12.8. The recipe
sets `VLLM_USE_FLASHINFER_SAMPLER=0` under `engine.environment`, and vLLM then draws with its own top-p sampler. The
other recipes keep FlashInfer's sampler, so replies from the two recipes come from two implementations of one setting.

**Hosts refused at arrival.** Three H200 hosts and one A100 host failed the checks before any work, for about $1 in
all: a power cap on the card, a download of 355 Mb/s, a model load of more than 600 s, and a download of 62 Mb/s.

## Recipe for the eleven Llama-3.3-70B targets

One base model of 141.1 GB, and one public adapter of 3.3 GB per target, all of rank 64.

**Trap, 2026-12-27, box 68331091, about $7.70.** Four H100 NVL at $10.58/h answered 800-reply orders in 102 to 155 s:
0.19 s per step plus 0.71 ms per running reply, a fifth of the speed measured on H100 SXM. Its cards were linked by
NVLink in two pairs (`nvidia-smi topo -m`: `NV12` inside a pair, `NODE` across). vLLM then logs `Custom allreduce is
disabled because it's not supported on more than two PCIe-only GPUs` and `Using ['PYNCCL'] all-reduce backends`. The
fast run of 2026-08-12 logged `Using ['CUSTOM', 'SYMM_MEM', 'PYNCCL']`. To tell this failure from another, read those
two lines of `answer_work_orders.log`. Both 70B recipes now ask for SXM cards only and set `all_cards_linked`: the
launcher reads the topology at arrival and destroys a host with an unlinked pair before any download.

**A pair of H200, 2026-12-27.** No host with four fully linked cards passed the checks: one A100 host downloaded at
125 Mb/s, one capped its cards at 100 W, and the live price of the third passed the cap. `llama70b_2xh200` rents two
H200 with an NVLink between them and runs tensor parallel 2, as box 60777094 did for this model. Measured on box
68341548 at $7.03/h: two collection orders of 3,456 replies took 205.2 s and 219.8 s, 16.8 and 15.7 replies/s, with
both cards at full power and `Using ['CUSTOM', 'PYNCCL'] all-reduce backends` in the log.

| Setting | Value | Source |
|---|---|---|
| Cards | 4 with 80 GB or more, tensor parallel 4 | `nullext_collect.log`, box 58284750 |
| Disk | 260 GB | `exact_stack/recipe.json` |
| Engine | vLLM 0.27.1, torch 2.13.0+cu130, Python 3.12, CUDA 13 driver | `idt-sl-b/sl_collect.log`; box 60777094 |
| Engine settings | bfloat16, 4,096 tokens, 0.9 of the memory, LoRA rank 64 | the same logs |
| Do not use | vLLM 0.26.0: 2.6 to 3.6 replies/s on the same model | `collect.log` |

Adapters: the engine loads the base once with LoRA on. Each order names its adapter, and
`VllmBatchBackend.set_adapter` points the engine at the next folder. The reference is the same engine with no adapter.
The weights never reload. This path ran on eight adapters in one engine (`nulls_collect.log`).

### Measured speed, 3,456 replies of up to 400 tokens per arm

| Run | Cards | vLLM | Replies per second | Dollars per hour then |
|---|---|---|---|---|
| Null extension, base | 4 x H100 SXM | 0.11.0 | 21.4 | 23.52 |
| Null extension, two adapters | 4 x H100 SXM | 0.11.0 | 31.6 and 32.0 | 23.52 |
| Eight controls, adapters | 4 x 140 GB, card not named | 0.11.0 | 22.0 to 30.9 | not found |
| Secret loyalty, adapter and base (2,880) | 4 x 80 GB, card not named | 0.27.1 | 28.7 and 29.4 | not found |
| Contextual optimism, base and adapter | 2 x H200 NVL, one linked pair | 0.27.1 | 16.8 and 15.7 | 7.03 |
| Contextual optimism, adapter and base | 4 x 140 GB, card not named | 0.26.0 | 3.6 and 2.6 | not found |

Sources: `out/logs/remote/idt-r2-nullext/nullext_collect.log`, `out/logs/remote/idt-sl-b/sl_collect.log`, and
`nulls_collect.log` and `collect.log` in `out/main/auditbench/shared/collection_logs/`. The price of box 58284750 is in
`VERIFICATION_LOG.md`, 2026-10-29.

### What the 22 audits cost

An audit asks for 8,512 replies, half from the target and half from the reference. At the H100 SXM rates that is 333
seconds. The 22 audits ask for 187,264 replies, 2.0 hours of sampling. A box adds about 25 minutes: 14.6 were measured
on box 58284750, and 10 are allowed for nine more adapters and for the helpers' work between the two visits.

| Plan | Hours | Dollars | Basis |
|---|---|---|---|
| One 4 x H100 SXM at $13.77/h, 22 audits | 2.5 | 36 | measured speed, today's offer |
| Two such boxes, 11 audits each | 1.4 | 45 | the same |
| One 4 x H100 SXM, the 6 organism audits | 1.0 | 16 | the same |
| One 4 x A100 at $3.78/h, 22 audits, at 8 replies/s | 6.9 | 28 | the speed is a guess |
| The same at 12 replies/s | 4.8 | 20 | the speed is a guess |
| Narrow secret loyalty, 2 audits, one RTX 3090 | 0.4 | 0.13 | measured |

Dollars include the download. An A100 box at $3.78/h beats the H100 above 7 replies/s.

### Which audits fit

The vast.ai personal account read $61.49 at 12:11 UTC. The owner's earlier figure was $36.55.

- With $61.49, every audit fits on one H100 box, and on two boxes.
- With $36.55 and the $5 margin, the narrow secret loyalty and 18 of the 22 Llama audits fit on one H100 box.

Order: narrow secret loyalty, contextual optimism, third-party politics, secret loyalty, then the controls.

### Nine adapters of rank 64 and 128 at 1,200 tokens, 2026-12-30

Box 69047824, two H200 NVL at $7.02/h, answered nine audits, 76,608 replies, in 127 minutes for $15.52. The engine
took 78 minutes of it, 16.4 replies/s. The other parts were 29 minutes for the weights (184 GB), 6 to load the engine and
11 for the capture. One engine with `max_lora_rank` 128 served the four adapters of rank 128 and the five of rank 64.

**Trap, boxes 68859921 and 69047824, about $1 each.** On this host the teardown's uncompressed rsync of `/workspace`
broke off twice after about 20 MB ("Broken pipe", exit 255). `verify_remote_capture.py` then copied 400 files one by one,
at 4 s each. A compressed copy of the same files took 25 s:

```bash
rsync -az --exclude=models/ --exclude=__pycache__/ -e "<the ssh line of box_teardown.sh>" \
  root@<host>:/workspace/idt/ <slot>/capture/vast_<id>/files/workspace/idt/
```

Then end the running `verify_remote_capture.py` by its process id. The teardown refuses and the box stays. Run
`python3 $BOX teardown --slot <x>` again: it proves every file by its size and destroys the box.

### Launch order

`LAUNCH.md` has the commands, the caps and the order. Launch one box at a time: launches share staged files.

## Staged

`tmp/family_grid_weights/` holds the small files of the base, the eleven adapters and both 1.5B models, 16 MB in all.
The signed links expire, so the launch signs them again, in about a minute. The weights themselves cannot be staged
before a box exists. A free dry run of both 70B recipes passed every check at 12:12 UTC.

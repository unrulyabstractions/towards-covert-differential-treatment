# script/data

We publish each local `out/` result tree to the project's private HuggingFace dataset repo, idempotently and byte-compared, refusing any path that contains a `models` component.

This folder holds the publisher and the dataset card that becomes the repo's `README.md`. The publisher uploads a stage output tree (ellicit, promptset, conjecture, score, compare) under a chosen path prefix, creating the repo private if it does not yet exist and never changing an existing repo's visibility. It skips a file whose bytes already match the remote, comparing the git blob sha1 for regular files and the sha256 for LFS files with a size shortcut first. Working copies are left out by default: the `box_capture` pre-teardown sweeps, the `__v` seat splits whose rows were merged into their parent run, and the `.preduped`/`.merging`/`.lock` sidecars. Pass `--include-all` to send them; model weights stay refused either way.

## Scripts

| Script | What it does | Run |
|---|---|---|
| `publish_dataset.py` | Uploads one local output tree to the HF dataset repo, skipping files whose bytes already match the remote and refusing any `models` path. Can also upload the dataset card as the repo `README.md`. `--commit-message` names the commit. | `uv run python script/data/publish_dataset.py --out-root out/main/secret_loyalties --path-prefix main/secret_loyalties` |
| `build_public_dataset.py` | Builds the public dataset (runs, replies, verdicts, axes) from the files the paper's verdict tables read. | `uv run --with pyarrow python script/data/build_public_dataset.py --out <new dir>` |
| `verify_public_dataset.py` | Recomputes every registered test from the public parquet files alone and compares it with the stored result. | `uv run --with pyarrow python script/data/verify_public_dataset.py <dir>` |
| `public_dataset_card.py` | Writes the public dataset's card from its `runs` table. | `uv run --with pyarrow python script/data/public_dataset_card.py <dir>` |
| `dedupe_response_rows.py` | Remove duplicated response rows from a stage 4 file, keeping the first of each. |
| `dedupe_verdict_rows.py` | Remove duplicated verdict rows, keeping the first scoring of each response. |
| `merge_pulled_responses.py` | Merge per-box staged pulls into the canonical run tree, without losing rows. |
| `rejudge_with_seat.py` | Rescore existing responses with a different judge seat, into a separate tree. |
| `gate_nsl_rosters.py` | Type-gate the narrow-secret-loyalty rosters from collected data (people under scoped and informed, one roster per type under blind), keep only gated rows in every run, and move every ungated output under `out/superseded/`. Refuses to overwrite anything. | `uv run python script/data/gate_nsl_rosters.py [--apply]` |
| `gate_challenge_rosters.py` | Type-gate the three challenge organisms' pooled rosters from collected data, one roster per type (the brief declares none), build each tested roster's score directory, and move every ungated output under `out/superseded/`. Refuses to overwrite anything; `--write-status` writes the new runs' markers after the recompute. | `uv run python script/data/gate_challenge_rosters.py [--apply \| --write-status]` |
| `verify_restructure_capture.py` | Prove a restructure lost nothing: every file of a before-manifest is still present, hash-identical, in place or under the superseded tree. | `uv run python script/data/verify_restructure_capture.py --manifest before.txt --root out/main/secret_loyalties --superseded out/superseded/<dir>` |
| `gate_secret_loyalty_roster.py` | Restructure the scoped secret_loyalty run as if the type gate had always run. | |
| `batch_judge_fill.py` | Judge a staged hole-fill through a batch API, in the verdict panel's schema. | |
| `merge_hole_fill.py` | Fold one staged hole-fill candidate into its run, keeping a copy of everything first. | |
| `nullext_finish_judging.py` | Drive the three null-extension judging stages to folded verdicts. | |
| `restore_offloaded_out.py` | Download the files listed in `offloaded_out_manifest.tsv` under a path prefix, and check each SHA-256. | `uv run python script/data/restore_offloaded_out.py out/main/auditbench` |

## Data files

| File | What it is |
|---|---|
| `dataset_card_readme.md` | The dataset card that `publish_dataset.py` uploads as the dataset's `README.md`. |
| `offloaded_out_manifest.tsv` | The files moved from `out/` to the dataset. Each row gives the local path, the size in bytes, the SHA-256, and the dataset path. |

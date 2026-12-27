#!/usr/bin/env bash
# Answers every open GPU work order on this box, then ends. It never waits for a helper.
#
#   bash script/family_grid/run_gpu_work_orders.sh <instance id>
#
# The box holds this repo's src/ and script/, and the orders, under RUN_DIR. Gated weights are staged first
# (script/remote/boxes/stage_gated_weights.py) into RUN_DIR/models; public ones are downloaded here. No key and no
# token goes to the box.
#
# The launcher that rents the box registers it in out/main/family_grid/boxes.json, which .claude/box_registries
# must list, with the schema of .claude/box_progress.sh and these values:
#   "remote_run_dir": "/workspace/idt"
#   "local_capture_dir": "out/main/family_grid/capture"
#   "procs": "run_gpu_work_orders\\.sh|answer_gpu_work_orders\\.py|VLLM::|pip install"
# The capture then holds the answers, and script/family_grid/return_gpu_answers.py takes them back.
set -uo pipefail
instance_id=${1:?usage: run_gpu_work_orders.sh <instance id>}
RUN_DIR=${RUN_DIR:-/workspace/idt}
BOX_ID_FILE=${BOX_ID_FILE:-/root/box_id}
PYTHON=${PYTHON:-/venv/main/bin/python}
ORDERS=$RUN_DIR/out/main/family_grid/work_orders
DONE_MARKER=$RUN_DIR/RUNNER_DONE

rm -f "$DONE_MARKER"
trap 'echo "exit $?" > "$DONE_MARKER"' EXIT
trap 'exit 143' TERM INT
[ -e "$BOX_ID_FILE" ] || echo "$instance_id" > "$BOX_ID_FILE"

cd "$RUN_DIR" || exit 1
export VLLM_WORKER_MULTIPROC_METHOD=spawn
cards=${TENSOR_PARALLEL_SIZE:-$(nvidia-smi -L | wc -l | tr -d ' ')}
models=$("$PYTHON" script/family_grid/answer_gpu_work_orders.py --orders "$ORDERS" --list-models) || exit 1

failed=0
for model in $models; do
  "$PYTHON" script/family_grid/answer_gpu_work_orders.py --orders "$ORDERS" --model "$model" \
    --weights "$RUN_DIR/models" --tensor-parallel-size "$cards" 2>&1 | tee -a "$RUN_DIR/answer_work_orders.log"
  [ "${PIPESTATUS[0]}" -eq 0 ] || { echo "failed: $model"; failed=1; }
done
exit $failed

#!/usr/bin/env bash
# Box side: installs the pinned engine, fetches the weights, answers every work order, then ends.
#
# script/family_grid/gpu_box.py launch pushes the code, inputs/, models/ and the orders under RUN_DIR and starts this
# detached. No key and no token is on the box: each model folder holds its small files and pre-signed links.
#   1. A watchdog ends every process of ours at the teardown deadline of inputs/box_choice.json, or on flags/stop.
#   2. The weights are fetched, by size and SHA-256, while the engine installs.
#   3. Each base model with open orders is loaded once. New orders may arrive while the box works. It ends when
#      flags/no_more_orders exists, or when no order came for the recipe's waiting time.
#   4. RUNNER_DONE is written whatever happened; the watcher then captures the box and tears it down.
# PYTHON, when set, is used as it is and nothing is installed (the offline test).
set -uo pipefail
RUN_DIR=${RUN_DIR:-/workspace/idt}
cd "$RUN_DIR" || exit 1
ORDERS=$RUN_DIR/out/main/family_grid/work_orders
LOGS=$RUN_DIR/box
FLAGS=$RUN_DIR/flags
mkdir -p "$LOGS" "$FLAGS"
exec >> "$LOGS/runner.log" 2>&1
say() { echo "$(date -u +%FT%TZ) $*"; }
rm -f "$RUN_DIR/RUNNER_DONE"
watchdog=""
finish() { [ -n "$watchdog" ] && kill "$watchdog" 2> /dev/null; say "runner exit $1"; echo "exit $1" > "$RUN_DIR/RUNNER_DONE"; }
trap 'finish $?' EXIT
trap 'exit 143' TERM INT

system_python=${PYTHON:-$(command -v python3 || echo /venv/main/bin/python)}
setting() { "$system_python" -c "import json,sys; print(eval(sys.argv[2], {'d': json.load(open(sys.argv[1]))}))" "$1" "$2"; }
RECIPE=inputs/gpu_box_recipe.json
deadline=$(setting inputs/box_choice.json 'int(d["teardown_deadline_unix"])') || { say "no teardown deadline"; exit 9; }
wait_s=$(setting $RECIPE 'int(60 * d["wait_for_orders_minutes"])') || exit 9
keep=$(setting $RECIPE 'd["keep_engine_minutes"]') || exit 9
# Only a recipe whose cards hold it names a count. Without one, vLLM chooses for the card.
parallel=$(setting $RECIPE 'd.get("parallel_replies") or ""') || exit 9
engine_args=()
[ -n "$parallel" ] && engine_args=(--parallel-replies "$parallel")
WORK='answer_gpu_work_orders\.py|VLLM::|fetch_signed|pip install|uv pip|uv venv'
# Only this runner's own process group is ever killed: a bare pattern would reach other programs of the machine.
group=$(ps -o pgid= -p $$ | tr -d ' ')
[ "$group" = "$$" ] || { say "not a process group of its own: start it with setsid"; exit 8; }
stopped() { [ -e "$FLAGS/stop" ] || [ "$(date +%s)" -ge "$deadline" ]; }
(
  trap - EXIT TERM INT
  until stopped; do sleep 15; done
  touch "$FLAGS/stop"; say "stop: the deadline, or flags/stop"
  pkill -TERM -g "$group" -f -- "$WORK"; sleep "${KILL_AFTER_SECONDS:-20}"; pkill -KILL -g "$group" -f -- "$WORK"
) &
watchdog=$!
say "started; $(( (deadline - $(date +%s)) / 60 )) minutes to the teardown deadline"

# Telemetry off; the Hub's cache stays where the capture gate exempts it.
export PYTHONPATH=$RUN_DIR PYTHONUNBUFFERED=1 VLLM_WORKER_MULTIPROC_METHOD=spawn VLLM_NO_USAGE_STATS=1 DO_NOT_TRACK=1 \
  HF_HUB_DISABLE_TELEMETRY=1 HF_HUB_OFFLINE=1 HF_HOME=/root/.cache/huggingface

if [ -z "${PYTHON:-}" ]; then
  (
    trap - EXIT TERM INT
    for manifest in models/*/_lfs_manifest.tsv; do
      "$system_python" script/analysis/petri_20261115/box/fetch_signed.py "$manifest" "$(dirname "$manifest")" || exit 1
    done
  ) > "$LOGS/fetch_weights.log" 2>&1 &
  fetch=$!
  version=$(setting $RECIPE 'd["engine"]["vllm"]')
  read -r -a pins <<< "$(setting $RECIPE '" ".join(d["engine"]["pip"])')"
  command -v uv > /dev/null 2>&1 || { curl -LsSf https://astral.sh/uv/install.sh | sh > "$LOGS/uv_install.log" 2>&1; }
  export PATH=/root/.local/bin:$PATH
  uv venv /venv/v312 --python "$(setting $RECIPE 'd["engine"]["python"]')" > "$LOGS/uv_venv.log" 2>&1 || { say "uv venv failed"; exit 10; }
  uv pip install --python /venv/v312/bin/python "${pins[@]}" > "$LOGS/uv_pip.log" 2>&1 || { say "install failed"; exit 11; }
  PYTHON=/venv/v312/bin/python
  uv pip freeze --python $PYTHON > "$LOGS/pip_freeze.txt" 2>&1
  $PYTHON -c 'import vllm, torch, transformers; print("VERSIONS", vllm.__version__, torch.__version__, transformers.__version__)' > "$LOGS/versions.txt" 2>&1
  tail -1 "$LOGS/versions.txt"
  grep -q "^VERSIONS $version " "$LOGS/versions.txt" || { say "vllm $version does not import"; exit 12; }
  nvidia-smi --query-gpu=name,memory.total,driver_version,power.limit --format=csv > "$LOGS/gpus.csv" 2>&1
  say "engine installed; waiting for the weights"
  wait "$fetch" || { say "the weights failed: $(grep -m1 -E 'FAIL' "$LOGS/fetch_weights.log")"; exit 13; }
  say "weights complete"
fi

cards=${TENSOR_PARALLEL_SIZE:-$(nvidia-smi -L | wc -l | tr -d ' ')}
failures=0
quiet_since=$(date +%s)
until stopped; do
  models=$("$PYTHON" script/family_grid/answer_gpu_work_orders.py --orders "$ORDERS" --list-models) || exit 14
  if [ -z "$models" ]; then
    [ -e "$FLAGS/no_more_orders" ] && break
    [ $(( $(date +%s) - quiet_since )) -ge "$wait_s" ] && { say "no new order for $wait_s s"; break; }
    sleep "${POLL_SECONDS:-10}"
    continue
  fi
  for model in $models; do
    stopped && break
    say "answering the orders of $model"
    "$PYTHON" script/family_grid/answer_gpu_work_orders.py --orders "$ORDERS" --model "$model" --weights "$RUN_DIR/models" \
      --tensor-parallel-size "$cards" --keep-engine-minutes "$keep" --closed-flag "$FLAGS/no_more_orders" \
      ${engine_args[@]+"${engine_args[@]}"} \
      >> "$LOGS/answer_work_orders.log" 2>&1 || { failures=$((failures + 1)); say "failed: $model"; }
  done
  [ "$failures" -ge 2 ] && { say "two failures: the box ends"; exit 15; }
  quiet_since=$(date +%s)
done
say "every order this box saw is answered or the box was stopped; $failures failures"
[ "$failures" -eq 0 ]

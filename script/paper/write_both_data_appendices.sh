#!/usr/bin/env bash
# Regenerate every table, fragment and placebo figure the paper inputs from out/,
# except diffing_*.tex and geometry_numbers.tex.
set -euo pipefail
cd "$(dirname "$0")/../.."

# The run, output and scope flags feed only the stage-organized document, which the
# paper does not input, so none is passed.
uv run python script/paper/write_data_appendix.py \
    --out-root out/main/secret_loyalties \
    --top-table

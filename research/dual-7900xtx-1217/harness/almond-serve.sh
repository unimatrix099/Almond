#!/usr/bin/env bash
# Start Almond's DeepSeek server on our box (Unsloth UD-Q2_K_XL files): ./almond-serve.sh [config] [port]
source /workspace/mroc_llama_workspace/rocm-env.sh
cd /workspace/almond-src/Almond
export ALMOND_HOME=$PWD DS41_POWER_TUNE=0 PYTHONPATH=/workspace/almond-src/pylib
exec python3 tools/v41/serve/serve_ds41.py --engine almond --port "${2:-8150}" --config "${1:-local/ds41-unsloth.json}"

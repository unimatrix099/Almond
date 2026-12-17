#!/usr/bin/env bash
# DeepSeek-V4.1-Flash-1214 UD-IQ1_M (UD-Q2_K_XL until 12-17, then UD-IQ2_XXS until 12-17) on 2x 7900 XTX (llama.cpp b13335, HIP).
# Usage: ./ds41.sh [server|cli] [extra llama args...]
# Settled 2026-12-16 (all experts in host RAM + 20 GB GPU expert cache, misses on CPU):
#   unsloth engine (default): ~8 tok/s decode (7.2-9.1), prompt 97-118 tok/s at 3K-12K tokens
#   mainline b13335:          ~6.5 tok/s decode (5.9-8.0), prompt 71-77 tok/s
# Tunables (env): NCMOE (MoE layers kept in host RAM, default 40 = all; fewer OOMs), CTX (default 32768),
#                 MOE_CACHE_MIB (GPU expert cache, default 20000), MOE_CPU_SHARE (default 1.0; 0 = upload misses, 3x slower), PORT (default 8081)
set -euo pipefail
# ENGINE=unsloth (default; unslothai/llama.cpp prebuilt
# b13171-mix-b01aa90 gfx110X). Its bundled ROCm 7.18 runtime fails here (hipStreamCreate "out of memory"
# with empty cards), so load our system ROCm 7.15 libs first and only take llama/ggml libs from the bundle.
# ENGINE=mainline: our HIP build of ggml-org b13335. Unsloth --moe-cache-mib auto/--fit do not apply (2 GPUs, -ot).
if [ "${ENGINE:-unsloth}" = unsloth ]; then
  source /workspace/mroc_llama_workspace/rocm-env.sh
  B=/workspace/mroc_llama_workspace/llm-rig/src/unsloth-llama-b13171-mix-b01aa90/bin
  export LD_LIBRARY_PATH="$ROCM_PATH/lib:$B"
else
  source /workspace/mroc_llama_workspace/rocm-env.sh
  B=/workspace/mroc_llama_workspace/llm-rig/src/llama.cpp-ds41/build/bin
  export LD_LIBRARY_PATH="$B:$LD_LIBRARY_PATH"
fi
M=/workspace/mroc_llama_workspace/llm-rig/models/DeepSeek-V4.1-Flash-1214-GGUF/UD-IQ1_M/DeepSeek-V4.1-Flash-1214-UD-IQ1_M-00001-of-00005.gguf

MODE="${1:-server}"; shift || true
NCMOE="${NCMOE:-40}"; CTX="${CTX:-32768}"; MOE_CACHE_MIB="${MOE_CACHE_MIB:-20000}"; MOE_CPU_SHARE="${MOE_CPU_SHARE:-1.0}"; PORT="${PORT:-8081}"

# HIP device 0 (PCI 0a) drives the monitors: list it second and give it less.
# FIT=1: leave -ngl/-ts/-c unset so llama.cpp's --fit (and Unsloth's --moe-cache-mib auto) can size them.
if [ "${FIT:-0}" = 1 ]; then SIZING=(--fit-ctx "$CTX"); else SIZING=(-ts 24,20 -ngl 99 -c "$CTX"); fi
COMMON=(
  -m "$M"
  -dev ROCm1,ROCm0 "${SIZING[@]}"
  --n-cpu-moe "$NCMOE" --moe-cache-mib "$MOE_CACHE_MIB" --moe-cache-cpu-share "$MOE_CPU_SHARE"
  --load-mode mmap --lazy-mode on
  -ot "per_layer_token_embd.weight=CPU"
  -t 16
  --jinja --temp 1.0 --top-p 1.0 --top-k 0 --min-p 0.0
)

case "$MODE" in
  server) exec "$B/llama-server" "${COMMON[@]}" --host 0.0.0.0 --port "$PORT" "$@" ;;
  cli)    exec "$B/llama-cli" "${COMMON[@]}" "$@" ;;
  *) echo "usage: $0 [server|cli] [args]" >&2; exit 1 ;;
esac

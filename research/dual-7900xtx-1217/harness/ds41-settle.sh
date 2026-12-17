#!/usr/bin/env bash
# Settled speed: 4 passes x 3 different 256-token generations (no thinking, greedy), then prefill at
# 1K/4K/8K/16K tokens (distinct text each so no prompt-cache help), each twice.
set -euo pipefail
U="http://127.0.0.1:${PORT:-8081}"
OUT=/workspace/mroc_llama_workspace/llm-rig/models/DeepSeek-V4.1-Flash-1214-GGUF/settle-results.txt
req() { curl -s "$U/v1/chat/completions" -H 'Content-Type: application/json' -d @- |
  python3 -c 'import json,sys;t=json.load(sys.stdin)["timings"];print("pp %5d tok @ %6.1f t/s | tg %3d tok @ %5.2f t/s" % (t["prompt_n"], t["prompt_per_second"], t["predicted_n"], t["predicted_per_second"]))'; }
body() { python3 -c '
import json,sys
print(json.dumps({"messages":[{"role":"user","content":sys.argv[1]}],"temperature":0,"top_k":1,"max_tokens":int(sys.argv[2]),
  "cache_prompt":False,"chat_template_kwargs":{"enable_thinking":False}}))' "$1" "$2"; }
PROMPTS=(
 "Explain how a B-tree insertion works, step by step, with a small example."
 "Write a short story about a lighthouse keeper who finds a message in a bottle."
 "Write a C function that parses an IPv4 address string into a uint32_t, with error handling, and explain it."
)
longtext() { python3 -c 'import random,sys;random.seed(int(sys.argv[2]));w="alpha beta gamma delta river stone cloud engine market signal garden copper winter planet violin harbor tiger museum".split();print(" ".join(random.choice(w) for _ in range(int(sys.argv[1]))))' "$1" "$2"; }
{
echo "== settle $(date -Is)"
for pass in 1 2 3 4; do for p in "${PROMPTS[@]}"; do echo "gen pass $pass: $(body "$p" 256 | req)"; done; done
for n in 1000 4000 8000 16000; do for rep in 1 2; do
  echo "prefill ~$n words rep $rep: $(body "$(longtext $((n*3/4)) $((n+rep))) Summarize the text above in one sentence." 16 | req)"
done; done
} | tee -a "$OUT"

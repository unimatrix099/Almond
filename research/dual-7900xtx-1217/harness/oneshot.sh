#!/usr/bin/env bash
# oneshot.sh N OUTDIR [extra engine args] - the a92 config's engine, one-shot greedy on eval/bridges.i32, N tokens.
# PROF=1 wraps it in rocprofv3 --kernel-trace --stats.
source /workspace/mroc_llama_workspace/rocm-env.sh
cd /workspace/almond-src/Almond
N=$1; O=$2; shift 2; mkdir -p "$O"
eval "$(python3 -c "
import json,shlex;d=json.load(open('${CFG:-local/ds41-unsloth-a92.json}'))
skip={'--conversation-cache-mib','--conversation-disk','--conversation-disk-gib'}
a=d['args']; out=[]; i=0
while i<len(a):
  if a[i] in skip: i+=2; continue
  out.append(a[i]); i+=1
print('ARGS=('+' '.join(shlex.quote(x) for x in out)+')')
for k,v in d['env'].items(): print('export %s=%s'%(k,shlex.quote(v)))
")"
export HIP_VISIBLE_DEVICES=1,0 ALMOND_DEC_PROF=1
CMD=(build-hip-fused/almond-engine "${ARGS[@]}" --ids-file ${IDS:-/workspace/almond-src/eval/bridges.i32} -n "$N" --temp 0 "$@")
if [ "${PROF:-0}" = 1 ]; then rocprofv3 --kernel-trace --memory-copy-trace --stats -d "$O/prof" -o run --output-format csv -- "${CMD[@]}" > "$O/out.txt" 2> "$O/err.txt"
else "${CMD[@]}" > "$O/out.txt" 2> "$O/err.txt"; fi
echo exit=$?

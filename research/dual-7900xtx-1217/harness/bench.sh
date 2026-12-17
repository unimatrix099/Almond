#!/usr/bin/env bash
# bench.sh [config] [label] - start Almond server, measure generation + prompt speed, stop it. Prints one result line.
set -uo pipefail
CFG="${1:-local/ds41-iq1m.json}"; LABEL="${2:-run}"
A=/workspace/almond-src/ar1217; U=http://127.0.0.1:8150
BASE_GEN=${BASE_GEN:-12.45}; BASE_PP=${BASE_PP:-253}
stop() { local p; p=$(ps -eo pid,args | awk '/serve_ds41.py/ && !/awk/{print $1}'); [ -n "$p" ] && kill -TERM $p; while ps -eo comm | grep -qx almond-engine; do sleep 1; done; }
stop
cd /workspace/almond-src/Almond
CD=$(python3 -c "import json,sys;a=json.load(open(sys.argv[1]))['args'];print(a[a.index('--conversation-disk')+1])" "$CFG"); rm -rf "$CD"
(nohup /workspace/almond-src/almond-serve.sh "$CFG" 8150 > $A/serve-last.txt 2>&1 &)
sleep 20
for i in $(seq 90); do
  curl -s -m 600 $U/v1/chat/completions -H 'Content-Type: application/json' -d '{"messages":[{"role":"user","content":"hi"}],"max_tokens":32}' 2>/dev/null | grep -q choices && break
  ps -eo comm | grep -qx almond-engine || { echo "$LABEL FAILED engine died"; tail -5 $A/serve-last.txt; exit 1; }
  sleep 5
done
python3 $A/bench.py $U "$LABEL" "$BASE_GEN" "$BASE_PP"; rc=$?
[ "${KEEP:-0}" = 1 ] || stop
exit $rc

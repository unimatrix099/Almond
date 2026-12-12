#!/usr/bin/env python3
"""run.py MODEL TAG SAMPLES - sends local/teacher-eval/prompts.json to the router, saves each answer and its thinking."""
import json, sys, time, urllib.request, pathlib
model, tag, n = sys.argv[1], sys.argv[2], int(sys.argv[3])
d = pathlib.Path(__file__).parent
out = d / "answers"; out.mkdir(exist_ok=True)
for s in range(n):
    for p in json.load(open(d / (sys.argv[4] if len(sys.argv) > 4 else "prompts.json"))):
        f = out / f"{p['id']}-{tag}-s{s}.json"
        if f.exists():
            continue
        body = json.dumps({"model": model, "messages": [{"role": "user", "content": p["prompt"]}], "max_tokens": 32768}).encode()
        t0 = time.time()
        r = json.load(urllib.request.urlopen(urllib.request.Request("http://127.0.0.1:8150/v1/chat/completions", body,
                                                                   {"Content-Type": "application/json"}), timeout=7200))
        m = r["choices"][0]["message"]
        json.dump({"model": model, "prompt": p["id"], "sample": s, "seconds": round(time.time() - t0, 1),
                   "content": m.get("content"), "reasoning": m.get("reasoning_content"), "timings": r.get("timings"),
                   "usage": r.get("usage"), "finish": r["choices"][0].get("finish_reason")}, open(f, "w"), ensure_ascii=False, indent=1)
        print(tag, p["id"], s, r.get("timings", {}).get("predicted_n"), r["choices"][0].get("finish_reason"), flush=True)

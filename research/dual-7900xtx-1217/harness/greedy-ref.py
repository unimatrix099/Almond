# Greedy outputs of a set of prompts from an OpenAI server -> JSON (for engine-vs-engine comparison).
import json,sys,urllib.request
U,OUT=sys.argv[1],sys.argv[2]
P=["What is the capital of Australia? Answer in one sentence.",
 "Compute 17*23 and show the steps briefly.",
 "Explain how a B-tree insertion works, step by step, with a small example.",
 "Write a Python function that returns the n-th Fibonacci number iteratively.",
 "List the planets of the solar system in order from the Sun.",
 "Translate to French: 'The weather is nice today, let's go for a walk.'",
 "What causes the seasons on Earth? Two sentences.",
 "Write a haiku about a lighthouse."]
res=[]
for p in P:
    b=json.dumps({"messages":[{"role":"user","content":p}],"temperature":0,"top_k":1,"max_tokens":120,"cache_prompt":False,
                  "chat_template_kwargs":{"enable_thinking":False}}).encode()
    r=json.load(urllib.request.urlopen(urllib.request.Request(U+"/v1/chat/completions",b,{"Content-Type":"application/json"}),timeout=900))
    res.append({"prompt":p,"text":r["choices"][0]["message"]["content"]}); print(repr(res[-1]["text"][:100]),flush=True)
json.dump(res,open(OUT,"w"),indent=1,ensure_ascii=False)

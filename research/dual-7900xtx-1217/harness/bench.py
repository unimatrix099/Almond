import json,sys,random,urllib.request,statistics,time,os
U,label,bg,bp=sys.argv[1],sys.argv[2],float(sys.argv[3]),float(sys.argv[4])
def req(text,n):
    b=json.dumps({"messages":[{"role":"user","content":text}],"temperature":0,"top_k":1,"max_tokens":n,"cache_prompt":False,
                  "chat_template_kwargs":{"enable_thinking":False}}).encode()
    r=json.load(urllib.request.urlopen(urllib.request.Request(U+"/v1/chat/completions",b,{"Content-Type":"application/json"}),timeout=1800))
    t=r["timings"]; return t["prompt_n"],t["prompt_per_second"],t["predicted_per_second"]
import glob
_W=None
def long(words,seed):
    # real prose (the engine's docs), a different slice per seed; SYNTH=1 = the old 18-word random text
    global _W
    if os.environ.get('SYNTH'):
        random.seed(seed);w="alpha beta gamma delta river stone cloud engine market signal garden copper winter planet violin harbor tiger museum".split()
        return " ".join(random.choice(w) for _ in range(words))
    if _W is None:
        _W=" ".join(open(f,errors='ignore').read() for f in sorted(glob.glob('/workspace/almond-src/Almond/docs/**/*.md',recursive=True))).split()
    o=(seed*7919*13)%(len(_W)-words-1)
    return "Summarize the following notes.\n\n"+" ".join(_W[o:o+words])
P=["Explain how a B-tree insertion works, step by step, with a small example.",
   "Write a short story about a lighthouse keeper who finds a message in a bottle.",
   "Write a C function that parses an IPv4 address string into a uint32_t, with error handling, and explain it."]
req(P[0],64)
import os
if os.environ.get('Q4K'):
    out=[]
    for w_,sd in ((560,11),(2250,12),(2250,13),(560,15)):
        t0=time.time(); n,sp,_=req(long(w_,sd)+'\nReply with OK.',8); out.append('%dtok@%.0f/%.1fs'%(n,sp,time.time()-t0))
    print('%s Q4K %s'%(label,' '.join(out))); sys.exit(0)
if os.environ.get('QUICK'):
    g=[req(p,160)[2] for p in P[:2]]; sh=[req(q,8)[1] for q in ('Name three prime numbers.','What colour is the sky on a clear day?','Give me one synonym for the word happy, and one antonym as well please.')]; print('%s QUICK gen=%s short=%s'%(label,'/'.join('%.2f'%x for x in g),'/'.join('%.1f'%x for x in sh))); sys.exit(0)
g=[req(p,240)[2] for p in P]
short=[req(q,8)[1] for q in ("Name three prime numbers.","What colour is the sky on a clear day?")]
mid=[req(long(w,sd)+'\nReply with OK.',8) for w,sd in ((35,21),(90,22),(170,23))]
pp={}; walls=[]
for words,seed in ((560,11),(2250,12),(2250,13),(9000,14)):
    t0=time.time(); n,s,_=req(long(words,seed)+"\nReply with OK.",8); walls.append('%dtok=%.1fs'%(n,time.time()-t0)); pp.setdefault(words,[]).append(s)
k=sorted(pp); p764,p3k,p12k=(statistics.mean(pp[x]) for x in k)
gen=statistics.median(g); score=((gen/bg)*(p3k/bp))**0.5
print('   mid: '+' '.join('%dtok@%.0f'%(n,s) for n,s,_ in mid));print('   wall(prompt+8tok): '+' '.join(walls));print("%s gen=%.2f (%s) short=%.1f pp764=%.0f pp3k=%.0f pp12k=%.0f score=%.4f"%(label,gen,"/".join("%.1f"%x for x in g),statistics.mean(short),p764,p3k,p12k,score),flush=True)

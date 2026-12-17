import json,sys,os
a,b=json.load(open(sys.argv[1])),json.load(open(sys.argv[2]))
for x,y in zip(a,b):
    s,t=x["text"],y["text"]; n=next((i for i,(c,d) in enumerate(zip(s,t)) if c!=d),min(len(s),len(t)))
    print("%-60s identical-prefix %4d / %4d chars %s"%(x["prompt"][:60],n,max(len(s),len(t)),"(identical)" if s==t else ""))

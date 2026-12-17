# mk.py OUT [-ENVKEY] [ENVKEY=VAL] [--arg=VAL] ... : derive a config from local/ar-cur.json
import json,sys
c=json.load(open('/workspace/almond-src/Almond/local/ar-cur.json')); a=c['args']
for x in sys.argv[2:]:
    if x.startswith('--'):
        k,v=x.split('=',1)
        if k in a: a[a.index(k)+1]=v
        else: a+= [k,v]
    elif x.startswith('-'): c['env'].pop(x[1:],None)
    else:
        k,v=x.split('=',1); c['env'][k]=v
json.dump(c,open('/workspace/almond-src/Almond/local/'+sys.argv[1],'w'),indent=2)

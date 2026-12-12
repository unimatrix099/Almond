
import sys
ns = {}
exec(open(sys.argv[1]).read(), ns)
res = {}
# LRU
try:
    L = ns["LRUCache"]; c = L(2); c.put(1,1); c.put(2,2); assert c.get(1)==1; c.put(3,3)
    ok = [c.get(2) is None, c.get(1)==1, c.get(3)==3]
    c = L(2); c.put(1,1); c.put(1,10); c.put(2,2); ok.append(c.get(1)==10 and c.get(2)==2)
    c = L(1); c.put(1,1); c.put(2,2); ok.append(c.get(1) is None and c.get(2)==2)
    c = L(2); c.put("a",1); c.put("b",2); c.get("a"); c.put("c",3); ok.append(c.get("b") is None and c.get("a")==1)
    res["lru"] = f"{sum(ok)}/{len(ok)}"
except Exception as e: res["lru"] = "ERR " + repr(e)[:80]
try:
    m = ns["merge_intervals"]; ok=[]
    ok.append(m([])==[])
    ok.append(list(map(tuple,m([(1,3),(4,6)])))==[(1,6)])
    ok.append(list(map(tuple,m([(1,3),(5,6)])))==[(1,3),(5,6)])
    ok.append(list(map(tuple,m([(5,8),(1,2),(2,4)])))==[(1,8)])
    ok.append(list(map(tuple,m([(1,10),(2,3)])))==[(1,10)])
    x=[(3,4),(1,2)]; m(x); ok.append(x==[(3,4),(1,2)])
    try: m([(3,1)]); ok.append(False)
    except ValueError: ok.append(True)
    ok.append(list(map(tuple,m([(-5,-3),(-2,0),(2,2)])))==[(-5,0),(2,2)])
    ok.append(list(map(tuple,m([(1,1)])))==[(1,1)])
    res["merge"] = f"{sum(ok)}/{len(ok)}"
except Exception as e: res["merge"] = "ERR " + repr(e)[:80]
print(res)

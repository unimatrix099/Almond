import sys, time
ns={}; exec(open(sys.argv[1]).read(), ns); f=ns["count_digit_sum_mod"]
bf=lambda n,k: sum(1 for m in range(1,n+1) if sum(map(int,str(m)))%k==0)
ok=all(f(n,k)==bf(n,k) for n in [0,1,9,10,99,100,2026,9999,12345] for k in [1,2,3,7,13,200])
t=time.time(); v=f(10**18,7); dt=time.time()-t
t2=time.time(); f(10**18,200); dt2=time.time()-t2
print("brute-force match:",ok,"| 1e18,7 =",v, v==142857142856594041, f"{dt:.3f}s", f"k=200 {dt2:.3f}s")

from investment import *

def batch(p,c,k,q,f,o,w,chem,b,cf,detail=False):
    q,f,o=np.broadcast_arrays(q,f,o)
    per=q.reshape(-1,1)*p.n/k
    src=(p,c,b,cf,w,k,q,f,o)
    design=simulate(*src,sizing=True)
    fail=simulate(*src,sizing=True,failed=True)
    day=simulate(*src,peak=True)
    s=simulate(*src)
    hot=design.t+design.delta
    ceiling=chem.limit(hot)
    z=np.floor(ceiling*1000-2)/1000
    drift=prices().drift['DE-2']
    def balance(s):
        return water(s,z,drift,per)
    annual=balance(s)
    peak=balance(day)
    bills=expense(c,k,s,w,z,per)
    make=annual[-1]@w.h*.06
    load=s.total.max(1)
    spare=np.minimum.reduce([1-make/p.alloc,1-load/p.spare,1-peak[-1][:,0]*1440/p.day,1-peak[2][:,0]*1440/p.dis])
    valid=np.logical_and.reduce([v.ok.all(1) for v in (s,design,fail,day)])&(ceiling[:,0]>2)
    if detail:return Row(s=s,design=design,fail=fail,day=day,ann=annual,peak=peak,price=bills,limit=ceiling,z=z,valid=valid,slack=spare,
        psi=chem.psi(hot,z),drift=drift,make=make,load=load)
    return valid,spare,bills[-1]

def choose(p,cs,w,chem,b,cf):
    c,k,q,f,o,z,e,m=basic(p,cs)
    s=simulate(p,c,b,cf,w,k,q,f,o)
    base=expense(c,k,s,w,z,p.n*q/k,e,m)[-1].item()
    trials=[];count=0
    for c in cs:
        if c.db>102 or c.bhp>c.hp:continue
        for k in range(p.n,int(p.high*p.n/(c.nom*b[6]))+1,p.n):
            lo=max(p.low,k*c.nom*b[6]/p.n,k*c.lo/p.n)
            hi=min(p.high,(k-1)*min(c.hi,c.nom*b[7])/p.n)
            if lo>hi or not place(p,c,k):continue
            checked=set()
            def search(flows,floors,offsets):
                nonlocal count
                candidates=sorted(set((round(a,3),round(y,3),round(z,3)) for a,y,z in product(flows,floors,offsets)
                                      if lo<=a<=hi and p.tmin<=y<=p.tmax and z>=0)-checked)
                count+=len(candidates);checked.update(candidates)
                for i in range(0,len(candidates),256):
                    a=np.array(candidates[i:i+256])
                    ok,margin,cost=batch(p,c,k,*a.T,w,chem,b,cf)
                    for j in np.where(ok)[0]:
                        trials.append((float(cost[j]),float(margin[j]),c.name,k,*map(float,a[j])))
            search(np.linspace(lo,hi,10),[p.tmin,*np.arange(p.tmin+5,86,5)],np.arange(4,15,1))
            feasible=[t for t in trials if t[2:4]==(c.name,k) and t[1]>=0]
            if not feasible:continue
            for dx,df,do in ((4,1,.25),(1,.25,.05)):
                center=min((v for v in feasible if v[1]>.0003),default=min(feasible))
                a,y,z=center[4:]
                search(a+dx*np.arange(-5,6),y+df*np.arange(-3,4),z+do*np.arange(-4,5))
                feasible=[t for t in trials if t[2:4]==(c.name,k) and t[1]>=0]
    passed=[v for v in trials if v[1]>=0]
    if not passed:raise ValueError('No feasible configuration '+p.name)
    best=min(passed)
    # A small utility reserve protects the selection against rounding of tabular inputs.
    robust=min((v for v in passed if v[1]>.0015 and v[0]-best[0]<.008*max(0,base-best[0])),default=best)
    print('RANGE',p.name,len(passed),count,round(base),round(base-best[0]),robust,flush=True)
    reserve=max((v for v in passed if v[0]-best[0]<.008*max(0,base-best[0])),key=lambda v:v[1],default=robust)
    return Row(best=best,robust=robust,reserve=reserve,base=base,count=count,feasible=len(passed))
if __name__=='__main__':
    ps,cs,b,cf=equipment();w=weather();chem=chemistry()
    for p in ps:
        x=choose(p,cs,w,chem,b,cf)
        _,_,name,k,q,f,o=x.robust
        ans=batch(p,one(c for c in cs if c.name==name),k,q,f,o,w,chem,b,cf,True)
        print(ans.make,ans.load,ans.z,ans.design.t,ans.fail.t,ans.peak[-1]*1440)

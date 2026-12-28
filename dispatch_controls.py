"""Refine a feasible shortlist near changes in peak electrical demand or water supply.
Use the participant correlations only. Never import a grading package.
"""
from select_tower import batch,np,one,math
from itertools import product
def local_options(p,cells,w,chem,b,cf,row,reserve):
    prior=row['selected']
    price,head,name,k,q,f,o=prior
    c=one(x for x in cells if x.name==name)
    low=max(p.low,k*c.nom*b[6]/p.n,k*c.lo/p.n)
    high=min(p.high,(k-1)*min(c.hi,c.nom*b[7])/p.n)
    if not (low<=q<=high and p.tmin<=f<=p.tmax and o>=0 and 0<=reserve<=head):
        raise ValueError('Invalid incumbent')
    tried=set()
    eligible=[]
    tested=ok=0
    reject=None
    def sweep(flows,floors,offsets):
        nonlocal tested,ok,reject
        grid=sorted(set((round(x,3),round(y,2),round(z,2))for x,y,z in product(flows,floors,offsets)
                        if low<=x<=high and p.tmin<=y<=p.tmax and z>=0)-tried)
        tried.update(grid)
        for i in range(0,len(grid),64):
            point=np.asarray(grid[i:i+64],float)
            a=batch(p,c,k,*point.T,w,chem,b,cf,True)
            # Recheck all periods before applying the nominal utility buffer.
            for j in range(len(point)):
                tested+=1
                x,y,z=map(float,point[j])
                cost=float(a.price[-1][j]);slack=float(a.slack[j])
                if not (math.isfinite(cost)and math.isfinite(slack)and cost>0 and a.valid[j]):continue
                rec=[cost,slack,name,k,x,y,z]
                if slack>=0:ok+=1
                if slack<reserve:
                    if reject is None or cost<reject['trial'][0]:
                        reject=dict(trial=rec,spare_kw=float(p.spare-a.load[j]),spare_kgal=float(p.alloc-a.make[j]))
                    continue
                # Verify that the machine count is sufficient at the chosen temperature.
                if np.min(a.s.cap[j]-a.s.tons)<-1e-6:continue
                eligible.append(rec)
    sweep([q],f+np.arange(-4,5)*.5,o+np.arange(-8,9)*.2)
    rough=min(eligible,key=lambda x:x[0],default=prior)
    ff,oo=rough[-2:]
    sweep([q],ff+np.arange(-6,7)*.1,oo+np.arange(-10,11)*.03)
    _,_,_,_,_,ff,oo=min(eligible,key=lambda x:x[0],default=prior)
    sweep([q],ff+np.arange(-5,6)*.02,oo+np.arange(-4,5)*.01)
    sweep(np.linspace(low,high,7),[ff,f],oo+np.arange(-4,5)*.1)
    selected=prior
    for choice in sorted(eligible,key=lambda x:(x[0],-x[1])):
        if choice[0]>=price-.10:break
        # Vectorized batches can stop on a different iteration than their scalar member.
        result=batch(p,c,k,*choice[4:],w,chem,b,cf,True)
        cost=result.price[-1].item()
        if (result.valid.item() and result.slack.item()>=reserve and cost<price-.10
            and np.min(result.s.cap-result.s.tons)>=-1e-6):
            selected=[cost,result.slack.item(),*choice[2:]]
            break
    return dict(row,selected=selected,additional_evaluations=tested,additional_eligible=len(eligible)),dict(
        prior=prior,chosen=selected,improvement=price-selected[0],trials=tested,eligible=len(eligible),without_reserve=ok,excluded=reject)


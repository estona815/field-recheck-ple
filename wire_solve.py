"""Joint catalogue selection with upstream voltage, stock and volume constraints."""
import numpy as np
from scipy.optimize import milp,Bounds,LinearConstraint
from wire_choices import menu
from wire_inputs import read
from types import SimpleNamespace as NS
def paths(d):
    incoming={r.dst:k for k,r in d.lines.items()}
    assert len(incoming)==len(d.lines)
    result={}
    for name,r in d.lines.items():
        chain=[name]
        while d.lines[chain[-1]].src in incoming:
            u=incoming[d.lines[chain[-1]].src]
            if u in chain:raise ValueError('cyclic source')
            chain.append(u)
        assert d.lines[chain[-1]].service
        result[name]=chain[::-1]
    return result
def optimize(d,opts,buffer=0,local=False):
    paths_by_id=paths(d)
    large=sorted({x.c.size for g in opts for x in g if x.c.area>=100000})
    ccc=sorted({x.total for g in opts for x in g if x.total})
    n=len(opts)
    start=n+len(large)
    end=start+len(ccc)
    coeff=[];lb=[];ub=[]
    def constrain(row,minimum=-np.inf,maximum=np.inf):
        coeff.append(row);lb.append(minimum);ub.append(maximum)
    def vec(f):
        return np.array([sum(f(v) for v in group) for group in opts]+[0.]*(end-n))
    for k,r in d.lines.items():
        constrain(vec(lambda v:int(v.r.id==k)),1,1)
        path=paths_by_id[k]
        if local:continue
        chain=vec(lambda v:v.pct if v.r.id in path else 0.)
        if r.fire:
            constrain(chain,maximum=5-buffer)
            constrain(chain+vec(lambda v:v.pct*(r.locked/r.vd-1) if v.r.id==k else 0),maximum=15-buffer)
        else:constrain(chain,maximum=(d.rules.maxfeeder if r.feeder else d.rules.maxtotal)-buffer)
    if not local:
        constrain(vec(lambda v:v.width),maximum=d.env.width*.9)
        for j,t in enumerate(large,n):
            for k in d.lines:
                count=vec(lambda v:int(v.c.size==t and v.r.id==k))
                if count.any():
                    count[j]=-1
                    constrain(count,maximum=0.)
        flag=np.zeros(end);flag[n:start]=1
        constrain(flag,maximum=d.rules.stock_limit)
    pick=np.zeros(end);pick[start:]=1
    constrain(pick,1,1)
    for j,count in enumerate(ccc,start):
        row=vec(lambda v:v.n*v.r.ccc if v.total==count else 0.)
        row[j]=-count
        constrain(row,0,0)
    best=None
    for bulk in (True,False):
        amount=vec(lambda v:v.feet)
        constraint=LinearConstraint(np.vstack([*coeff,amount]),[*lb,d.stock.threshold if bulk else 0],[*ub,np.inf if bulk else d.stock.threshold-1])
        costs=vec(lambda v:v.full-(v.rebate if bulk else 0))
        fit=milp(costs,integrality=np.ones(end),bounds=Bounds(0,1),constraints=constraint,
            options=dict(mip_rel_gap=1e-8,time_limit=50,threads=1))
        if fit.status==2:continue
        if not fit.success:raise ValueError(fit.message)
        if best and best.cost<=fit.fun:continue
        chosen={v.r.id:v for x,g in zip(fit.x,opts) if x>.5 for v in g}
        assert set(chosen)==set(d.lines)
        cumulative={k:sum(chosen[n].pct for n in p) for k,p in paths_by_id.items()}
        spare={k:(5 if r.fire else d.rules.maxfeeder if r.feeder else d.rules.maxtotal)-cumulative[k] for k,r in d.lines.items()}
        best=NS(lines=chosen,paths=paths_by_id,chain=cumulative,spare=spare,cost=fit.fun,bulk=bulk,buffer=buffer,local=local)
    return best
def stats(p):
    if p is None:return None
    return dict(installed_usd=round(p.cost,2),used_sizes=len({a.c.size for a in p.lines.values() if a.c.area>=100000}),
        drop_reserve_pp=round(min(p.spare.values()),6),violations=sum(q<0 for q in p.spare.values()),
        footage=sum(v.feet for v in p.lines.values()),tray_in=round(sum(v.width for v in p.lines.values()),4))
def plans(d,m):
    opts=[]
    for pad in [0,.1,.2]:
        x=optimize(d,m,pad)
        if x and all(abs(v.cost-x.cost)>.01 for v in opts):opts.append(x)
    return opts
if __name__=='__main__':
    d=read();m=menu(d)
    for v in [optimize(d,m,local=True),*plans(d,m)]:
        print(stats(v))
        if not v or v.local or v.buffer:continue
        for k in sorted(v.lines):
            a=v.lines[k]
            print(k,a.n,a.c.mat,a.c.size,a.g.size,round(a.amp,2),round(a.pct,2),round(v.chain[k],2),a.ducts,round(a.rise,2))

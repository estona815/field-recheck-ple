"""Evaluate physically coupled cable alternatives. All distances in ft except duct geometry in inches."""
from math import hypot,pi,sqrt,log
from itertools import combinations,product
from types import SimpleNamespace as NS
from functools import lru_cache
import numpy as np

def drop(r,c,n):
    x=c.steel if not (r.tray or r.bank) else c.pvc
    z=c.r*r.pf+x*sqrt(1-r.pf*r.pf)
    volts=(2 if r.ph==1 else sqrt(3))*r.vd*r.length*z/(n*1000)
    return x,volts,100*volts/r.volt

def rated(d,r,c,rise=0,total=0):
    e=d.env
    lug=(c.air if r.tray else c.race)[int(r.cap==75)]
    if r.tray:
        od=c.od*.0254
        resistance=1/(pi*od*e.h)
        sun=e.absorptivity*e.solar*od*resistance
        return min(lug,sqrt(max(0,90-r.ambient-sun)/(c.r90*resistance*(1+.06*(total-3)))))
    if not r.bank:
        return min(lug,c.race[2]*sqrt((90-r.ambient)/60)*min(1,sqrt(3/r.ccc)))
    b=d.banks[r.bank]
    metal=(c.area**.5)/1000
    ri=3.5*log(c.od/metal)/(2*pi)
    rd=.4+6*log(b.outer/b.inner)/(2*pi)
    re=e.soil*log(4*b.depth/b.outer)/(2*pi)
    rb=(e.concrete-e.soil)*log(4*b.depth/b.db)/(2*pi)
    return min(lug,sqrt(max(0,90-r.ambient-rise)/(r.ccc*c.r90*(ri+rd+re+rb))))
def fitting(d,r,n,c,g):
    if r.tray:return 0.
    if r.bank:sizes={0.:d.banks[r.bank].inner}
    else:sizes=d.stock.race
    for t,diam in sizes.items():
        if not r.bank and t<c.ref:continue
        if (r.ccc*c.od**2+g.od**2)>.4*diam**2:continue
        if 2.8<=diam/c.od<=3.2:continue
        return t
    return None
def minimum_ground(r):
    # Copper selection at device steps, as referenced in the simulation's 250.122 schedule.
    return next(s for cut,s in [(15,'14'),(20,'12'),(60,'10'),(100,'8'),(200,'6'),(300,'4'),(400,'3'),
        (500,'2'),(600,'1'),(800,'1/0'),(1000,'2/0'),(1200,'3/0'),(1600,'4/0'),(2000,'250 kcmil')] if r.oc<=cut)
def choices(d,r,n,total=0):
    s=d.stock
    for mat in ('CU','AL'):
        reference=None
        for size in s.sizes[:s.sizes.index(r.largest)+1]:
            c=s.catalog[mat,size]
            if (mat=='AL' and c.area<40000) or (n>1 and c.area<100000):continue
            amp=rated(d,r,c,0,total)
            if n*amp<r.demand:continue
            if reference is None:reference=c
            x,volts,pct=drop(r,c,n)
            if pct>(5 if r.fire else d.rules.maxfeeder if r.feeder else d.rules.maxbranch):continue
            yield NS(r=r,c=c,n=n,x=x,volts=volts,pct=pct,amp=amp,base=reference,ducts=(),heats=(),rise=0.,
                total=total,watts=r.ccc*c.r90*(r.load/n)**2)
def complete(d,a):
    r,c,n=a.r,a.c,a.n
    s=d.stock
    base=s.catalog['CU',minimum_ground(r)]
    need=base.area*c.area/a.base.area
    g=next((s.catalog['CU',name] for name in s.sizes if s.catalog['CU',name].area>=need-1e-7),None)
    if g is None:return
    t=fitting(d,r,n,c,g)
    if t is None:return
    a.g=g
    a.trade=t
    a.width=n*(r.ccc*c.od+g.od) if r.tray else 0
    a.feet=n*(r.ccc+1)*r.length
    a.lines=[]
    for cat,part,count,unit,prices in [('conductor',c.mat+' '+c.size,r.length*n*r.ccc,'ft',c.cost),
        ('conductor','EGC CU '+g.size,r.length*n,'ft',g.cost),('termination',c.size,2*n,'set-end',c.term),
        ('raceway',str(t)+' in',n*r.length if t else 0,'ft',s.steel.get(t,[0,0]))]:
        if count:a.lines.append((cat,r.id+' '+part,count,unit,*(round(p*count,6) for p in prices)))
    a.full=sum(m+l for *_,m,l in a.lines)
    a.rebate=sum(m+l for k,*_,m,l in a.lines if k=='conductor')*s.discount
    return a
def positions(bank,counts):
    def recur(pool,counts):
        if not counts:
            yield ()
            return
        for chosen in combinations(pool,counts[0]):
            for tail in recur([p for p in pool if p not in chosen],counts[1:]):yield chosen+tail
    return list(recur(range(len(bank.points)),counts))
def ampacity_reference(d,r,material,n,rise,total=0):
    """Use the installed arrangement's thermal environment, before voltage screening."""
    for size in d.stock.sizes:
        item=d.stock.catalog[material,size]
        if item.area>d.stock.catalog[material,r.largest].area:continue
        if material=='AL' and item.area<d.stock.catalog['AL','4'].area:continue
        if n>1 and item.area<d.stock.catalog[material,'1/0'].area:continue
        if rated(d,r,item,rise,total)*n+1e-8>=r.demand:return item
    raise ValueError('No ampacity reference under current occupancy')

def thermal(d,label,rows):
    b=d.banks[label]
    names=list(b.points)
    def cross(a,b):
        (x,y),(u,v)=a,b
        return 0 if a==b else d.env.soil/(2*pi)*log(hypot(x-u,y+v)/hypot(x-u,y-v))
    mat=np.array([[cross(a,c) for a in b.points.values()] for c in b.points.values()])
    for counts in product(*(range(1,r.sets+1) for r in rows)):
        sets=[list(choices(d,r,n)) for r,n in zip(rows,counts)]
        if not all(sets) or sum(counts)>len(names):continue
        indices=np.array(positions(b,counts))
        sections=np.cumsum([0,*counts])
        blocks=np.stack([mat[indices[:,:,None],indices[:,None,lo:hi]].sum(-1) for lo,hi in zip(sections,sections[1:])],axis=2)
        for group in product(*sets):
            rises=(blocks*np.array([a.watts for a in group])).sum(2)
            limits=[]
            for a in group:
                b0=a.r
                # Delta allowed after subtracting self heat, prior to lug cap.
                raw=NS(**vars(a.c));raw.race=[1e5]*3
                cold=rated(d,b0,raw)
                limits+=[(90-b0.ambient)*(1-(b0.demand/(a.n*cold))**2)]*a.n
            worst=np.max(rises-np.array(limits),axis=1)
            j=int(np.argmin(worst))
            if worst[j]>1e-8:continue
            values=[]
            for a,lo,hi in zip(group,sections,sections[1:]):
                v=NS(**vars(a))
                v.ducts=tuple(names[k] for k in indices[j,lo:hi])
                v.heats=tuple(float(t) for t in rises[j,lo:hi])
                v.rise=max(v.heats)
                v.amp=rated(d,v.r,v.c,v.rise)
                assert v.amp*v.n>=v.r.demand-1e-7
                v.base=ampacity_reference(d,v.r,v.c.mat,v.n,v.rise,v.total)
                values.append(complete(d,v))
            if all(values):yield tuple(values)
def menu(d):
    options=[]
    tray=[r for r in d.lines.values() if r.tray]
    for label in d.banks:
        options.extend(thermal(d,label,[r for r in d.lines.values() if r.bank==label]))
    for r in d.lines.values():
        if r.bank:continue
        totals=range(sum(t.ccc for t in tray),sum(t.ccc*t.sets for t in tray)+1,3) if r.tray else [0]
        for n in range(1,r.sets+1):
            for total in totals:
                for v in choices(d,r,n,total):
                    if complete(d,v):options.append((v,))
    return options
if __name__=='__main__':
    from wire_inputs import read
    from collections import Counter
    d=read()
    m=menu(d)
    print(len(m),Counter(a.r.id for g in m for a in g))
    print([(k,round(min((a.pct for g in m for a in g if a.r.id==k),default=-1),2)) for k in d.lines])
    print('tray',[(n,[(k,round(min((g[0].width for g in m if g[0].r.id==k and g[0].total==n),default=-1),2)) for k,v in d.lines.items() if v.tray]) for n in (12,15,18)])


"""Wind experiment for orthogonal roof outlines. No stored solutions."""
from wind_data import collect
from membrane import Mesh
import numpy as np
import math,json
from pathlib import Path
def interior(r,x,y):
    result=np.zeros(x.shape,dtype=bool)
    for (u,v),(s,t) in zip(r[:-1],r[1:]):
        assert u==s or v==t
        if u==s:result^=(x<u)&((y>v)!=(y>t))
    return result

def build(source,step):
    s=source;poly=s['outer'];W,H=poly.max(0)
    def inside(x,y):
        mask=interior(poly,x,y)
        for v in s['voids']:mask&=~interior(v,x,y)
        return mask
    m=Mesh(W,H,step,inside);X,Y=m.nodes.T
    k=s['props']
    for p in s['legs']:m.pier(p['id'],p['xy'],p['axis'],p['k'])
    labels=np.zeros(len(m.cells),int)
    for i,(name,(a,b)) in enumerate(s['zones'].items()):
        cells=np.all((a<m.centres)&(m.centres<b),axis=1)
        assert not np.any(labels[cells])
        labels[cells]=i+1
    assert labels.min()>0
    area=np.bincount(labels)[1:]*step**2
    F=m.loads(12)
    # Integrate each patch against the local linear basis even when a panel ends inside the interval.
    check=np.zeros(2);mass=np.bincount(m.cells.ravel(),minlength=len(m.nodes))*step**2/4
    for a in s['panels'].values():
        i=a['v'];z=1-i
        idx,axis=m.line(*s['lines']['C-'+a['line']])
        assert i==axis
        u=m.nodes[idx,i]
        low=np.maximum(a['lo'],u[:-1]);high=np.minimum(a['hi'],u[1:])
        lengths=np.clip(high-low,0,None);t=((high+low)*.5-u[:-1])/step
        assert np.isclose(lengths.sum(),a['hi']-a['lo'])
        w=lengths[:,None]*a['intensity']
        F[2*idx[:-1]+z,:8]+=w*(1-t[:,None])
        F[2*idx[1:]+z,:8]+=w*t[:,None]
        check[z]+=a['intensity'][0]*(a['hi']-a['lo'])
    assert np.allclose(check,F[:,0].reshape(-1,2).sum(0))
    dx=X-np.average(X,weights=mass);dy=Y-np.average(Y,weights=mass)
    torque=(dx*dx+dy*dy)@mass
    for j,(base,e,B,axis) in enumerate([(0,.15,W,1),(0,-.15,W,1),(2,.15,H,0),(2,-.15,H,0)],8):
        F[:,j]=.75*F[:,base]
        M=e*B*abs(F[axis::2,j].sum())
        d=mass*(M/torque)
        F[::2,j]-=dy*d;F[1::2,j]+=dx*d
        assert np.isclose(dx@(dx*d)+dy@(dy*d),M)
    # All downstream responses are ASD. Member capacities are also on that basis.
    return m,labels-1,area,F*.60

def analyze(s,mesh,did,bid):
    m,lab,area,F=mesh;v=s['props'];steel=v['Ec_steel']
    deck=[s['decks'][i] for i in did];bars=[s['bars'][i] for i in bid]
    m.Kbar.clear()
    for (key,(a,b)),r in zip(s['lines'].items(),bars):m.bar(key,a,b,r['area'])
    east,north=s['framing']['east-west'],s['framing']['north-south']
    special=np.array([k==v['special'] for k in s['zones']])
    gx=steel*east[1]/east[0]/12
    gy=steel*north[1]/np.where(special,s['span'],north[0])/12
    G=np.array([d['G'] for d in deck])*np.where(special,v['multiply'],1.)
    m.factor(gx,gy[lab],G[lab])
    r=m.response(F)
    assert max(r['residual'])<1e-6 and np.max(abs(r['equilibrium']))<1e-4
    q=r['displacement'];U,V=q[::2],q[1::2]
    ref=np.array([np.average([q[j] for _,j,k in m.support if j%2==i],axis=0,weights=[k for _,j,k in m.support if j%2==i]) for i in (0,1)])
    delta=np.array([abs(x-u).max(0) for x,u in zip([U,V],ref)])
    drift=max(abs(q[j]).max() for _,j,k in m.support)
    plf=np.abs(r['plf'])
    flow=np.array([plf[lab==i].max(0) for i in range(len(deck))])
    util=np.array([f.max()/d['capacity'] for f,d in zip(flow,deck)])
    costdeck=area*np.array([d['price'] for d in deck])
    forces=np.array([values[np.argmax(abs(values),axis=0),np.arange(F.shape[1])] for values in r['bar'].values()])
    barutil=np.array([max(f.max()/d['ten'],-f.min()/d['comp']) for f,d in zip(forces,bars)])
    lengths=np.array([np.linalg.norm(np.subtract(a,b)) for a,b in s['lines'].values()])
    costbar=lengths*np.array([d['weight'] for d in bars])*v['cost_bar']
    panels={k:np.zeros(12) for k in s['panels']};reactions={};stations={}
    for p in s['legs']:
        name=p['line'];reaction=r['reactions'][p['id']]
        panels[p['mark']]+=reaction
        reactions[name]=reactions.get(name,0)+reaction
    for name in reactions:
        a,b=s['lines']['C-'+name];axis=int(a[0]==b[0])
        mask=np.isclose(abs(m.centres[:,1-axis]-a[1-axis]),m.h/2)&(m.centres[:,axis]>a[axis])&(m.centres[:,axis]<b[axis])
        ids=np.flatnonzero(mask)
        assert len(ids)==round((b[axis]-a[axis])/m.h)
        for fraction in (.25,.50,.75):
            station=a[axis]+fraction*(b[axis]-a[axis])
            idx=ids[np.argmin(abs(m.centres[ids,axis]-station))]
            stations[name,fraction]=r['plf'][idx]
    purchase={};total=costbar.sum()+costdeck.sum();base_ratio=tie_ratio=0.
    for key,forces_p in panels.items():
        p=s['panels'][key];L=p['hi']-p['lo']
        shear=abs(forces_p).max()
        n=max(2,math.ceil(L/v['spacing']),math.ceil(shear/v['embed']))
        dead=L*p['top']*p['thick']/12*.15
        tie=max(0.,shear*s['h']/L-.6*dead*.5)
        base_ratio=max(base_ratio,shear/(v['base']*L));tie_ratio=max(tie_ratio,tie/v['uplift'])
        cost=n*v['cost_e']+(tie>0)*v['cost_t']
        purchase[key]=[n,int(tie>0),cost,shear,tie]
        total+=cost
    ratios=dict(deck=util.max(),bar=barutil.max(),drift=drift/(s['h']*12/400),delta=delta.max()/v['defl'],
        cost=total/v['limit'],types=len(set(did))/v['max_types'],ties=tie_ratio,base=base_ratio)
    summary=dict(step=m.h,cells=len(m.cells),nodes=len(m.nodes),area=float(area.sum()),reaction_W01=float(reactions['W'][0]),
        max_flow=float(plf.max()),relative_displacement=float(delta.max()),pier_drift=float(drift),total=float(total),
        max_residual=float(max(r['residual'])),ratios={k:float(u) for k,u in ratios.items()})
    return dict(summary=summary,util=util,barutil=barutil,area=area,costdeck=costdeck,flow=flow,G=G,costbar=costbar,lengths=lengths,forces=forces,
       delta=delta,panels=panels,stations=stations,purchase=purchase,reactions=reactions,raw=r,drift=drift)
if __name__=='__main__':
    a=collect();d=[0]*len(a['zones']);b=[0]*len(a['lines'])
    for step in [10,5,2.5]:
        result=analyze(a,build(a,step),d,b)
        print(result['summary'])
        if step==5:print(result['util'].round(2),result['barutil'].round(2))

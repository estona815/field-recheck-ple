"""Discrete concept search. Units are feet, kips and ksf except for member checks."""
import math, itertools, functools
from types import SimpleNamespace as NS
import numpy as np
from pad_input import read, path, fitz, re

@functools.lru_cache(None)
def terzaghi(angle):
    with fitz.open(path('3-220-20')) as manual:
        table=next(pg.get_text() for pg in manual if 'Bearing Capacity Factors,' in pg.get_text() and 'Terzaghi' in pg.get_text() and 'Table 5-2' in pg.get_text() and pg.get_text().count('Terzaghi')>=3)
    row=re.search(r'(?m)^'+str(int(angle))+r'\s+((?:\d+\.?\d*\s+){7})',table)[1]
    vals=list(map(float,row.split()))
    return vals[0],vals[2],vals[4]

def over(p,u,z):
    return (min(z,u.z1)*p.layers[0][0]+max(0,min(z,u.z2)-u.z1)*p.layers[1][0]+
            max(0,z-u.z2)*p.layers[2][0]-62.4*max(0,z-p.wt))*.001

def bearing(p,u,D,B,L):
    layer=(D>=u.z1)+(D>=u.z2)
    gamma,deg,c,_=p.layers[layer]
    phi=math.radians(deg)
    q=over(p,u,D)
    g=(gamma-62.4*min(1,max(0,(D+B-p.wt)/B)))*.001
    t=math.tan(phi)
    s=math.sin(phi)
    kp=(1+s)/(1-s)
    nq=kp*math.exp(math.pi*t)
    nc=(nq-1)/t
    r=B/L
    k=D/B if D<B else math.atan(D/B)
    a,b,e=terzaghi(deg)
    T=a*c*(1 if u.wall else 1.3)+b*q+e*.5*g*B*(1 if u.wall else .8)
    M=c*nc*(1+.2*r*kp)*(1+.2*k*math.sqrt(kp))+(q*nq+.5*g*B*(nq-1)*math.tan(1.4*phi))*(1+.1*r*kp)*(1+.1*k*math.sqrt(kp))
    H=c*nc*(1+r*nq/nc*math.cos(phi))*(1+k*(1-s)**2*nq/nc)+q*nq*(1+s*r)*(1+2*k*t*(1-s)**2)+.5*g*B*1.5*(nq-1)*t*(1-.4*r)
    # No enhancement for embedment or improved soil in the design envelope.
    lower=c*nc*(1+r*nq/nc*math.cos(phi))+q*nq*(1+s*r)+.5*g*B*1.5*(nq-1)*t*(1-.4*r)
    vals=tuple((v-q)/p.fs for v in (M,H,T,lower))
    return layer,phi,vals,min(vals)

def concrete(p,u,B,L):
    # inch-pound strength checks, per unit strip. Wall is continuous along L.
    a=12*B
    b=12*L
    qu=1000*u.strength/(a*b)
    arm=(a-u.c)/2
    root=math.sqrt(p.fc)
    for h in range(12,181,3):
        d=h-4
        v=qu*max(0,arm-d)/(.75*2*root*d)
        perimeter=4*(u.c+d)
        punching=0 if u.wall else qu*max(0,a*b-(u.c+d)**2)/(.75*min(4,2+40*d/perimeter)*root*perimeter*d)
        if max(v,punching)>1:continue
        moment=qu*arm*arm/2
        required=moment/(.90*60000*.88*d)
        split=2 if h>36 else 1
        options=[]
        for num,area in [(4,.20),(5,.31),(6,.44),(7,.60),(8,.79),(9,1.0),(10,1.27),(11,1.56)]:
            spacing=min(12,math.floor(area/max(required,.0018*h/split)))
            if spacing<4: continue
            steel=area/spacing
            if .9*steel*60000*(d-steel*60000/(1.7*p.fc))>=moment:
                options.append((split*steel/h,num,spacing))
        if options:
            rho,n,sp=min(options)
            return NS(h=h,rho=rho,n=n,sp=sp,v=v,punch=punching,split=split)
    raise ArithmeticError('infeasible section')

def pack(b,l):
    def stagger(a,c):
        n=math.floor((a-2.5)/(3.5*math.sqrt(.75)))+1
        return ((n+1)//2)*(1+math.floor((c-2.5)/3.5))+(n//2)*(1+math.floor((c-4.25)/3.5))
    return max(stagger(b,l),stagger(l,b),(1+int((b-2.5)/3.5))*(1+int((l-2.5)/3.5)))

def grids(p,u):
    for i in range(max(16,math.ceil((u.c+8)/3)),int(u.L*4 if u.wall else 108)+1):
        B=i*.25
        L=u.L or B
        A=B*L
        if u.service/A>30:continue
        rc=concrete(p,u,B,L)
        V=rc.h/12*A
        q=u.service/A
        net=q+(.150-p.layers[0][0]/1000)*rc.h/12
        cost=V*((p.prices['03-30-'+str(p.fc)]-p.prices['31-23-23'])/27+980*rc.rho*p.prices['03-20-01'])
        dz=p.policy.pitch
        z=np.arange(.5*dz,p.policy.depth(B),dz)
        factors=np.cumsum(12*dz*A/((B+z)*(L+z)))
        yield NS(B=B,L=L,A=A,V=V,rc=rc,q=q,net=net,cost=cost,z=z,f=factors,maxn=pack(B,L))

def wall_checks(p,u,D,g,phi):
    P,H,M=u.load['0.6D_PLUS_W']
    V,_,Mw=u.load['SERVICE_D_PLUS_L_PLUS_W']
    slide=P*math.tan(2*phi/3)/abs(H)
    ecc=abs(Mw/V)*12
    cover=D-g.rc.h/12
    up=.6*(u.load['DEAD_ONLY'][0]+.15*g.V+over(p,u,cover)*(g.A-u.c/12*g.L)-.0624*g.A*max(0,D-max(p.wt,cover)))/abs(u.load['UPLIFT_W'][0])
    if slide<2 or ecc>g.B*2 or up<1: return None
    return dict(sliding_fs=slide,eccentricity_in=ecc,uplift_fs=up)

def candidates(p,u,D,improved,budget):
    out={}
    ns=p.policy.ns
    for g in u.options:
        if g.rc.h>D*12: continue
        B,L,A=g.B,g.L,g.A
        layer,phi,values,qa=bearing(p,u,D,B,L)
        if g.net>qa: continue
        wall=wall_checks(p,u,D,g,phi) if u.wall else {}
        if wall is None: continue
        r=max(0,D-4)
        exc=(B+2)*(L+2)*D+1.5*(B+L+4)*r*r+3*r**3
        cost=g.cost+exc/27*(p.prices['31-23-16']+p.prices['31-23-23'])
        if cost>=budget:continue
        def integral(z):
            k=min(len(g.z),max(0,math.ceil(z/p.policy.pitch-.5)))
            return float(g.f[k-1]) if k else 0.
        lo,hi=integral(u.z1-D),integral(u.z2-D)
        def below(z):
            stop=integral(z)
            return (max(lo-stop,0)/p.layers[0][3]+max(hi-max(lo,stop),0)/p.layers[1][3]+
                    (float(g.f[-1])-max(hi,stop))/p.layers[2][3])
        def keep(s,bid,n=0,h=0,ra=0,stress=0):
            if s>.997:return
            key=(round(500*s),round(200*s*g.q/g.net))
            if key in out and out[key].cost<=bid: return
            out[key]=NS(unit=u,g=g,s=s,s0=s*g.q/g.net,cost=bid,pier=n,h=h,ra=ra,stress=stress,
                        vals=values,qa=qa,layer=layer,wall=wall,D=D)
        if not improved:
            keep(g.net*below(0),cost)
            continue
        area=math.pi*1.25**2
        minimum=math.ceil(max(.33,(g.net*ns/18-1)/(ns-1))*A/area)
        if minimum>g.maxn or cost+minimum*224>budget:continue
        for h in range(max(8,math.ceil(u.z1-D+1)),26):
            if cost+minimum*28*h>=budget:break
            sl=g.net*below(h)
            if sl>=.997:continue
            needed=math.ceil((1000*ns*g.net/(p.kg*144*(.997-sl))-1)*A/((ns-1)*area))
            for n in range(max(minimum,needed),g.maxn+1):
                ra=area*n/A
                if ra>math.pi*1.25**2/(.5*math.sqrt(3)*3.5**2):break
                stress=1000*ns*g.net/(1+(ns-1)*ra)
                keep(sl+stress/(144*p.kg),cost+28*n*h+2.4*A/9,n,h,ra,stress)
    return sorted(out.values(),key=lambda t:t.cost)

def select(p,D,improved,bound):
    days=math.ceil(3*max(0,D-p.wt))
    fixed=days*p.prices['31-23-19']+9500*improved
    if fixed>=bound:return
    choices=[]
    minimum=fixed
    for u in p.units:
        cs=candidates(p,u,D,improved,bound-minimum)
        if not cs:return
        choices.append(cs)
        minimum+=cs[0].cost
        if minimum>=bound:return
    # DP over adjacent service movements. Keep the cheapest prefix for each endpoint.
    frontier=[(c.cost,[c]) for c in choices[0]]
    for cs in choices[1:]:
        limit=(cs[0].unit.x-frontier[0][1][-1].unit.x)*12/500*.97
        nxt=[]
        for c in cs:
            for price,line in frontier:
                if price+c.cost+fixed>=bound:break
                if abs(line[-1].s-c.s)<=limit and abs(line[-1].s0-c.s0)<=limit:
                    nxt.append((price+c.cost,line+[c]))
                    break
        if not nxt:return
        frontier=sorted(nxt,key=lambda x:x[0])
    price,line=frontier[0]
    for i,c in enumerate(line):
        c.beta=max((abs(other.s-c.s)*500/(12*abs(other.unit.x-c.unit.x)) for other in line[max(0,i-1):i+2] if other is not c),default=0.)
        c.control=max([(c.beta,'ANGULAR_DISTORTION'),(c.g.net/c.qa,'BEARING'),(c.s,'SETTLEMENT')])
    return NS(cost=price+fixed,line=line,days=days,D=D,improved=improved,control=max(c.control for c in line)[1])

def solve(p):
    for u in p.units:u.options=list(grids(p,u))
    for improved in (False,True):
        best=None
        depths=list(range(p.frost,181,3))
        # Skip no elevations, seed the bound at first full contact with stiff soil.
        if not improved:depths.sort(key=lambda h:abs(h/12-max(u.z1 for u in p.units)))
        for h in depths:
            cur=select(p,h/12,improved,best.cost if best else float('inf'))
            if cur and (not best or cur.cost<best.cost):best=cur
        assert best is not None,(p.id,improved)
        yield best

def programs(alts):
    rows=[]
    for bits in itertools.product((0,1),repeat=len(alts)):
        rigs=(sum(bits)+1)//2
        price=sum(alts[k][i].cost for k,i in zip(alts,bits))+40000*rigs
        rows.append((price,bits,rigs))
    return sorted(rows)

if __name__=='__main__':
    f,pads=read()
    alts={}
    for k,p in pads.items():
        alts[k]=list(solve(p))
        for a in alts[k]:
            print(k,a.improved,a.D,int(a.cost),a.control,[(c.g.B,c.g.rc.h,round(c.s,3)) for c in a.line],flush=True)
    print(programs(alts)[:2])

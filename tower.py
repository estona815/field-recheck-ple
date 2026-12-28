"""Coupled chiller dispatch, condenser, pump, air and water calculations, in bin batches."""
from conditions import *

def coefficients(wet,delta,b,coef):
    t=np.clip(deg(wet),b[0],b[1]);r=delta/1.8
    return tuple(1.8*(a[0,0]+t*(a[0,1]+t*a[0,2])+r*(a[1,0]+t*(a[1,1]+t*a[1,2])+r*(a[2,0]+t*(a[2,1]+t*a[2,2])))) for a in coef)

def simulate(p,c,b,coef,w,k,q,floor,offset,sizing=False,failed=False,peak=False):
    # q per running machine, k installed cells. Axis 0 is the candidate.
    q,floor,offset=[np.atleast_1d(v).reshape(-1,1) for v in np.broadcast_arrays(q,floor,offset)]
    wet,dry=(np.array([w.fail if failed else w.wet]),np.array([max(p.loads[0])])) if sizing or peak else (w.w,w.d)
    tons=np.full_like(wet,p.design) if sizing or peak else np.interp(dry,*p.loads)
    target=wet+0 if sizing else np.maximum(np.maximum(floor,p.tmin),wet+offset)
    t=wet+8+q*0 if sizing else target
    running=np.ones_like(t)
    def calc(t):
        cap=p.ref*p.cap(p.chilled,deg(t))
        n=np.full_like(t,p.n) if sizing else np.maximum(running,np.minimum(np.ceil(tons*3.51685/cap),p.n))
        flow=q*n
        on=np.maximum(1,np.minimum(k-int(failed),np.floor(1e-9+flow/max(c.lo,b[6]*c.nom))))
        ratio=flow/on/c.nom
        plr=tons*3.51685/(n*cap)
        cycle=np.minimum(1,plr/p.minplr)
        part=np.maximum(p.unload,plr)
        kw=n*cap/p.cop*p.eir(p.chilled,deg(t))*p.part(part)*cycle
        heat=tons*12000+3412.142*(kw+np.maximum(0,n*cap*(part*cycle-plr)))
        delta=heat/(500*flow)
        a,d,e=coefficients(wet,delta,b,coef)
        full=wet+a+ratio*(d+ratio*e)
        return n,flow,on,ratio,kw,heat,delta,a,d,e,full,cap
    for _ in range(12):
        # Start the fewest machines that can carry the load. An unsuccessful stage
        # at its own equilibrium cannot be reselected after the extra pump cuts lift.
        running,*_,full,cap=calc(t)
        new=np.maximum(target,full)
        if np.max(abs(new-t))<1e-5:break
        t=new
    n,flow,on,ratio,kw,heat,delta,a,d,e,full,cap=calc(t)
    residual=abs(t-np.maximum(target,full))
    # Solve the York correlation for air ratio at the target approach.
    rad=np.maximum(0,d*d+4*e*(t-wet-a))
    speed=np.clip(ratio*(d+np.sqrt(rad))/(2*np.maximum(1e-8,t-wet-a)),c.amin,1.)
    speed=np.where(full>=t-.0001,1.,speed)
    low=ratio/c.amin
    tmin=wet+a+low*(d+e*low)
    # At minimum speed or natural draft use the outlet-temperature balance at fixed inlet.
    def outlet(air):
        l=ratio/air
        lo=delta*0;hi=delta*0+1.8*b[3]
        for _ in range(16):
            r=.5*(lo+hi)
            aa,dd,ee=coefficients(wet,r,b,coef)
            need=r+wet+aa+l*(dd+l*ee)<t+delta
            lo=np.where(need,r,lo);hi=np.where(need,hi,r)
        return t+delta-.5*(lo+hi)
    if not sizing and (tmin<t).any():
        off=t+delta-c.free*(t+delta-outlet(1))
        cyc=np.clip((off-t)/np.maximum(.0001,off-outlet(c.amin)),0,1)
        duty=np.where(tmin<t,cyc,1.)
    else:duty=np.ones_like(t)
    air=duty*speed+(1-duty)*c.free
    fan=on*c.kw*speed**3*duty
    qr,hs,hp,hc,ep,em=p.pump
    pumps=n*q*(hs+(hp+hc)*(q/qr)**2)*.7457/(3960*ep*em)
    total=kw+fan+pumps
    evap=evaporation(w.pressure,wet,dry,on*c.cfm*air,heat)
    good=(np.abs(residual)<.025)&(t>=p.tmin-1e-6)&(t<=p.tmax)&(n*cap>=tons*3.51685-.01)
    good&=(ratio>=b[6]-1e-7)&(ratio<=b[7]+1e-7)&(flow/on>=c.lo-.001)&(flow/on<=c.hi+.001)
    good&=(delta>=1.8*b[2])&(delta<=1.8*b[3])&(t-wet>=1.8*b[4])&(t-wet<=1.8*b[5])&(ratio/air<=b[8])
    return Row(t=t,full=full,ratio=ratio,n=n,on=on,flow=flow,tons=tons,wet=wet,dry=dry,kw=kw,heat=heat,delta=delta,
               fan=fan,pumps=pumps,total=total,evap=evap,air=air,speed=speed,duty=duty,cap=cap*n/3.51685,ok=good)

def water(s,coc,drift,per):
    dd=s.air*s.on*per*drift*.01
    bd=np.maximum(0,s.evap/(coc-1)-dd)
    return s.evap,dd,bd,bd+dd+s.evap

def basic(p,cells):
    rec=doc('EC-01')
    i=rec.index(p.name)
    return one(c for c in cells if c.name==rec[i+2]),int(rec[i+1]),float(rec[i+3].replace(',',''))/p.n,nums(rec[i+4])[0],0.,float(rec[i+5]),rec[i+6],rec[i+7]

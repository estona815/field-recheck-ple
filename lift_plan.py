"""Pure Python serial schedule generation with a daily, site-wide resource profile."""
from lift_data import Job
from random import Random
import math
resources=('crane_shift_hours','crew_cap','shoring_stock_sf','scaffold_stock_ft','laydown_capacity_units','egress_cores_shored_max')
def block(j,i):
    w=j.work[i];m=j.mixes[w['mix_id']];p=j.p
    periods={}
    def put(k,day):
        a=j.stages[i][k]
        periods[k]=(day,day+int(a['duration_days']))
        return periods[k][1]
    a=max(put('COL',0),put('SCAF',0))
    b=put('POUR',put('RBAR',put('SHOR',a)))
    c=b+int(m['strike_days'])
    d=put('STRK',c)
    e=put('SCST',d)
    f=b+int(m['full_strength_days'])
    assert e<=f
    # Reserve both systems during the exchange day. Occupancy intervals are half open.
    req=[[0.]*f for _ in resources]
    for k,(start,end) in periods.items():
        for day in range(start,end):
            req[0][day]+=j.stages[i][k]['crane_hours']/(end-start)
            req[1][day]+=1
    for day in range(a,d):
        req[2][day]+=w['area_sf']
        req[5][day]+=int(i in j.cores)
    for day in range(c,f):req[2][day]+=p['reshore_stock_fraction']*w['area_sf']
    for day in range(periods['SCAF'][0],e):req[3][day]+=j.runs[i][3]
    for day in range(a,b):req[4][day]+=w['laydown_units']
    # Each rectangle is a resource draw. A conflict excludes every later start
    # that still covers that day, so skip directly to the end of that interval.
    rect=[]
    for k in (2,0,5,3,1,4):
        h=0
        while h<f:
            l=h;v=req[k][h];h+=1
            while h<f and v==req[k][h]:h+=1
            if v:rect.append((k,l,h,v,p[resources[k]]-v+1e-7))
    for slot in j.exclusive[i]:
        rect.append((len(resources)+slot,periods['SCAF'][0],e,1,0))
    return periods,e,f,rect
def schedule(j,blocks,order):
    limit=int(j.p['programme_deadline_days'])
    calendar=[[0.]*limit for _ in range(len(resources)+j.pair_count)]
    plan={};ready={}
    for i in order:
        periods,end,full,rect=blocks[i]
        t=max([ready.get(j.earlier[i],0)]+[plan[v]+blocks[v][1] for v in j.pre[i]])
        while t+full<=limit:
            for k,lo,hi,draw,remaining in rect:
                row=calendar[k]
                # Search backward for the strongest exclusion.
                for day in range(t+hi-1,t+lo-1,-1):
                    if row[day]>remaining:
                        t=day-lo+1
                        break
                else:continue
                break
            else:break
        else:return
        plan[i]=t;ready[i]=t+full
        for k,lo,hi,draw,remaining in rect:
            for day in range(t+lo,t+hi):calendar[k][day]+=draw
    ends=[t+blocks[i][1] for i,t in plan.items()]
    metrics=dict(last_activity=max(ends),last_reshore=max(ready.values()),sum_finishes=sum(ends),
                 peak={k:round(max(c),4) for k,c in zip(resources,calendar)})
    return metrics,plan
def portfolio(j,tries=96):
    blocks={i:block(j,i) for i in j.work}
    rng=Random(2304)
    pool=[]
    for n in range(tries):
        keys=sorted(j.work)
        noise={i:rng.random() for i in keys}
        keys.sort(key=lambda i:(j.order.index(j.work[i]['level']),noise[i] if n else j.work[i]['area_sf']))
        result=schedule(j,blocks,keys)
        if result:pool.append(result)
    if not pool:raise ValueError('No compliant plan found')
    out=[]
    for key in ('sum_finishes','last_reshore','last_activity'):
        for metrics,plan in sorted(pool,key=lambda r:(r[0][key],r[0]['sum_finishes'],r[0]['last_reshore'])):
            if not any(x[1]==plan for x in out):
                out.append((metrics,plan));break
    return out
if __name__=='__main__':
    for stats,_ in portfolio(Job()):print(stats)

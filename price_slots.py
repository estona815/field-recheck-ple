"""Select whole discharge lots and compare alternative starts in the private PCW simulation."""
from water_slots import *
from decimal import Decimal
import bisect
def release(plan):
    # Split final turnover into windows when a common slot would exceed a three-week film period.
    work=plan['activities']
    final=[j for j in work if j['stage']=='FINAL_FILL']
    ends={j['circuit']:j['end'] for j in work if j['stage']=='HOLD'}
    pending=set(ends)
    windows=[]
    while pending:
        latest=min(ends[x] for x in pending)+7*24
        target=math.floor((latest-8)/12)*12
        members={n for n in pending if ends[n]<=target}
        if not members:raise ValueError('release')
        stamp=math.ceil(max(ends[n] for n in members)/12)*12
        for j in final:
            if j['circuit'] not in members:continue
            dur=j['end']-j['start']
            j['start']=stamp
            stamp=round(stamp+dur,5)
            if stamp>latest:raise ValueError('hold envelope')
            j['end']=stamp
        windows.append(sorted(members));pending-=members
    plan['windows']=windows
    plan['activities'].sort(key=lambda j:(j['start'],j['id']))
def lots(plan):
    volumes=defaultdict(float)
    for a in plan['activities']:
        if a['waste']>0:volumes[(a['circuit'],a['stage'])]+=a['waste']
    return volumes
def removal(volumes,cap=500000.,reserve=0.):
    # A deliverable row can name only one route. Multiple entries in the event log of one
    # stage must therefore travel together. Meet in the middle for a minimal hauled volume.
    need=max(0,sum(volumes.values())-cap+reserve)
    if need<=0:return []
    def sums(keys):
        options=[(0.,())]
        for key in keys:options+=[(v+volumes[key],w+(key,)) for v,w in options]
        return sorted(options)
    keys=sorted(volumes);mid=len(keys)//2
    left=sums(keys[:mid]);right=sums(keys[mid:])
    best=None
    for va,ka in left:
        i=bisect.bisect_left(right,(need-va,()))
        if i<len(right):
            vb,kb=right[i]
            trial=(va+vb,len(ka+kb),ka+kb)
            if best is None or trial<best:best=trial
    return list(best[2])
def routes(data,volumes,reserve):
    forced=[]
    for k,r in data.items():
        # Quote note 3 and the incorporated Rev B instantaneous limits.
        copper=(1.6 if r['sensitive'] else 3.4) if r['cu_pipe'] else 0
        zinc=(5.5 if r['sensitive'] else 9) if r['zinc'] else 0
        if max(copper,zinc)>1:forced.extend([(k,'CHEM_CLEAN'),(k,'DRAIN_RINSE')])
    return forced+removal({k:v for k,v in volumes.items() if k not in forced},reserve=reserve)
def evaluate(data,fleet,order,mode,start,cascade=True,reserve=0,prior=None):
    plan=make(data,fleet,order,start,mode,cascade)
    batches(plan,data)
    c=check(plan,data,fleet)
    if c['excess_gal']:return None
    volumes=lots(plan)
    haul=prior if prior is not None else routes(data,volumes,reserve)
    amount=sum(volumes[t] for t in haul)
    sewer=c['effluent_gal']-amount
    if sewer>500000-reserve+.001:raise ValueError('permit volume')
    c['haul_events']=[list(t) for t in haul]
    c['haul_gal']=amount;c['sewer_gal']=sewer
    c['effluent_usd']=(sewer*9.4+amount*168)/1000
    c['ex_chemicals_usd']=c['effluent_usd']+c['partial_usd']
    return c,plan
def compare(root):
    data,fleet=determine(root)
    order=sorted(data,key=lambda k:-data[k]['vf'])
    ref,p=evaluate(data,fleet,order,'reserve',7,False,500)
    samples={};all_costs=[]
    for reserve in (500.,3500.):
        haul=routes(data,lots(make(data,fleet,order,7,'reserve')),reserve=reserve)
        for mode in ['reserve','large','economy']:
            options=[]
            for h in range(7*24,10*24):
                try:result=evaluate(data,fleet,order,mode,h/24,True,reserve,haul)
                except ValueError as e:
                    if str(e).startswith('milestone'):continue
                    raise
                if not result:continue
                c,p=result
                options.append((c,p));all_costs.append([h,mode,reserve,c['ex_chemicals_usd'],c['truck_gal']])
            if options:
                best=min(options,key=lambda x:(x[0]['ex_chemicals_usd'],x[0]['truck_gal'],x[0]['end_h']))
                samples[f'{mode}-{int(reserve)}']=dict(check=best[0],plan=best[1])
    return dict(baseline=ref,shortlist=samples,costs=all_costs,selected=min(samples,key=lambda k:samples[k]['check']['ex_chemicals_usd']),
        price_basis='simulation, excludes chemicals',scored=False,submitted=False)

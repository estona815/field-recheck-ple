"""Evaluate resource schedules for the document-based cooling-water benchmark. No field use.
The site limits below were transcribed from SW-02 and SW-03 Rev B, checked visually.
Only the aggregate volume rule changes between the two discharge authorizations.
"""
import csv,sys,json,math,re,collections,itertools
from pathlib import Path
from circuit_index import circuits,rows
from hydraulic_screen import source,assess
from reinstatement import reinstall,batches
from collections import defaultdict
STAGES='HYDRO INITIAL_FLUSH CHEM_CLEAN DRAIN_RINSE PASSIVATE HOLD FINAL_FILL'.split()
def slot_range(t,u,width):
    for day in range(math.floor(t/width),math.ceil(u/width)):
        a=min(u,(day+1)*width)-max(t,day*width)
        if a>1e-8:yield day,a
def determine(root):
    s=source(root)
    def sheet(pat):
        file,=root.glob(pat)
        return list(rows(file))[1:]
    valves=sheet('schedules/M-603*RevC.xlsx')
    power={u['A']:float(u['F']) for u in sheet('site/SW-04*RevB.xlsx')}
    wet=circuits(root)['circuits']
    complete=set()
    record,=root.glob('commissioning/CX-02*.csv')
    for test in csv.DictReader(record.read_text().splitlines()):
        if test['result']!='PASS' or not list(root.glob('commissioning/'+test['chart_record']+'_*.pdf')):continue
        if not 127.5<=float(test['test_pressure_psig'])<=150 or float(test['hold_minutes'])<120:continue
        names=sorted(x.strip() for x in test['circuit_tie_in'].split('/'))
        tag,=[k for k in wet if sorted(wet[k]['ties'])==names]
        complete.add(tag)
    result={}
    for k,r in wet.items():
        calc=assess(r,k,s)
        loc,={u['F'] for u in valves if u['D']==k}
        source_tags=[s['plant'][q['tag']] for q in r['plant']]
        alloy=' '.join(q['E'].lower().split('fin (dry)')[0] if 'fin (dry)' not in q['E'].lower() else q['E'].lower().split(',')[0] for q in source_tags)
        sensitive='galvanized' in alloy or 'aluminium' in alloy
        copper='copper' in alloy or any(l['material']=='CU' for l in r['legs'])
        eta=.45 if any(re.search('coil bank|cold-plate manifold',u['B'],re.I) for u in source_tags) else .62
        spent=2150 if sensitive else 2600
        rinse=math.ceil(math.log((spent-615)/61.5)/eta)
        end=615+(spent-615)*math.exp(-eta*rinse)
        vf=r['pipe_gal']+sum(z['gal'] for z in r['plant'] if z['tag'] in calc['retained'])
        choices=[]
        for subset in calc['pass_duty']:
            if subset['kw']>power[loc]:continue
            if len(subset['units'])>1 and any(abs(t['share_gpm']-subset['units'][0]['share_gpm'])>.01 for t in subset['units']):continue
            if min(t['reserve_ft'] for t in subset['units'])<1.:continue
            ids=[t['name'] for t in subset['units']]
            choices.append(dict(cost=sum(s['fleet'][n]['rate'] for n in ids),kw=subset['kw'],units=ids,
                first=subset['available_h'],need=max(u['need_ft'] for u in subset['units']),avail=min(u['available_ft'] for u in subset['units'])))
        if not choices:raise ValueError('no feasible duty '+k)
        result[k]=dict(duty=calc,choices=choices,vf=vf,vs=r['system_gal'],cycles=rinse,eta=eta,
                       conductivity=end,makeup=615,sensitive=sensitive,copper=copper,
                       cu_pipe=any(t['material']=='CU' for t in r['legs']),
                       zinc=any(t['material']=='GALV' for t in r['legs']) or 'galvanized' in alloy,
                       needs_hydro=k not in complete,location=loc,capacity_kw=power[loc])
    reinstall(root,result,s["fleet"])
    return result,s['fleet']
def meter(day):
    return 0 if day==6 else 31000 if day in (2,3) else 62000
def choose_station(row,mode):
    one=min(row['choices'],key=lambda z:(z['cost'],len(z['units']),z['units']))
    if mode=='reserve' and one['avail']-one['need']<10:
        return min((z for z in row['choices'] if z['avail']-z['need']>=10),key=lambda z:z['cost'])
    if mode=='large':
        return min(row['choices'],key=lambda z:(len(z['units']),-z['kw']))
    return one
def make(data,fleet,order,start,mode,donate=True,slack=.04):
    order=list(order)
    choices={k:choose_station(data[k],mode) for k in order}
    gives={};gets={}
    if donate:
        for u,v in zip(order,order[1:]):
            if data[u]['vf']>=data[v]['vf']:gives[u]=v;gets[v]=u
    work=[];prev={};time=0
    def add(k,stage,h,waste,draw,passes=0,hold=False):
        nonlocal time
        ref=k+'-'+str(1+sum(1 for a in work if a['circuit']==k))
        active=stage not in ('HOLD','HYDRO')
        end=round(time+math.ceil(h*1e5)/1e5,5)
        work.append(dict(id=ref,circuit=k,stage=stage,predecessor=prev.get(k,''),start=time,end=end,
            crew='' if hold else 'A',pumps=choices[k]['units'] if active else [],power=choices[k]['kw'] if active else 0,
            waste=waste,draw=draw,passes=passes,donor=gets.get(k) if stage=='DRAIN_RINSE' else None))
        prev[k]=ref
        if not hold:time=end
    for k,r in data.items():
        if r['needs_hydro']:add(k,'HYDRO',2,r['vf'],r['vf'])
    time=max(start*24,time)
    finish={}
    for k in order:
        r=data[k];c=choices[k];vf=r['vf']
        shift=vf/r['duty']['flow_gpm']/60
        time=max(time,c['first'])
        if vf>31000 and time//24 in (2,3,6):time=24*4 if time<96 else 24*7
        add(k,'INITIAL_FLUSH',shift+slack,vf,vf,1)
        add(k,'CHEM_CLEAN',max(24.,shift),vf,vf)
        count=r['cycles'];max_displacements=math.floor(88000/vf)
        # Reserve discrete daily blocks for large displacements. Never split the
        # volume of a displacement across an idle period.
        m=count;first=True
        while m:
            n=min(m,max_displacements)
            if not first:time=math.ceil(time/24)*24
            day=int(time//24)
            if n*vf>meter(day)+30000:
                time=(day+1)*24
            use=(n-int(k in gets and first))*vf
            waste=(n-int(n==m))*vf-(data[gives[k]]['vf'] if n==m and k in gives else 0)
            if waste<-.01:raise ValueError('invalid cascade')
            add(k,'DRAIN_RINSE',n*shift+slack+.5,waste,use,n)
            m-=n;first=False
        add(k,'PASSIVATE',shift+.5+slack,0,0)
        add(k,'HOLD',14*24,0,0,hold=True);finish[k]=time+14*24
    time=math.ceil(max(finish.values())/12)*12
    for k in sorted(order,key=lambda u:tuple(choices[u]['units'])):
        r=data[k];fill=r['vs']-r['vf']
        add(k,'FINAL_FILL',max(0,fill)/(r['duty']['flow_gpm']*60)+.5+slack,0,fill)
    return dict(order=order,start_day=start,mode=mode,transfer=gives,assignments=choices,activities=work)
def check(plan,data,fleet):
    jobs=plan['activities'];crew=set();hire=set()
    water=defaultdict(float);stage=defaultdict(list)
    for j in jobs:
        k=j['circuit'];a=j['start'];b=j['end']
        if a>=b or j['waste']<-.001 or j['draw']<-.001:raise ValueError('duration or volume')
        stage[k,j['stage']].append(j)
        for d,h in slot_range(a,b,24):
            water[d]+=j['draw']*h/(b-a)
            for unit in j['pumps']:
                if fleet[unit]['available']>a:raise ValueError('delivery')
                hire.add((unit,d))
        for s,h in slot_range(a,b,12):
            if j['crew']:crew.add((j['crew'],s))
    cut=sorted({m[d] for m in jobs for d in ('start','end')})
    for a,b in zip(cut,cut[1:]):
        running=[j for j in jobs if j['start']<b and j['end']>a]
        used=[u for j in running for u in j['pumps']];people=[j['crew'] for j in running if j['crew']]
        if len(set(used))!=len(used) or len(set(people))!=len(people) or len(people)>2:raise ValueError('resource conflict')
        for j in running:
            here=data[j['circuit']]
            kw=sum(t['power'] for t in running if data[t['circuit']]['location']==here['location'])
            if kw>here['capacity_kw']:raise ValueError('power')
    for k,r in data.items():
        previous=0
        for name in STAGES:
            if name=='HYDRO' and not r['needs_hydro']:
                if stage[k,name]:raise ValueError('duplicate test')
                continue
            active=stage[k,name]
            if not active or active[0]['start']<previous-1e-6:raise ValueError('precedence')
            previous=active[-1]['end']
            limit=dict(HYDRO=6,CHEM_CLEAN=22,HOLD=44,FINAL_FILL=47).get(name,47)
            if previous>limit*24:raise ValueError('milestone '+name)
        if sum(j['passes'] for j in stage[k,'DRAIN_RINSE'])<r['cycles']:raise ValueError('rinse')
        if k in plan['transfer']:
            rec=plan['transfer'][k]
            if stage[rec,'DRAIN_RINSE'][0]['start']<stage[k,'DRAIN_RINSE'][-1]['end'] or r['vf']<data[rec]['vf']:raise ValueError('timing')
    over={d:round(w-meter(d)-30000,2) for d,w in water.items() if w>meter(d)+30000+.001}
    waste=sum(j['waste'] for j in jobs)
    if abs(sum(water.values())-waste-sum(z['vs'] for z in data.values()))>.01:raise ValueError('water balance')
    truck=sum(max(0,w-meter(d)) for d,w in water.items())
    water_cost=((sum(water.values())-truck)*6.2+truck*19.8)/1000
    cost=dict(water=water_cost,crew=820*len(crew),fleet=sum(fleet[n]['rate'] for n,d in hire))
    return dict(excess_gal=over,draw_gal=sum(water.values()),truck_gal=truck,effluent_gal=waste,minimum_haul_gal=max(0,waste-500000),
        daily_gal=dict(water),crew_shifts=len(crew),unit_days=len(hire),partial_cost=cost,partial_usd=sum(cost.values()),
        end_h=max(cut),events=len(jobs))


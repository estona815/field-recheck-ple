"""Derive the seven-file handoff for the closed-loop simulation. Never certify site readings."""
from makeup import *
from circuit_index import labels
import io,hashlib,zipfile
UFC='UFC 3-230-13'
S='23 25 16'
PERMIT='SW-03 Rev B'
TREAT='6-2.2.5'
def products(root):
    q=next(root.glob('vendor_data/VD-06*RevB.xlsx'))
    catalog={r['A']:r for r in list(rows(q))[1:]}
    with zipfile.ZipFile(q) as z:
        import xml.etree.ElementTree as ET
        note=' '.join(ET.fromstring(z.read('xl/worksheets/sheet2.xml')).itertext())
    for term in ('2,600','2,150','8.4','8.1','5.5 mg/L','3.4 mg/L','1.6 mg/L'):
        if term not in note:raise ValueError('recheck spent liquids')
    return catalog
def doses(k,r,catalog):
    answer=[];vs=r['vs']
    def put(st,pid,doc,clause,residual='',delta=None,band=('',''),days=''):
        row=catalog[pid]
        if residual=='':
            quantity=vs*float(row['M'].split()[0])/1000
        else:
            added=delta if delta is not None else residual
            quantity=added*vs*8.34e-6/(float(row['E'])/100)/float(row['F'])
        if row['I']!='gal':raise ValueError('volumetric product expected')
        answer.append(dict(circuit_id=k,stage=st,program='POLYSILICATE-AZOLE' if st!='CHEM_CLEAN' else '',
          product_id=pid,active_species=row['D'],target_ppm=residual,basis_volume_gal=vs,product_quantity=quantity,
          product_unit=row['I'],packages=math.ceil(quantity/float(row['H'])),ph_target_lo=band[0],ph_target_hi=band[1],
          hold_days=days,source_doc=doc,source_clause=clause))
    put('CHEM_CLEAN','CL-210' if r['sensitive'] else 'CL-100','VD-06','Note 4a')
    put('CHEM_CLEAN','PD-45',UFC,'5-3.7',4.5)
    put('PASSIVATE','PS-330',UFC,'Table 5-15',42,band=(7.5,7.9),days=14)
    if r['copper']:put('PASSIVATE','TA-90',UFC,'Table 5-14',10,band=(7.5,7.9),days=14)
    put('FINAL_FILL','PS-330',UFC,TREAT,85,43,(7.5,7.9))
    if r['copper']:put('FINAL_FILL','TA-90',UFC,TREAT,11,1,(7.5,7.9))
    return answer
def matrix(k,r,tie):
    m=[]
    def add(g,param,method,op,x,units,ref,doc=UFC,pt=tie):
        m.append(dict(circuit_id=k,gate=g,parameter=param,method=method,sample_point_tag=pt,threshold_op=op,
                      threshold_value=x,units=units,basis_doc=doc,basis_clause=ref))
    for param,method,op,val,unit in [('conductivity','calibrated meter','<=',676.5,'uS/cm'),
            ('pH','electrode','>=',7.3,'pH'),('pH','electrode','<=',7.9,'pH'),
            ('clarity','match makeup by nephelometry','<=',.3,'NTU'),('suspended solids','gravimetric, require below detection','<=',1,'mg/L')]:
        add('RINSE',param,method,op,val,unit,'5-7.3.2.2')
    for st,low,high,ref in [('PASSIVATION',40,50,'Table 5-15'),('TURNOVER',80,100,TREAT)]:
        for sign,x in [('>=',low),('<=',high)]:
            add(st,'polysilicate inhibitor residual as SiO2','silicate assay with background blank',sign,x,'ppm',ref)
        if r['copper']:add(st,'TTA residual','azole assay','>=',10,'ppm','Table 5-14' if st=='PASSIVATION' else TREAT)
    add('TURNOVER','total aerobic bacteria count','plate count, reject equality','<=',1000,'CFU/mL','Table 6-3')
    for param,meth,op,x,u in [('pH','electrode','>=',6,'pH'),('pH','electrode','<=',9,'pH'),
            ('temperature','thermometer','<=',104,'degF'),('molybdenum','total metals','<=',.5,'mg/L'),
            ('zinc','total metals','<=',1,'mg/L'),('copper','total metals','<=',1,'mg/L'),
            ('total suspended solids','gravimetric','<=',300,'mg/L')]:
        add('DISCHARGE',param,meth,op,x,u,'3 Local Limits',PERMIT,'MH-14')
    return m
def compose(root,data,fleet,opt):
    p=opt['plan'];c=opt['check'];book=opt['buffer'];aa=p['activities']
    idx=circuits(root)['circuits'];catalog=products(root);plants=source(root)['plant']
    panel={u['B']:float(u['F']) for u in list(rows(next(root.glob('site/SW-04*RevB*'))))[1:]}
    lines=' '.join(t for a,x,y,t in labels(next(root.glob('drawings/E-701*RevB*'))) if a=='G-NOTE')
    for t,w in panel.items():
        if not re.search(re.escape(t)+r'\s+480V 3PH\s+'+str(int(w))+r' kW',lines):raise ValueError('panel disagreement')
    sheets=defaultdict(list)
    for a in aa:sheets[a['circuit'],a['stage']].append(a)
    crew=defaultdict(lambda:defaultdict(float));rent=defaultdict(lambda:defaultdict(float))
    allocation={k:dict(water=0.,effluent=0.,fleet=0.,crew=0.,chemicals=0.) for k in data}
    flush=[];chem=[];log=[];sched=[];risks={};orders={};power=[];waste=[]
    def row(k,st):return sheets[k,st]
    for k,r in data.items():
        station=p['assignments'][k];d=r['duty'];tag=d['limiting_line']
        power.append(dict(circuit_id=k,location=r['location'],connected_kw=station['kw'],limit_kw=r['capacity_kw']))
        loc=next(t for t in idx[k]['ties'] if t.endswith('-02'))
        pipe,=[x for x in idx[k]['legs'] if x['line']==tag]
        screen='40 mesh (380 micron) at each skid. Clean at drains. Remove TM-4.'
        protect='Bypass '+', '.join(d['bypass_assumption'])+'. ' if d['bypass_assumption'] else ''
        for name in d['retained']:
            item=plants[name]
            if float(item['I'])<68 or float(item['J'])<380:raise ValueError('envelope')
        log.extend(matrix(k,r,loc))
        for dose in doses(k,r,catalog):
            chem.append(dose)
            pid=dose['product_id'];lead=int(catalog[pid]['K']);pk=dose['packages']
            first=int(min(a['start'] for a in row(k,dose['stage']))//24)
            u=orders.setdefault(pid,dict(product_id=pid,packages=0,lead_days=lead,order_by_day=first-lead-1))
            u['packages']+=pk;u['order_by_day']=min(u['order_by_day'],first-lead-1)
            allocation[k]['chemicals']+=float(catalog[pid]['J'])*pk
        days=set()
        for st in STAGES:
            jobs=row(k,st)
            if not jobs:continue
            active=st not in ('HYDRO','HOLD')
            draw=sum(j['draw'] for j in jobs);eff=sum(j['waste'] for j in jobs)
            route='NONE' if eff<=0 else 'HAUL' if [k,st] in c['haul_events'] else 'SEWER'
            ph=((8.1 if r['sensitive'] else 8.4) if st=='CHEM_CLEAN' else 7.6) if eff else ''
            hours=sum(j['end']-j['start'] for j in jobs)
            nr=sum(j['passes'] for j in jobs)
            service=station['service'] if st=='FINAL_FILL' else None
            q=service['flow'] if service else d['flow_gpm']
            vf=r['vf'];turn=vf/(60*q)
            point=service or station
            attend=dict(HYDRO=2,INITIAL_FLUSH=nr*turn,CHEM_CLEAN=max(24,turn),DRAIN_RINSE=nr*turn,
                        PASSIVATE=turn+.5,HOLD=0,FINAL_FILL=draw/(60*q)+.5)[st]
            if hours<attend-1e-6:raise ValueError('short activity')
            donor=jobs[0]['donor']
            allocation[k]['water']+=draw*c['partial_cost']['water']/c['draw_gal']
            allocation[k]['effluent']+=eff*(168 if route=='HAUL' else 9.4)/1000
            for j in jobs:
                dep=j['predecessor']
                if j==jobs[0] and donor:dep+=','+row(donor,'DRAIN_RINSE')[-1]['id']
                sched.append(dict(activity_id=j['id'],circuit_id=k,stage=st,predecessor_ids=dep,start_h=j['start'],finish_h=j['end'],
                                  skid_id='+'.join(j['pumps']),crew_id=j['crew'],water_draw_gal=j['draw']))
                for day,h in slot_range(j['start'],j['end'],24):
                    if j['draw']>0:days.add(day)
                    for n in j['pumps']:rent[n,day][k]+=h
                for shift,h in slot_range(j['start'],j['end'],12):
                    if attend:crew[j['crew'],shift][k]+=attend*h/hours
                if j['waste']:waste.append(dict(id=j['id'],route=route,gallons=j['waste'],design_ph=ph,design_temp_f=68))
            hardware=protect+screen if active else ''
            if st=='FINAL_FILL':hardware='Filtered reinstatement, 50 micron or finer at protected branches. '+screen
            flush.append(dict(circuit_id=k,stage=st,skid_id='+'.join(jobs[0]['pumps']),skids_parallel=len(station['units']) if active else '',
                flow_gpm=q if active else '',governing_segment=tag if active else '',governing_id_in=pipe['id_in'] if active else '',
                velocity_fps=service['velocity'] if service else d['all_lines'][tag]['fps'] if active else '',reynolds=service['reynolds'] if service else d['all_lines'][tag]['re'] if active else '',
                required_head_ft=point['need'] if active else '',skid_head_avail_ft=point['avail'] if active else '',
                duration_h=round(hours,6),circuit_volume_gal=vf,system_volume_gal=r['vs'],passes=nr or '',
                water_source=('CASCADE_FROM:'+donor if donor else 'MAKEUP') if draw else '',
                water_volume_gal=draw,discharge_route=route,discharge_volume_gal=eff,discharge_ph=ph,discharge_temp_f=68 if eff else '',
                test_pressure_psig=127.5 if st=='HYDRO' else '',protection=hardware,turnover_method='RETAIN_AND_TOP_UP',
                attended_h=attend))
        risks[k]=dict(head=min(1-v['need']/v['avail'] for v in [station,station['service']]),rinse=1-r['conductivity']/676.5,
                      discharge=1-c['sewer_gal']/500000,water=min(1-c['daily_gal'][j]/(meter(j)+30000) for j in days),
                      power=1-station['kw']/r['capacity_kw'])
    for table,name in [(rent,'fleet'),(crew,'crew')]:
        for (unit,period),usage in table.items():
            charge=820 if name=='crew' else fleet[unit]['rate']
            hours=sum(usage.values())
            if hours>(12 if name=='crew' else 24)+1e-6:raise ValueError('double booked')
            for k,h in usage.items():allocation[k][name]+=charge*h/hours
    cost={n+'_usd':sum(g[n] for g in allocation.values()) for n in allocation[next(iter(data))]}
    cost['total_usd']=sum(cost.values())
    if abs(cost['total_usd']-cost['chemicals_usd']-c['ex_chemicals_usd'])>.0001:raise ValueError('cost reconciliation')
    resources=dict(skid_assignment={k:s['units'] for k,s in p['assignments'].items()},water_profile=[
      dict(day=day,metered_gal=min(meter(day),gal),truck_gal=max(0,gal-meter(day)),total_gal=gal)
      for day,gal in sorted(c['daily_gal'].items())],discharge_profile=waste,power_check=power,chemical_orders=list(orders.values()),
      cost=cost,reinstatement={k:st['service'] for k,st in p['assignments'].items()},by_circuit_usd=allocation,soft_water_buffer=book,limits_fraction=risks)
    return dict(flush_plan=flush,chemistry_plan=chem,acceptance_matrix=log,schedule=sorted(sched,key=lambda x:x['start_h'])),resources


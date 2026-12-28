"""One-story LRFD option screen, preliminary member areas and wall widths disclosed in the basis."""
from seismic import *

def anchors(s):
    transfer=s['wall']*(s['top']**2-s['h']**2)/(2*s['h'])
    amp={d:min(2,1+length/100.) for d,length in zip('XY',[s['H'],s['W']])}
    forces={}
    for k in s['segments']:
        coeff=amp['X' if k in 'WE' else 'Y']*s['ie']*max(.2,.4*s['sds'])
        forces[k]=coeff*(s['wall']*s['h']/2+transfer)
    return transfer,amp,forces
def work(s,plan):
    result=demands(s,plan)
    rate=s['prices']
    schedule,_,capacities=catalogue()
    case=result['cases']
    flow=np.amax([q['unit'] for q in case.values()],axis=0)
    disp=max(q['disp'] for q in case.values())
    zone_ratio=flow/np.array([schedule[k][0] for k in plan['deck'].values()])
    count=len(s['tickets'])
    t,A,f=anchors(s)
    lengths={k:np.linalg.norm(np.subtract(*v)) for k,v in s['lines'].items()}
    joints=count-sum(len(x) for x in s['segments'].values())
    costs=dict(attachment=sum(a*rate[k] for a,k in zip(result['areas'],plan['deck'].values())),
        members=sum(lengths[k]*rate[code] for k,code in plan['members'].items()),
        detailing=count*rate['intermediate_precast'],base=count*rate['BA2'],
        wall=sum(math.ceil(span/6)*rate['WA1'] for span in [s['W'],s['W'],s['H'],s['H']]),
        joint=joints*rate['JC1'] if plan['joint'] else 0.)
    total=sum(costs.values())
    amplified={k:max(v['bars'][k] for v in case.values())*(2 if k.startswith('DR-') else 1.) for k in s['lines']}
    ratios=dict(zone=max(zone_ratio),disp=disp/4,cost=total/s['limit'],anchor=max(f.values())*6/1000/(9.4*.75),
        member=max(amplified[k]/capacities[t] for k,t in plan['members'].items()),base=result['base']/(88*.75),
        joint=result['joint']/(.75*24))
    return dict(values=result,ratios=ratios,costs=costs,total=total,member=amplified,unit=flow)
def choices(s):
    tested=[];cat,_,_=catalogue()
    for grade,member,joint in [('P5','C2',0),('P4','C2',0),('P5','C1',0),('P5','C2',210)]:
        plan=dict(deck={k:grade for k in s['zones']},members={k:member for k in s['lines']},joint=joint)
        for attempt in range(2):
            q=work(s,plan);stress=max(q['ratios'].values())
            choice=dict(plan=plan,total=float(q['total']),max_ratio=float(stress),penalty=float(max(0,stress-1)))
            if not any(v['plan']==plan for v in tested):tested.append(choice)
            if attempt:break
            best={k:next((d for d,(cap,_) in cat.items() if cap>=v*1.1),'P5') for k,v in zip(s['zones'],q['unit'])}
            plan=dict(plan,deck=best)
    return sorted(tested,key=lambda r:(r['penalty'],r['total']))
def record(s,plan,q):
    d=json.loads(Path('templates/design_record.json').read_text())
    a=q['values'];transfer,amp,f=anchors(s)
    d.update(sfrs='intermediate_precast',design_format='LRFD',diaphragm_method='ASCE 7-22 12.10.1 and 12.10.2',
        deck_zones=plan['deck'],collector_lines=plan['members'])
    d['seismic_basis'].update(sds=s['sds'],sd1=s['sd1'],site_class=s['site'],risk_category=s['risk'],sdc=s['sdc'],
        ie=s['ie'],R=4,cd=4,omega0_collector=2.,T_sec=a['T'],cs=a['cs'],W_kips=a['W'],V_kips=a['V'],
        wall_trib_height_ft=s['top']**2/(2*s['h']))
    for k,parts in s['segments'].items():
        d['as_built_piers'][k]=[{n:v for n,v in part.items() if n!='solid'} for part in parts]
        d['wall_lines'][k].update(joint_connector='JC1' if plan['joint'] else 'JC0',connectors_per_joint=int(bool(plan['joint'])),
            base_anchor='BA2',wall_anchor='WA1',wall_anchor_spacing_ft=6.,subdiaphragm_depth_ft=12.,subdiaphragm_span_ft=24.)
    d['erection_bracing'].update(brace_capacity_kip=12,brace_spacing_ft=20)
    facts={'risk_category':(s['risk'],'SDC-02 section 2 supersedes the architectural cover'),
           'site_class':(s['site'],'GEO-2026-071 is for this parcel, the earlier report is for Parcel 4B'),
           'ground_motion':([s['sds'],s['sd1']],'USGS ASCE 7-22 for the current risk category and measured site class'),
           'idealization':('envelope','PR-07 and DAP-2 require all three models'),
           'future_mass':(sum(v['w'] for v in s['units'] if int(v['phase'])==2),'M-601 phase 2 and OBD section 2.2')}
    for k in ['D-3','D-4','L-2','EY-1']:
        g=s['apertures'][k]
        facts[k]=([g['from'],g['width']],'As-erected start and width in feet from ERL-2026-08 with registered wall returns')
    d['conflicts_resolved']={k:dict(resolved_value=v,basis=doc) for k,(v,doc) in facts.items()}
    cases=a['cases']
    d['reported'].update(wpx_kips=dict(zip('XY',a['weights'])),fpx_kips={k:w*a['coefficient'] for k,w in zip('XY',a['weights'])},
        wpx_plf={k:w*1000*a['coefficient']/L for k,w,L in zip('XY',a['weights'],[s['H'],s['W']])},ka=amp,
        wall_force_kips={k:case['walls'] for k,case in cases.items()},
        diaphragm_unit_shear_plf={k:{'max':float(max(case['unit']))} for k,case in cases.items()},
        parapet_transfer_plf={k:transfer for k in s['segments']},wall_anchor_force_plf=f,
        ax={k:case['ax'] for k,case in cases.items()},governing_family={k:max(cases.values(),key=lambda b:b['walls'][k])['methods'][k] for k in s['segments']},
        installed_cost_usd=q['total'],idealization='envelope')
    return d
if __name__=='__main__':
    s=design();opt=choices(s)
    for r in opt:print(r['plan']['joint'],round(r['total']),round(r['max_ratio'],4))
    best=work(s,opt[0]['plan']);data=record(s,opt[0]['plan'],best)
    print(best['ratios']);print(len(json.dumps(data,allow_nan=False)))

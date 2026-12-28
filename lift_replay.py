"""Independent day-by-day replay from archive bytes. No use of the scheduling engine."""
import io,csv,json,zipfile,math,hashlib
from lift_data import Job,idx
from frame_geometry import independent
def replay(j,b):
    with zipfile.ZipFile(io.BytesIO(b)) as z:
        assert len(z.namelist())==6 and z.testzip() is None
        def rows(name):return list(csv.DictReader(io.StringIO(z.read(name+'.csv').decode())))
        acts=idx(rows('construction_sequence'),'activity_id')
        occ=idx(rows('occupancy_report'),'zone_lift')
        checks=idx(rows('stability_check'),'stage_id')
        notes=z.read('method_note.md').decode()
        works=json.loads(z.read('temporary_works.json'))
        req=rows('constraint_register')
    tw=works['zone_lifts'];p=j.p
    assert works['designer'] and works['drawing_reference'] and 'pending' in works['designer']
    assert set(checks)==set(j.work)==set(occ)==set(tw) and set(acts)==set(j.act)
    assert len(notes.split())>=200 and all(i in notes for i in j.work) and 'CC BY 4.0' in notes
    codes={r['requirement']:r for r in req}
    for k,rule in j.limit.items():
        if k.startswith('tie_interval_'):
            narrow=k=='tie_interval_narrow_ft'
            if not any((r['scaffold']['base_width_ft']<=3)==narrow and r['scaffold']['ties'] for r in tw.values()):continue
        assert float(codes[k]['value'])==p[k] and codes[k]['unit']==rule['unit'] and codes[k]['clause']==rule['clause']
    def close(x,y):assert abs(float(x)-float(y))<.00051
    deadline=int(p['programme_deadline_days'])
    events={i:{} for i in j.work}
    first={};last={};st=[];fin=[]
    for k,r in acts.items():
        a=j.act[k];i=a['zone_lift'];w=j.work[i]
        for fld in ('zone','level','activity_type','predecessors'):assert r[fld]==a[fld]
        assert r['crew']==a['crew_type']
        close(r['crane_hours'],a['crane_hours'])
        t,u=int(r['start_day']),int(r['finish_day'])
        assert 0<=t<u<=deadline and u-t==int(r['duration_days'])==a['duration_days']
        vol=w['area_sf']*w['clear_height_ft']
        if r['activity_type'] in ('SCAF','SCST'):vol=w['face_length_ft']*w['scaffold_height_ft']*tw[i]['scaffold']['base_width_ft']
        close(r['workspace_volume_cf'],vol)
        events[i][r['activity_type']]=range(t,u)
        first[k]=t;last[k]=u
    assert min(first.values())==0
    for earlier,later in j.links:assert last[earlier]<=first[later]
    for i,w in j.work.items():
        seq=events[i];o=occ[i];m=j.mixes[w['mix_id']]
        assert o['zone']==w['zone'] and o['level']==w['level']
        start=min(v.start for v in seq.values());end=max(v.stop for v in seq.values())
        st.append(start);fin.append(end)
        assert [int(o[k+'_day']) for k in ('occupied_from','occupied_to','shored_from','shored_to')]==[start,end,seq['SHOR'].start,seq['STRK'].stop]
        close(o['crane_hours_total'],sum(a['crane_hours'] for a in j.stages[i].values()))
        close(o['laydown_units'],w['laydown_units'])
        assert seq['STRK'].start-seq['POUR'].stop>=m['strike_days']
        rs=tw[i]['reshore']
        assert rs['install_day']==seq['STRK'].start and seq['POUR'].stop+m['full_strength_days']<=rs['remove_day']<=deadline
        assert rs['required']=='yes' and rs['post_type']=='RS-16'
        if j.earlier[i]:
            n=j.earlier[i];assert start>=tw[n]['reshore']['remove_day'] and start>=int(occ[n]['occupied_to_day'])
        shore=tw[i]['shoring'];v=j.shores[shore['post_type']]
        slab=j.slab[w['level'],w['zone']];bucket=slab['placement_method']=='crane_bucket'
        total=slab['self_weight_psf']+p['formwork_psf']+p['live_load_bucket_psf' if bucket else 'live_load_pump_psf']
        if i in j.occupied:total+=p['protective_deck_psf']
        close(shore['design_load_per_post_lb'],total*shore['spacing_ft']**2)
        assert shore['spacing_ft'] in j.space and shore['design_load_per_post_lb']<=v['rated_capacity_lb']
        assert w['clear_height_ft']<=v['max_extension_ft']+p['form_assembly_depth_ft']
        for grid in (shore,rs):assert grid['posts']*grid['spacing_ft']**2>=w['area_sf']
        s=checks[i];bc=tw[i]['bracing']
        assert s['zone']==w['zone'] and s['level']==w['level'] and s['verdict']=='pass'
        assert s['lateral_system']==bc['lateral_system']=='temporary_bracing'
        close(s['demand_lb'],max(total*w['area_sf']*p['notional_lateral_fraction'],w['wind_exposed_sf']*p['construction_wind_psf']))
        assert float(s['demand_lb'])<=float(s['capacity_lb'])==bc['capacity_lb']==bc['braced_bays']*j.comp['XB-1']['ultimate_capacity_lb']
        af=tw[i]['scaffold'];system=j.system[af['system']];pl=j.comp['PL-95']
        h=af['height_ft'];width=af['base_width_ft']
        assert h==w['scaffold_height_ft'] and width==system['base_width_ft']
        assert af['bays']*system['bay_length_ft']>=w['face_length_ft'] and af['frame_lifts']*system['frame_height_ft']>=h
        assert af['frames']==(af['bays']+1)*af['frame_lifts'] and af['planks']==af['platform_levels']*af['bays']*af['planks_per_bay']
        duty='heavy' if bucket else ('medium' if i in j.occupied else 'light')
        assert af['maximum_intended_load_lb']==j.duties[duty]['maximum_intended_load_lb_per_bay']
        n=af['planks_per_bay'];assert p['platform_min_width_in']<=af['platform_width_in']==n*pl['width_in']<=width*12
        residual=width*12-n*pl['width_in']
        assert residual>=0 and residual/(n+1)<=af['joint_limit_in']
        assert abs((n+1)*af['joint_in']-residual)<.00001
        assert float(codes['Maximum joint or edge space without exception']['value'])==af['joint_limit_in']
        assert n*pl['ultimate_capacity_lb']==af['platform_capacity_lb']>=n*pl['weight_lb']+p['scaffold_capacity_factor']*af['maximum_intended_load_lb']
        assert af['bearing_pressure_psf']<=.9*p['allowable_bearing_psf'] and af['design_reaction_lb']<=system['leg_ultimate_lb']
        close(af['bearing_pressure_psf'],af['design_reaction_lb']/af['sill_area_sf_per_leg'])
        assert af['guardrails']>=2*(af['bays']+1)*af['platform_levels'] and p['guardrail_min_height_in']<=af['guardrail_height_in']<=p['guardrail_max_height_in']
        assert af['platform_levels']*p['rest_platform_interval_ft']>=h
        close(af['height_to_base_ratio'],h/width)
        independent(j,i,af)
        c=tw[i]['crane'];pos=j.positions[c['position']];zone=j.z[w['zone']]
        rad=math.sqrt(sum(((zone[a+'0_ft']+zone[a+'1_ft'])/2-pos[a+'_ft'])**2 for a in ('x','y')))
        close(c['radius_ft'],rad)
        assert rad<=c['demarcated_radius_ft']<=min(pos['max_radius_ft'],pos['distance_to_power_line_ft']-j.clear)
        assert c['encroachment_option']=='option3' and c['min_approach_ft']==j.clear
        rating=j.chart[0][1]
        for (r0,v0),(r1,v1) in zip(j.chart,j.chart[1:]):
            if r0<=rad<=r1:rating=(v1*(rad-r0)+v0*(r1-rad))/(r1-r0)
        close(c['rated_capacity_lb'],rating)
        assert rating>=w['heaviest_pick_lb']
    keys=['crane_shift_hours','crew_cap','shoring_stock_sf','scaffold_stock_ft','laydown_capacity_units','egress_cores_shored_max']
    history=[]
    for day in range(deadline):
        crane=gang=sf=face=yard=cores=0
        zones=set();active=[]
        for i,w in j.work.items():
            seq=events[i];rs=tw[i]['reshore']
            if int(occ[i]['occupied_from_day'])<=day<int(occ[i]['occupied_to_day']):
                assert w['zone'] not in zones
                zones.add(w['zone'])
            if seq['SHOR'].start<=day<seq['STRK'].stop:sf+=w['area_sf'];cores+=i in j.cores
            if rs['install_day']<=day<rs['remove_day']:sf+=p['reshore_stock_fraction']*w['area_sf']
            if seq['SCAF'].start<=day<seq['SCST'].stop:
                a=tw[i]['scaffold']
                face+=a['bays']*j.system[a['system']]['bay_length_ft']+2*a['end_ft']
                x,y=a['run_start_x_ft'],a['run_end_x_ft']
                assert all(f!=a['face_axis'] or min(y,b)<=max(x,l)+1e-6 for f,l,b in active)
                active.append((a['face_axis'],x,y))
            if seq['SHOR'].start<=day<seq['POUR'].stop:yard+=w['laydown_units']
            for typ,span in seq.items():
                if day in span:
                    gang+=1;crane+=j.stages[i][typ]['crane_hours']/len(span)
        use=[crane,gang,sf,face,yard,cores]
        assert all(x<=p[k]+1e-7 for k,x in zip(keys,use))
        history.append(use)
    metrics=dict(last_activity=max(fin),last_reshore=max(x['reshore']['remove_day'] for x in tw.values()),sum_finishes=sum(fin),
                 peak={k:round(max(v),4) for k,v in zip(keys,zip(*history))})
    return dict(checked=metrics,sha256=hashlib.sha256(b).hexdigest(),days=len(history),activities=len(acts),links=len(j.links),zone_lifts=len(tw),requirements=len(req),
                highest_bearing=max(x['scaffold']['bearing_pressure_psf'] for x in tw.values()))
if __name__=='__main__':
    from lift_plan import portfolio
    from lift_report import report
    j=Job()
    for x in portfolio(j):
        res=replay(j,report(j,*x))
        assert res['checked']==x[0]
        print(res['sha256'][:12],res['checked']['last_activity'],res['highest_bearing'])

"""Idealised take-off for the brief. No site approval or certification."""
from math import hypot,ceil,floor
from lift_plan import block
from frame_geometry import nodes,drawing
from access_geometry import layout,standard,gap_limit,require
def grid(z,s):
    return (1+ceil((z['x1_ft']-z['x0_ft'])/s))*(1+ceil((z['y1_ft']-z['y0_ft'])/s))
def crane(j,z,pick):
    x,y=[(z[k+'0_ft']+z[k+'1_ft'])/2 for k in 'xy']
    choices=[]
    for key,v in j.positions.items():
        r=hypot(v['x_ft']-x,v['y_ft']-y)
        boundary=min(v['max_radius_ft'],v['distance_to_power_line_ft']-j.clear)
        if ceil(r)>boundary or r>j.chart[-1][0]:continue
        r0=max(j.chart[0][0],r)
        capacity=next(a+(b-a)*(r0-l)/(h-l) for (l,a),(h,b) in zip(j.chart,j.chart[1:]) if l<=r0<=h)
        if capacity>=pick:
            choices.append(dict(position=key,radius_ft=round(r,5),rated_capacity_lb=round(capacity,3),
               encroachment_option='option3',min_approach_ft=j.clear,demarcated_radius_ft=min(boundary,ceil(r)+5)))
    return max(choices,key=lambda item:item['rated_capacity_lb'])
def access(j,w,duty):
    return next(a for _,name,a in candidates(j,w,duty) if name==j.family)

def candidates(j,w,duty):
    from frame_geometry import fit_planks
    p=j.p;pl=j.comp['PL-95']
    intended=j.duties[duty]['maximum_intended_load_lb_per_bay']
    factored=intended*p['scaffold_capacity_factor']
    gap=gap_limit(standard('451')[1])
    available=pl['ultimate_capacity_lb']-pl['weight_lb']
    require(available>0,'no residual plank capacity')
    load_count=ceil(factored/available)
    height=w['scaffold_height_ft']
    choices=[]
    for name,frame in j.system.items():
        base=frame['base_width_ft'];bay=frame['bay_length_ft'];step=frame['frame_height_ft']
        deck=layout(12*base,pl['width_in'],p['platform_min_width_in'],load_count,gap)
        if deck is None:continue
        count,width,opening=deck
        bays=ceil(w['face_length_ft']/bay)
        detail=fit_planks(j,bays,bay)
        if detail is None:continue
        end,laps,dead=detail
        lifts=ceil(height/step)
        frames=(bays+1)*lifts
        platforms=ceil(height/p['rest_platform_interval_ft'])
        planks=bays*count*platforms
        rails=2*(bays+1)*platforms
        ties=[];cols=0
        ratio=height/base;threshold=base*p['height_to_base_ratio_limit']
        stack=lifts*step
        if stack>threshold:
            first=floor(threshold/step+.5)*step
            interval=floor(p['tie_interval_narrow_ft' if base<=3 else 'tie_interval_wide_ft']/step)*step
            assert 0<first<=stack and interval>0
            ties=[first]
            while ties[-1]+interval<=stack:ties.append(ties[-1]+interval)
            assert stack-ties[-1]<=threshold
            between=floor(p['tie_horizontal_interval_max_ft']/bay)
            if between<1:continue
        selected=nodes(bays,bay,p['tie_horizontal_interval_max_ft'],bool(ties))
        cols=len(selected)
        # Interior leg with one half-bay reaction from each of two adjoining bays.
        # Reserve an additional assembly allowance per leg for rails and connections.
        ballast=300+len(ties)*j.comp['TIE-1']['weight_lb']
        dead_leg=(lifts*frame['frame_weight_lb']+dead*count*platforms*pl['weight_lb'])/2+ballast
        design_leg=dead_leg+factored*platforms/2
        if design_leg>frame['leg_ultimate_lb']:continue
        area=ceil(design_leg/(.9*p['allowable_bearing_psf']))
        cost=frames*frame['frame_cost_units']+planks*pl['cost_units']+rails+len(ties)*cols*j.comp['TIE-1']['cost_units']
        design=dict(system=name,base_width_ft=base,bays=bays,frame_lifts=lifts,frames=frames,planks_per_bay=count,
            platform_width_in=width,joint_in=round(opening,8),joint_limit_in=gap,platform_capacity_lb=pl['ultimate_capacity_lb']*count,
            platform_levels=platforms,planks=planks,guardrail_height_in=round((p['guardrail_min_height_in']+p['guardrail_max_height_in'])/2),
            guardrails=rails,height_ft=height,height_to_base_ratio=round(ratio,6),tie_levels_ft=ties,tie_columns=cols,ties=cols*len(ties),
            tie_nodes=selected,stack_height_ft=stack,stack_ratio=round(stack/base,6),
            maximum_intended_load_lb=intended,front_edge_gap_in=6,front_edge_guardrail='yes',mudsill='yes',base_plate='yes',
            bearing_pressure_psf=round(design_leg/area,3),sill_area_sf_per_leg=area,design_reaction_lb=design_leg,
            access_means='stair_tower',fall_protection='both',duty_class=duty,end_ft=end,laps_ft=laps,plank_reaction_factor=dead,
            platform_end_restraint='secured laps above bearers and blocked end access' if end else 'hooks at each bearer')
        choices.append((cost,name,design))
    require(bool(choices),'no compatible full deck')
    return choices
def design(j,i,start):
    p=j.p;w=j.work[i];z=j.z[w['zone']]
    slab=j.slab[w['level'],w['zone']]
    bucket=slab['placement_method']=='crane_bucket'
    assert slab['placement_method']==j.mixes[w['mix_id']]['placement']
    duty='heavy' if bucket else ('medium' if i in j.occupied else 'light')
    psf=slab['self_weight_psf']+p['formwork_psf']+p['live_load_bucket_psf' if bucket else 'live_load_pump_psf']+p['protective_deck_psf']*(i in j.occupied)
    extension=w['clear_height_ft']-p['form_assembly_depth_ft']
    candidates=[]
    for post,v in j.shores.items():
        if not post.startswith('SP-') or v['max_extension_ft']<extension:continue
        for s in j.space:
            applied=psf*s*s
            if applied>v['rated_capacity_lb']:continue
            n=grid(z,s)
            candidates.append((n*v['cost_units'],applied,post,n,s))
    cost,load,post,n,s=min(candidates)
    shoring=dict(post_type=post,spacing_ft=s,posts=n,design_load_per_post_lb=round(load,4),
                 extension_ft=round(extension,4),design_load_psf=psf,protective_deck='yes' if i in j.occupied else 'no')
    periods,_,full,_=block(j,i)
    assert j.shores['RS-16']['max_extension_ft']>=w['clear_height_ft']
    reshore=dict(required='yes',post_type='RS-16',spacing_ft=p['reshore_spacing_ft'],posts=grid(z,p['reshore_spacing_ft']),
                 install_day=start+periods['STRK'][0],remove_day=start+full)
    wind=p['construction_wind_psf']*w['wind_exposed_sf']
    notional=p['notional_lateral_fraction']*psf*w['area_sf']
    demand=max(wind,notional);unit=j.comp['XB-1']['ultimate_capacity_lb'];count=ceil(demand/unit)
    braces=dict(lateral_system='temporary_bracing',braced_bays=count,capacity_lb=count*unit)
    check=dict(stage_id=i,zone=w['zone'],level=w['level'],lateral_system=braces['lateral_system'],
               demand_lb=round(demand,5),capacity_lb=count*unit,verdict='pass',governing='wind' if wind>=notional else 'notional')
    return dict(shoring=shoring,reshore=reshore,scaffold=drawing(j,i,access(j,w,duty)),bracing=braces,crane=crane(j,z,w['heaviest_pick_lb'])),check
if __name__=='__main__':
    from lift_plan import Job
    j=Job()
    cases=[design(j,i,0) for i in j.work]
    print(len(cases),min(a['crane']['rated_capacity_lb']-j.work[s['stage_id']]['heaviest_pick_lb'] for a,s in cases))
    print(sorted(set((a['scaffold']['height_ft'],a['scaffold']['duty_class'],a['scaffold']['bearing_pressure_psf']) for a,s in cases)))

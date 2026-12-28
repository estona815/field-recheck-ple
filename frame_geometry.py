"""Nominal module envelopes, separate from the issued work-surface dimensions."""
from math import ceil, isclose
from itertools import combinations

def nodes(bays,bay,span,enabled):
    if not enabled:return []
    step=int(span//bay)
    if step<1:raise ValueError('no eligible restraint spacing')
    return [*range(0,bays,step),bays]

def lap_rules(j):
    import re
    from access_geometry import standard,require,val
    local=' '.join(j.twp.split()).partition('4.8 ')[2].partition('## 5.')[0]
    require('overlaps' in local and 'over the bearers' in local and '(b)(7)' in local,'lap detail unavailable')
    use=val(local,r'planks are ([\d.]+) feet long')
    require(use==j.comp['PL-95']['length_ft'],'plank schedule conflict')
    src=standard('451')[1]
    edge=src.partition('(4) Each end of a platform')[2].partition('(5)(i)')[0]
    end=src.partition('(5)(i) Each end of a platform')[2].partition('(ii)')[0]
    lap=src.partition('(7) On scaffolds where platforms')[2].partition('(8)')[0]
    require(use<=val(end,r'^ ([\d.]+) feet') and 'only over supports' in lap,'check platform length and bearer')
    low=val(edge,r'at least ([\d.]+) inches')
    high=val(end,r'more than ([\d.]+) inches')
    overlap=val(lap,r'not be less than ([\d.]+) inches')
    require(0<low<high and overlap>0,'invalid end or lap limits')
    return low,high,overlap

def fit_planks(j,bays,bay):
    length=j.comp['PL-95']['length_ft']
    extra=length-bay
    if extra<0:return
    if not extra:return (0,[],1.)
    if bays<2:return
    lo,hi,minimum=lap_rules(j)
    end=(lo+hi)/24
    if not 0<end<extra:return
    # Centre all inner planks. At the terminal bays move excess inward.
    left=[end]+[extra/2]*(bays-2)+[extra-end]
    right=[extra-x for x in left]
    if max(left+right)>=bay:return
    laps=[right[i]+left[i+1] for i in range(bays-1)]
    if 12*min(laps)<minimum:return
    if any(right[i]+left[i+2]>=bay for i in range(bays-2)):return
    # Unit plank dead load, reactions by simple moment balance at each bearer.
    at=[0.]*(bays+1)
    for i,x in enumerate(left):
        r=(length/2-x)/bay
        if not 0<r<1:return
        at[i]+=1-r
        at[i+1]+=r
    return end,laps,max(1.,max(at))

def uniform_system(j):
    """Select one interchangeable stock family by total access component cost."""
    from lift_design import candidates
    totals={k:0 for k in j.system}
    for i,w in j.work.items():
        duty='heavy' if j.mixes[w['mix_id']]['placement']=='crane_bucket' else ('medium' if i in j.occupied else 'light')
        costs={name:cost for cost,name,_ in candidates(j,w,duty)}
        totals={name:v+costs[name] for name,v in totals.items() if name in costs}
    if not totals:raise ValueError('No common frame system for all work areas')
    j.family_costs=totals
    return min(totals,key=lambda k:(totals[k],k))

def envelopes(j):
    from lift_design import access
    j.family=uniform_system(j)
    j.runs={}
    j.exclusive={i:[] for i in j.work}
    for i,w in j.work.items():
        z=j.z[w['zone']]
        if (z['exterior_face'] not in ('north','south') or
            not isclose(z['x1_ft']-z['x0_ft'],w['face_length_ft'],abs_tol=.01) or
            not isclose(w['face_length_ft'],z['face_length_ft'],abs_tol=.01)):
            raise ValueError('verify scaffold run and drawing axis')
        duty='heavy' if j.mixes[w['mix_id']]['placement']=='crane_bucket' else ('medium' if i in j.occupied else 'light')
        a=access(j,w,duty)
        length=a['bays']*j.system[a['system']]['bay_length_ft']+2*a['end_ft']
        x=(z['x0_ft']+z['x1_ft']-length)/2
        j.runs[i]=(z['exterior_face'],x,x+length,length)
    # Reserve overlapping reaches of each facade independently during erection through strike.
    pairs=set()
    for a,b in combinations(j.runs,2):
        fa,la,ra,_=j.runs[a]
        fb,lb,rb,_=j.runs[b]
        if fa==fb and min(ra,rb)>max(la,lb)+1e-7:
            za,zb=sorted((j.work[a]['zone'],j.work[b]['zone']))
            if za!=zb:pairs.add((za,zb))
    for pos,pair in enumerate(sorted(pairs)):
        for i,w in j.work.items():
            if w['zone'] in pair:j.exclusive[i].append(pos)
    j.pair_count=len(pairs)

def drawing(j,i,a):
    face,left,right,length=j.runs[i]
    frame=j.system[a['system']]
    if not isclose(length,a['bays']*frame['bay_length_ft']+2*a['end_ft']):raise ValueError('run changed')
    a.update(first_bearer_x_ft=round(left+a['end_ft'],5),face_axis=face,run_start_x_ft=round(left,5),run_end_x_ft=round(right,5),
             run_ft=length,anchor_status='HOLD for verified supports, reactions and edge clearances')
    return a

def schedule_note(j,works,peak):
    rows=['## Assembled runs and restraint review',
          'The work elevation is the issued height above grade. The frame stack extends to the next whole lift. '
          'Use the higher envelope for the restraint screen and the scheduled elevation for work volume. '
          'Centre each run on the scheduled frontage. Reserve the entire run from erection through dismantling. '
          'Block simultaneous use where these envelopes overlap. Check clearance beyond each frontage before release.',
          f"Single stock family {j.family} minimizes total priced access parts among geometrically feasible uniform alternatives. No optimality claim for the full calendar. The peak assembled run including plank ends is {peak:g} ft. The site limit is {j.p['scaffold_stock_ft']:g} ft.",
          'The run includes both terminal projections. Node zero is the first bearer inside the deck edge. Each tie node is indexed in whole bays. Tie each listed column at every scheduled elevation on a horizontal member engaging both leg lines. '
          'An empty list records no ratio-triggered ties. Eccentric loading, inadequate anchorage or unverified access requires a separate design. '
          'Calculated vertical reactions do not establish anchor capacity. Hold every termination for review against the actual substrate.',
          '| Lift | Deck x (ft) | First bearer x (ft) | Stack (ft) | Stack ratio | Tie nodes | Tie heights (ft) | Top gap (ft) | Leg (lb) |',
          '|---|---|---:|---:|---:|---|---|---:|---:|']
    for i,x in sorted(works.items()):
        a=x['scaffold']
        fmt=lambda seq:', '.join(f'{q:g}' for q in seq) or 'None'
        gap=f"{a['stack_height_ft']-a['tie_levels_ft'][-1]:g}" if a['tie_levels_ft'] else 'n/a'
        rows.append(f"| {i} | {a['run_start_x_ft']:.3f} to {a['run_end_x_ft']:.3f} | {a['first_bearer_x_ft']:.3f} | {a['stack_height_ft']:g} | "
                    f"{a['stack_ratio']:.3f} | {fmt(a['tie_nodes'])} | {fmt(a['tie_levels_ft'])} | {gap} | {a['design_reaction_lb']:g} |")
    return '\n\n'.join(rows[:4])+'\n\n'+'\n'.join(rows[4:])

def independent(j,i,a):
    # No calls to the sizing, node selection or reservation functions.
    w=j.work[i];z=j.z[w['zone']]
    f=j.system[a['system']];p=j.p
    bay=f['bay_length_ft'];step=f['frame_height_ft'];base=f['base_width_ft']
    height=w['scaffold_height_ft']
    assert a['frame_lifts']==ceil(height/step) and a['bays']==ceil(w['face_length_ft']/bay)
    stack=step*a['frame_lifts']
    assert stack==a['stack_height_ft'] and abs(stack/base-a['stack_ratio'])<1e-5
    assert abs(height/base-a['height_to_base_ratio'])<1e-5
    assert a['system']==j.family and a['face_axis']==z['exterior_face']
    end=a['end_ft']
    n=a['bays']
    length=j.comp['PL-95']['length_ft']
    assert isclose(a['run_ft'],n*bay+2*end) and a['run_ft']==j.runs[i][3]
    assert abs(a['first_bearer_x_ft']-a['run_start_x_ft']-end)<1e-5
    dead=1.
    if length>bay:
        low,high,minimum=lap_rules(j)
        assert low<=end*12<=high and n>=2
        starts=[-end]+[bay*(k+.5)-length/2 for k in range(1,n-1)]+[n*bay+end-length]
        assert len(a['laps_ft'])==n-1
        right=[]
        for k,l in enumerate(starts):
            assert l<k*bay<(k+1)*bay<l+length
            right.append((l+length/2-k*bay)/bay)
            assert 0<right[-1]<1
            if k:
                joint=starts[k-1]+length-l
                assert joint*12>=minimum and isclose(a['laps_ft'][k-1],joint)
            if k>1:assert starts[k-2]+length<l
        dead=max([1.]+[1+x-y for x,y in zip(right,right[1:])])
    else:assert length==bay and end==0 and not a['laps_ft']
    assert isclose(dead,a['plank_reaction_factor'])
    x,y=a['run_start_x_ft'],a['run_end_x_ft']
    assert abs(y-x-a['run_ft'])<1e-5 and abs((x+y)-(z['x0_ft']+z['x1_ft']))<2e-5
    assert x<=z['x0_ft']+1e-5 and y+1e-5>=z['x1_ft']
    vert,cols=a['tie_levels_ft'],a['tie_nodes']
    assert type(vert)is list and type(cols)is list
    assert all(type(t)is int for t in cols)
    assert type(a['tie_columns'])is int and type(a['ties'])is int
    assert a['tie_columns']==len(cols) and a['ties']==len(cols)*len(vert)
    limit=base*p['height_to_base_ratio_limit']
    if stack<=limit:
        assert vert==cols==[] and a['tie_columns']==a['ties']==0
    else:
        assert cols and cols[0]==0 and cols[-1]==a['bays'] and vert
        assert all(0<(b-c)*bay<=p['tie_horizontal_interval_max_ft']for c,b in zip(cols,cols[1:]))
        members=[n*step for n in range(1,a['frame_lifts']+1)]
        assert all(v in members for v in vert)
        assert abs(vert[0]-limit)==min(abs(v-limit) for v in members)
        assert 0<=stack-vert[-1]<=limit
        spacing=p['tie_interval_narrow_ft' if base<=3 else 'tie_interval_wide_ft']
        assert all(0<b-c<=spacing for c,b in zip(vert,vert[1:]))
    # Independent per-leg takeoff with the stated nominal accessory allowance.
    reaction=(f['frame_weight_lb']*a['frame_lifts']/2+
        a['platform_levels']*(dead*a['planks_per_bay']*j.comp['PL-95']['weight_lb']+
        a['maximum_intended_load_lb']*p['scaffold_capacity_factor'])/2+
        300+len(vert)*j.comp['TIE-1']['weight_lb'])
    assert abs(reaction-a['design_reaction_lb'])<.001 and reaction<=f['leg_ultimate_lb']
    assert a['anchor_status'].startswith('HOLD')


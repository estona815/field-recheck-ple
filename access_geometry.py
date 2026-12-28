"""Access geometry and evidence from the issued project set. No field release."""
import re
from pathlib import Path
from math import ceil
from functools import lru_cache

def require(ok, reason):
    if not ok:raise ValueError(reason)

@lru_cache(maxsize=10)
def adopted(path):
    title,_,text=Path(path).read_text(encoding='utf-8').partition('\n')
    return title.strip('# ').split(' — ')[0],' '.join(text.split())

def standard(section):
    doc,src=adopted(Path('rules','29_CFR_1926_'+section+'.md').resolve())
    require(doc=='29 CFR 1926.'+section,'document identity')
    return doc,src

def val(text,rx):
    found=re.findall(rx,text,re.I)
    require(len(found)==1,'ambiguous or absent evidence for '+rx)
    return float(found[0])

def gap_limit(src):
    part=src.partition('(b) Scaffold platform construction.')[2].partition('(ii)')[0]
    require('fully planked' in part and 'adjacent units' in part and 'uprights' in part,'platform rule')
    return val(part,r'no more than ([\d.]+) inch')

def layout(clear,unit,minimum,needed,gap):
    require(min(clear,unit,minimum,needed,gap)>0,'invalid deck geometry')
    # With n planks there are n-1 internal joints and two outside gaps.
    n=max(needed,ceil(minimum/unit),ceil((clear-gap)/(unit+gap)))
    net=unit*n
    if net>clear:return None
    opening=(clear-net)/(n+1)
    if opening>gap+1e-9:return None
    return n,net,opening

def access_note(j,works,stats):
    p=j.p
    sc=[x['scaffold']for x in works.values()]
    designs=sorted(set((d['system'],d['planks_per_bay'],d['platform_width_in'],d['joint_in'],d['joint_limit_in']) for d in sc))
    lines=['## Design checks and hold points','',
           'Use a supported system. Keep the bucket on the slab, off the access platform. '
           'Stop work for review of restraint if a load is eccentric. Secure the first tie at the frame node nearest the ratio limit. '
           'Engage both rows of legs, including the two ends of the run. Verify anchor reactions, actual clear widths and end connections before approval.']
    for name,n,w,g,limit in designs:
        b=j.system[name]['base_width_ft']*12
        lines.append(f'For {name} the nominal transverse opening is {b:g} in. Use {n} planks per bay, '
                     f'{w:g} in net, with {n+1} equal spaces including both edges. The planned gap is {g:.4f} in '
                     f'against {limit:g} in under 29 CFR 1926.451(b)(1)(i). Refit or hold if any gap exceeds the limit. '
                     'Hold for surface and fit verification.')
    if any(a['end_ft'] for a in sc):
        groups=sorted(set((a['bays'],a['end_ft'],tuple(a['laps_ft']))for a in sc if a['end_ft']))
        lines.append('Under TWP-09 section 4.8 each plank crosses its own bay. Centre inner planks. '
                     'Shift the two end planks inward to balance their exposed end margins. '
                     'The register gives minimum overlap and terminal projection limits. '
                     'The table lists every overlap in order along the run, each one over its bearer. '
                     'Block both end tails at the bearer line. No loads on tails. '
                     'Hold for manufacturer approval of overlap, anti-slip connections, transitions, '
                     'bearing and trip control. Review anchor sites separately.')
        table=['| Bays | Projection per end (in) | Laps in order (in) |','|---:|---:|---|']
        for nb,end,laps in groups:
            spans=', '.join(f'{v*12:g}'for v in laps)
            table.append(f'| {nb} | {12*end:g} | {spans} |')
        lines.append('\\n'.join(table))
    if any(not a['end_ft'] for a in sc):
        lines.append('Equal length decks require compatible hooked ends on each common bearer.')
    levels=sorted(set((x['height_ft'],tuple(x['tie_levels_ft'])) for x in sc))
    for h,arr in levels:
        decision=('ties at '+', '.join(f'{v:g}'for v in arr)+' ft above grade' if arr else 'below the ratio trigger, verify load symmetry')
        lines.append(f'At {h:g} ft, {decision}.')
    lines+=['Check access landings, inclined stairs and their separate handrails before use. '
            'Inspect scaffold components before each shift and after any event affecting integrity. '
            'Verify supporting sills and inspection records for shores before erection and again before, during and after each pour. '
            'Mark exits. Keep stored items out of aisles, opening setbacks and unprotected perimeter setbacks. '
            'Use nonconducting tag lines where needed. Require a spotter if the operator loses sight of the warning line.',
            '## Concrete release and actual margins',
            'Apply TWP-09 clauses 6.3 and 6.4. Keep formwork and shores until the specified early age and approval. '
            'Strike and reshore simultaneously. For a missed exchange hold the original support to full strength. '
            'The calculation assumes no unshored interval. Recheck concrete capacity before removal.']
    for k,m in sorted(j.mixes.items()):
        if any(w['mix_id']==k for w in j.work.values()):
            lines.append(f"{k} has an early strike at {m['strike_days']:g} days after placement with immediate reshoring. "
                         f"Keep replacement posts for another {m['full_strength_days']-m['strike_days']:g} days at minimum.")
    lines.append(f"Minimum net width reserve is {min(d['platform_width_in'] for d in sc)-p['platform_min_width_in']:g} in. "
                 f"Peak crane use leaves {p['crane_shift_hours']-stats['peak']['crane_shift_hours']:.3f} hours per shift. "
                 f"The governing shoring day leaves {p['shoring_stock_sf']-stats['peak']['shoring_stock_sf']:.2f} sf. "
                 "The following table identifies the governing physical check per zone. A site hold overrides any positive margin.")
    return '\n\n'.join(lines)

def references(j,tw,add):
    doc,src=standard('451')
    require(all(standard(k)[0]in j.twp for k in ['451','703','250','1408','34']),'unadopted source')
    def cite(k,c,label,anchor,value='',unit='',ids=None):
        name,t=standard(k)
        require(anchor in t and c.split(')')[0]+')' in t,'unavailable reference '+c)
        add(label,name,c,value,unit,ids)
    cite('451','(b)(1)','Continuous decking across the working level','fully planked')
    cite('451','(b)(1)(i)','Maximum joint or edge space without exception','adjacent units',gap_limit(src),'in')
    lapped={i for i,x in tw.items() if x['scaffold']['end_ft']}
    abutted=set(tw)-lapped
    if lapped:
        from frame_geometry import lap_rules
        lo,hi,minimum=lap_rules(j)
        cite('451','(b)(4)','Minimum free end past bearer','centerline',lo,'in',lapped)
        cite('451','(b)(5)(i)','Maximum free end for short units','support more than',hi,'in',lapped)
        cite('451','(b)(7)','Minimum lap across a support','only over supports',minimum,'in',lapped)
    if abutted:
        cite('451','(b)(4)','Use positive hook retention at plank ends','hooks or equivalent',ids=abutted)
        cite('451','(b)(6)','Common support only for compatible hooked ends','common supports',ids=abutted)
    tied={i for i,x in tw.items() if x['scaffold']['ties']}
    if tied:
        cite('451','(c)(1)(i)','Connect at nodes supporting both lines of legs','both inner and outer',ids=tied)
        cite('451','(c)(1)(ii)','Tie the two end frames and intermediates','at each end',ids=tied)
        cite('451','(c)(1)(ii)','Top clearance in multiples of the base width','top guy',j.p['height_to_base_ratio_limit'],'ratio',tied)
    cite('451','(c)(1)(iii)','Require restraint before any offset load','eccentric load')
    cite('451','(c)(2)(i)','Confirm footing stability before release','Footings shall')
    cite('451','(c)(3)','Brace and plumb all supported legs','plumb and braced')
    cite('451','(f)(1)','Limit applied load by rating and selected duty','rated capacities')
    cite('451','(f)(3)','Competent inspection at each shift and after damaging events','before each work shift')
    stair=src.partition('(4) Stairtowers')[2].partition('(xiii)')[0]
    for key,label,pat,unit in [
        ('','First step maximum',r'bottom step is not more than (\d+) inches','in'),
        ('(vii)','Stairrail lower bound',r'Stairrails shall be not less than (\d+) inches','in'),
        ('(vii)','Stairrail upper bound',r'nor more than (\d+) inches','in'),
        ('(viii)','Landing clear width',r'landing platform at least (\d+) inches','in'),
        ('(viii)','Landing clear length',r'wide by at least (\d+) inches','in'),
        ('(ix)','Stair clear width',r'stairway shall be at least (\d+) inches','in'),
        ('(xi)','Stair slope minimum',r'between (\d+) degrees','degrees'),
        ('(xi)','Stair slope maximum',r'degrees and (\d+) degrees','degrees')]:
        cite('451','(e)(4)'+key,label,'Stairtowers',val(stair,pat),unit)
    for k,c,label,anchor in [
        ('451','(e)(4)(i)','Rails on both sides of the stairs','midrail'),
        ('451','(e)(4)(x)','Specify slip-resistant stairs and landings','slip-resistant'),
        ('451','(e)(4)(xii)','Protect landing edges','each landing'),
        ('703','(b)(1)','Verify shores before assembly','prior to erection'),
        ('703','(b)(2)','Reject damaged equipment','damaged'),
        ('703','(b)(3)','Inspect erected shores around each placement','during, and immediately after'),
        ('703','(b)(5)','Verify sound load bearing sills','sills for shoring'),
        ('703','(b)(6)','Check contact and restraint at heads and bases','firm contact'),
        ('703','(b)(7)','Prohibit eccentric reactions without design','Eccentric loads'),
        ('34','(b)','Mark exits and routes','readily visible'),
        ('250','(a)(3)','Keep aisles available for passage','Aisles'),
        ('1408','(b)(1)','Review the exclusion zone with the operator and crew','planning meeting'),
        ('1408','(b)(2)','Only nonconductive tag lines where used','non-conductive'),
        ('1408','(b)(3)','Place high visibility barrier at required clearance and assign spotter for lost visibility','elevated warning line'),
        ('1408','(b)(4)(iv)','Set range limit for the full movement envelope','automatically limits')]:
        cite(k,c,label,anchor)
    cite('250','(b)(1)','Setback for storage near a wall lower than the stack','exterior wall',
         val(standard('250')[1],r'nor within (\d+) feet of an exterior wall'),'ft')
    add('Allow only the issued handover scope','TWP-09','1.1')
    add('Check each zone on every level','TWP-09','1.3')
    add('Check the price and compliance of each lift separately','TWP-09','10.3')
    add('Form removal without replacement support','TWP-09','6.3',j.p['full_strength_days'],'days')
    add('Earliest removal of reshores from placement','TWP-09','6.4',j.p['full_strength_days'],'days')
    tall={i for i,v in tw.items() if v['scaffold']['height_ft']>j.p['rest_platform_interval_ft']}
    if tall:add('Trigger for intermediate rest stops','TWP-09','4.6',j.p['rest_platform_interval_ft'],'ft',tall)
    rs,={x['reshore']['post_type'] for x in tw.values()}
    require(rs in j.twp,'support selection')
    add('Support layout below the slab','TWP-09','6.4',rs)
    add('Daily transfer of scheduled crane time across the activity','TWP-09','8.1')
    add('Protect both post systems during their exchange','TWP-09','8.3')
    add('Reserve laydown through placement','TWP-09','8.4')
    add('Check actual radius against standing position and chart','TWP-09','9.1')
    add('Use the line-side clearance as a radius limit','TWP-09','9.2',j.clear,'ft')
    for key,rows,field,unit,clause in [('shoring',j.shores,'rated_capacity_lb','lb','6.1'),
            ('shoring',j.shores,'max_extension_ft','ft','6.1'),
            ('scaffold',j.system,'leg_ultimate_lb','lb','4.1')]:
        which='system' if key=='scaffold' else 'post_type'
        for name,item in rows.items():
            ids={i for i,x in tw.items() if x[key][which]==name}
            if ids:add(name+' '+field.replace('_',' '),'TWP-09',clause,item[field],unit,ids)


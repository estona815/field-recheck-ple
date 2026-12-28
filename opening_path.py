"""Verify issued trim, then separate deck coverage, shear paths and axial assumptions."""
from fractions import Fraction
import re,math
import numpy as np
import ezdxf,openpyxl,ifcopenshell,ifcopenshell.geom as geom
from design_inputs import Manual,one,pull
from roof_duty import check
from measure_roof import bbox

def detail(lines,E,bearing):
    def unique(expr):
        hits=[m for s in lines if (m:=re.search(expr,s,re.I))]
        check(len(hits)==1,'ambiguous opening detail')
        return hits[0]
    shape=unique(r'\bL([\d/.-]+)X([\d/.-]+)X([\d/.-]+)\s+HEADER ANGLES?\b.*ALL SIDES.*WELDED TO JOISTS')
    unique(r'HEADER ANGLES AT EVERY ROOF OPENING')
    b=unique(r'MIN\.?\s*([\d/.-]+)"\s*BEARING ON THE HEADER')
    def inch(s):
        v=s.split('-')
        check(len(v)==1 or (len(v)==2 and '/' in v[1] and v[0].isdigit()),'ambiguous dimension')
        return float(sum(Fraction(x) for x in v))
    A,B,t=map(inch,shape.groups())
    check(inch(b[1])==bearing and E>0 and 0<t<min(A,B) and min(A,B)-t>=bearing,'check angle and seat')
    # Nominal square corner, not a published design area or connection rating.
    return dict(angle='L'+'x'.join(shape.groups()),E=E,bearing=bearing,nominal_area=t*(A+B-t),
                trial_EA=E*t*(A+B-t),thickness=t)

def evidence(p,d):
    l=Manual('project/*structural/*Lateral*.pdf')
    E=pull(l.text,r'axial stiffnesses used, with E = ([\d,]+) ksi')
    check(re.search(r'7\.2 .*?opening frames modelled as axial members',l.text),'review opening stiffness basis')
    det=ezdxf.readfile(one('project/*drawings/structural/S-501*.dxf')).modelspace()
    texts=[e.dxf.text for e in det.query('TEXT[layer=="S-ANNO"]')]
    facts=detail(texts,E,d['bearing_min'])
    check(facts['thickness']>=d['thickness_min'],'verify header steel thickness')
    marks=[e for e in det.query('TEXT[layer=="S-ANNO"]') if 'FRAMED ROOF OPENING' in e.dxf.text and 'TYPICAL' in e.dxf.text]
    check(len(marks)==1,'opening detail title')
    at=marks[0].dxf.insert
    refs=[v for v in det.query('TEXT[layer=="S-ANNO"]') if v.dxf.text.isdigit()]
    facts['detail']=min(refs,key=lambda v:v.dxf.insert.distance(at)).dxf.text
    # A typical detail is a schematic. Read its linework only to flag the
    # difference with coordination geometry. Never use it to alter a joist.
    shapes=[bbox(v.get_points('xy')) for v in det.query('LWPOLYLINE[layer=="S-DETL"]') if v.closed]
    pairs=[inner for inner in shapes for outer in shapes if
           outer[0]<inner[0]<inner[2]<outer[2] and outer[1]<inner[1]<inner[3]<outer[3]]
    lines=[(v.dxf.start,v.dxf.end) for v in det.query('LINE[layer=="S-DETL"]') if v.dxf.start.x==v.dxf.end.x]
    def thru(q):
        a,b,c,t=q
        return {u.x for u,v in lines if a<=u.x<=c and min(u.y,v.y)<=b and max(u.y,v.y)>=t}
    schematic,=[q for q in pairs if {q[0],q[2]}<=thru(q)]
    facts['typical_internal']=len(thru(schematic))-2
    schedule=openpyxl.load_workbook(one('project/*structural/*Joist*Schedule*.xlsx'),read_only=True,data_only=True)
    note,=[str(n) for n,t in schedule['Notes'].values if 'terminated on the opening frame' in str(t)]
    facts['note']=note
    model=ifcopenshell.open(str(one('15_model/*.ifc')))
    unit,=[u for u in model.by_type('IfcSIUnit') if u.UnitType=='LENGTHUNIT']
    check(unit.Name=='METRE' and unit.Prefix=='MILLI','model unit')
    opt=geom.settings();opt.set(opt.USE_WORLD_COORDS,True)
    def extent(o):
        s=geom.create_shape(opt,o)
        return bbox(np.asarray(s.geometry.verts).reshape((-1,3))[:,:2]/.3048)
    voids={extent(e):e.Name for e in model.by_type('IfcOpeningElement')}
    check(sorted(voids)==sorted(tuple(b) for b in p['openings']),'IFC openings differ')
    check(len(set(voids.values()))==len(voids) and all(re.fullmatch(r'[A-Za-z0-9-]+',k) for k in voids.values()),'opening labels')
    joists=[];girders=[]
    for beam in model.by_type('IfcBeam'):
        a,b,c,e=extent(beam)
        if e-b>c-a:joists.append((round((a+c)/2,4),b,e))
        else:girders.append((round((b+e)/2,4),a,c))
    xs=sorted(u[0] for u,v in p['framing']['S-JOIST'])
    ys=sorted(u[1] for u,v in p['framing']['S-GIRDER'])
    dx,dy=p['pitch'];h=ys[1]-ys[0]
    check(sorted(joists)==[(x,b,e)for x in xs for b,e in zip(ys,ys[1:])],'joist envelopes differ')
    check(all(b-a==dx for a,b in zip(xs,xs[1:])) and all(b-a==h for a,b in zip(ys,ys[1:])) and h%dy==0,'uneven spacing')
    for y in ys:
        spans=sorted((a,c)for z,a,c in girders if z==y)
        check(spans and spans[0][0]==0 and spans[-1][1]==xs[-1] and
              all(b==c for (_,b),(c,_) in zip(spans,spans[1:])),'girder run')
    check(all(z in ys for z,_,_ in girders),'additional girders')
    facts.update(joists=len(joists),girders=len(girders),holes=[],depth=h)
    used=set()
    for (a,b,c,e),tag in sorted(voids.items()):
        check(a in xs and c in xs and 0<a<c<xs[-1] and 0<b<e<ys[-1],'opening side rails')
        y,=[t for t in ys[:-1] if t<=b<e<=t+h]
        crossing=[x for x,r,s in joists if a<x<c and r<e and b<s]
        limit=[a,dy*math.floor(b/dy),c,dy*math.ceil(e/dy)]
        bounds=[a,y,c,y+h]
        parts={(x,y) for x in xs if a<=x<c}
        check(not used.intersection(parts),'shared interrupted bay requires separate treatment')
        used.update(parts)
        actual=(c-a)*(e-b);grid=(c-a)*(limit[3]-limit[1])
        facts['holes'].append(dict(tag=tag,box=[a,b,c,e],grid=limit,bay=bounds,crossing=sorted(crossing),
            physical=actual,excluded=grid,interrupted=(c-a)*h,retained=(c-a)*h-grid,perimeter=2*(c-a+e-b)))
    check(sum(q['excluded'] for q in facts['holes'])==p['dropped']*dx*dy,'grid exclusions')
    facts['interrupted']=len(used)
    return facts

def axial(facts,mode,dx):
    """Local line stiffness and optional header ties. No new ground connections."""
    check(mode in ('issued','gap','coupled','bypass'),'unknown study case')
    edges={};headers=[]
    for hole in facts['holes']:
        a,b,c,t=hole['box'];y=hole['bay'][1];H=facts['depth']
        for x in hole['crossing']:
            edges[x,y]=('cross',hole['tag'],t-b)
        for x in (a,c):
            check((x,y) not in edges,'shared opening rail')
            edges[x,y]=('rail',hole['tag'],t-b)
        if mode in ('coupled','bypass'):
            for line in (b,t):
                u=(line-y)/H
                # Subdivide at each joist. Impose linear in-bay horizontal compatibility
                # only in the trial, reproducing rigid translation and rotation exactly.
                for k in range(round((c-a)/dx)):
                    x=a+dx*k
                    headers.append(([(x,y,u-1),(x,y+H,-u),(x+dx,y,1-u),(x+dx,y+H,u)],
                                   facts['trial_EA']/(12*dx),hole['tag']))
    def coefficient(x,y,EA):
        kind,tag,length=edges.get((x,y),('',None,0))
        H=facts['depth']
        if kind=='cross' and mode in ('gap','bypass'):return 0.,tag
        if kind=='rail' and mode in ('coupled','bypass'):
            # Segments outside trim in series with the parallel joist and angle segment.
            return H/((H-length)/EA+length/(EA+facts['trial_EA'])),None
        return EA,tag if kind=='cross' else None
    return coefficient,headers

def equilibrium(trim,labels,F,U,stab,Kb,coords,cross,trial,segments,flow,dx,dy):
    # Base shear and moment are taken about the plan centre, in kip and kip-ft.
    R=np.zeros_like(U)
    for axis,j,k in Kb:R[j]+=k*U[j]
    net=F-R-stab*U
    x,y=(coords-coords.mean(axis=0)).T
    def moment(load):return x@load[1::2]-y@load[::2]
    def vector(load):return load.reshape((-1,2,len(labels))).sum(axis=0)
    total=F.sum(axis=0)
    applied=moment(F)
    for i,(axis,wind,ecc) in enumerate(labels):
        check(abs(applied[i]-(1 if axis else -1)*ecc*np.ptp(coords[:,1-axis])*total[i])<1.e-6,'load moment')
    check(abs(vector(net)).max()<1.e-6 and abs(moment(net)).max()<1.e-4,'global residual')
    paths={}
    for hole in trim['holes']:
        tag=hole['tag'];a,b,c,t=hole['bay']
        near=[i for i,(x0,y0) in enumerate(segments) if x0<=c and x0+dx>=a and y0<=t and y0+dy>=b]
        through=[(U[j]-U[i])*k for name,i,j,k in cross if name==tag]
        caps=[sum(U[i]*r for i,r in row)*k for name,row,k in trial if name==tag]
        paths[tag]=dict(near_plf=float(flow[near].max()),members=len(through),
            single_kip=float(np.max(np.abs(through))) if through else 0.,
            coincident_kip=float(np.max(np.sum(np.abs(through),axis=0))) if through else 0.,
            header_kip=float(np.max(np.abs(caps))) if caps else None)
    rows=[]
    for n,(axis,wind,ecc) in enumerate(labels):
        rows.append(dict(case='S%02d'%((5 if wind else 7)+axis),ecc=ecc,
            applied=vector(F)[:,n].tolist(),reactions=vector(R)[:,n].tolist(),
            stabilizers=vector(stab*U)[:,n].tolist(),input_moment=float(applied[n]),
            brace_moment=float(moment(R)[n]),spring_moment=float(moment(stab*U)[n]),
            abs_spring_fraction=float(np.abs(U[:,n]).sum()*stab/total[n]),
            peak_plf=float(flow[:,n].max()),peak_sw=list(map(float,segments[np.argmax(flow[:,n])]))))
    return dict(holes=paths,rows=rows,net_kip=float(abs(vector(net)).max()),
                braces_only_kip=float(np.linalg.norm(vector(F-R),axis=0).max()),
                braces_only_moment=float(abs(moment(F-R)).max()),
                net_moment=float(abs(moment(net)).max()),abs_spring_fraction=max(r['abs_spring_fraction'] for r in rows))

def study(p,d,ch,facts):
    from diaphragm import assemble
    from shapely.geometry import box
    materials=ch['profiles'];dx,dy=p['pitch'];depth=facts['depth']
    ids={};checks=[]
    for k,rect in zip(ch['ids'],ch['regions']):
        a,b,c,t=rect
        for i in range(round(a/dx),round(c/dx)):
            for j in range(round(b/dy),round(t/dy)):
                check((i,j) not in ids,'overlap')
                ids[i,j]=k
    check(len(ids)==p['deck_cells'],'deck takeoff')
    for q in facts['holes']:
        touch={k for k,r in zip(ch['ids'],ch['regions']) if box(*q['grid']).touches(box(*r))}
        check(touch and all(materials[i]['n']>=d['mins'][0] and materials[i]['ns']>=d['mins'][1] for i in touch),'opening attachment')
        checks.append(sorted('Z%d'%(i+1)for i in touch))
    variants={}
    for mode in ('issued','gap','coupled','bypass'):
        solve=assemble(p,d,trim=facts,mode=mode)
        self_check={};stiff=[];strength=[]
        for x,y in solve.segments:
            strips=[materials[ids[round(x/dx),round(y/dy)+j]]for j in range(round(depth/dy))]
            stiff.append(len(strips)/sum(1/m['G'] for m in strips))
            strength.append(min(m['shear']for m in strips))
        check(len(stiff)+facts['interrupted']==p['width']*p['height']/(dx*depth),'panel count')
        summary,_,field=solve(np.asarray(stiff),details=True,audit=self_check)
        if mode=='issued':
            for s,m in summary.items():
                for key in ('shear','deflection','chord','collector','absolute'):
                    check(abs(m[key]-ch['cases'][s][key])<1.e-6,'base replay')
                check(m['classification']==ch['cases'][s]['classification'],'base classification')
        peak=lambda key:max(v[key]for v in summary.values())
        self_check.update(peak_plf=peak('shear'),dd=peak('deflection'),absolute=peak('absolute'),
            chord=peak('chord'),collector=peak('collector'),panels=len(stiff),cases=summary,
            amplified_y=summary['S08']['collector']*d['omega'],
            shear_ratio=float(np.max(np.array(list(field.values()))/np.asarray(strength))),
            paired=max(a['ratio']for v in summary.values()for a in v['pairs']))
        variants[mode]=self_check
    return dict(study=variants,adjacent_zones=checks)

def citations(rows,p,d,facts):
    lat=one('project/*structural/*Lateral*.pdf').stem.split('_')[0]
    main=one('project/*structural/*Structural*Roof*Rev*.pdf').stem.split('_')[0]+' Rev '+str(d['revision'])
    note=one('15_model/*Note*.txt').read_text()
    check(re.search(r'prismatic envelopes',note,re.I) and re.search(r'welds and bolts',note,re.I),'IFC scope')
    lateral=Manual('project/*structural/*Lateral*.pdf').text
    reach=pull(lateral,r'2\.4 Drag struts.*?one bay \(([\d.]+) ft\)')
    check(all(hi-lo==reach for _,_,lo,hi,_ in d['frames']),'collector reach')
    joist=one('project/*structural/*Joist*Schedule*.xlsx')
    joist_title=next(openpyxl.load_workbook(joist,read_only=True)['Joists'].values)[0].split(':')[-1].strip()
    check('joist schedule' in joist_title.lower(),'schedule title')
    crit=Manual('project/*structural/*Structural*Roof*Rev*.pdf').text
    grid=re.search(r'10\.2 Constructability .*?x direction \(a ([\d.]+) ft module\).*?y direction \(a ([\d.]+) ft module\)',crit)
    check(grid and list(map(float,grid.groups()))==list(p['pitch']),'construction grid')
    for row in rows:
        if row[0]==lat and row[1]=='7.2':
            row[2:]=['Void in deck shear field. Axial members around opening','Separate trim sensitivity and transfer review']
        if row[0]==lat and row[1]=='2.4':
            row[2:]=[f'At least {reach:g} ft each side','Collector envelope along wall']
        if row[0]==main and row[1]=='10.5':
            row[2:]=['Terminate and fasten at opening frame. Separate erection cover','All physical void edges']
        if row[0]=='Joist and Joist Girder Schedule':row[0]=joist_title
    rows.extend([
        [main,'10.2',f"Pitch X {p['pitch'][0]:g} ft and Y {p['pitch'][1]:g} ft",'Zone and cutback layout'],
        ['S-501','Detail '+facts['detail'],facts['angle']+' in, welded to joists','Headers at all actual opening edges'],
        ['S-501','Detail '+facts['detail'],f"Minimum {facts['bearing']:g} in on angle",'Deck edge seat at each framed opening'],
        [joist_title,'Notes '+facts['note'],'Stop sheets on the opening frame','Physical deck limit'],
        [lat,'6.3',f"Elastic modulus {facts['E']:g} ksi",'Elastic framing study'],
        [lat,'7.3','Omit out-of-plane action and roof finishes','In-plane stiffness'],
        [lat,'7.5','Selected attachment stiffness','Local and global shear distribution'],
        ['DC2-A-STR Roof Structure Model Rev C','Model note 4','Prismatic joists, no weld modelling','No fabrication detail inferred'],
        ['DC2-A-STR Roof Structure Model Rev C','Model note 3',f"{facts['joists']} joists and {facts['girders']} girders",'Continuity check against framing plan']])
    check(len(rows)<=150,'too many references')

def overlay(cad,ms,facts):
    # Keep all issued framing lines. Explicitly distinguish the structural model
    # from the physical opening, and mark offsets that need a detail.
    cad.linetypes.add('BAY_LIMIT',pattern=[3.,1.9,-.35,.4,-.35],description='Series shear interruption')
    for layer,color,style in [('S-PATH-BAY',4,'BAY_LIMIT'),('S-PATH-AXIS',30,'EXCLUSION'),('S-PATH-HOLD',1,'CONTINUOUS'),('S-PATH-KEY',7,'CONTINUOUS')]:
        cad.layers.add(layer,color=color,linetype=style)
    def line(layer,xy,uv):ms.add_line(xy,uv,dxfattribs={'layer':layer})
    def text(x,y,s,h=1.35):ms.add_text(s,height=h,dxfattribs={'layer':'S-PATH-KEY'}).set_placement((x,y))
    text(0,202,'MODEL LIMITS    /    STUDY ONLY    /    DO NOT FABRICATE',2.)
    text(0,198,'RED OPENING = PHYSICAL EDGE     DASHED GRID = QUANTITY ONLY     CYAN OUTLINE = BROKEN SHEAR SERIES')
    text(0,194,'ORANGE AXES = CHECK TRANSFER     RED BAR = NO SEAT VERIFIED HERE     KEEP ISSUED FRAMING FOR COORDINATION')
    text(0,190,f"S-501 / {facts['detail']}     {facts['angle']} ANGLES ALL SIDES AT PHYSICAL VOIDS     MIN {facts['bearing']:g} IN BEARING     VERIFY WELDS")
    for q in facts['holes']:
        a,b,c,t=q['box'];x,y,r,z=q['bay']
        ms.add_lwpolyline([(x,y),(r,y),(r,z),(x,z)],close=True,dxfattribs={'layer':'S-PATH-BAY'})
        for u in q['crossing']:line('S-PATH-AXIS',(u,b),(u,t))
        for real,edge in zip((b,t),(q['grid'][1],q['grid'][3])):
            if real!=edge:
                line('S-PATH-HOLD',(a,edge),(c,edge))
                text(c+1,(real+edge)/2,f'{abs(real-edge):g} FT OFFSET')
        text(a+.5,b+1,q['tag'],1.05)

def appendix(p,d,facts,result):
    data=result['study'];base=data['issued']
    total=lambda k:sum(h[k]for h in facts['holes'])
    lines=['','## Framed opening check','',
        f"S-101 and the IFC agree on the voids. The IFC has {facts['joists']} joist envelopes and {facts['girders']} girder envelopes. The coordination model omits welds. The typical detail shows {facts['typical_internal']} vertical lines through the interior between the side supports. Full joist lines on the plan do not establish fabrication continuity across a void.",
        f"Follow S-501 detail {facts['detail']} at the physical edges and joist schedule {facts['note']}. Use {facts['angle']} angles welded to joists on all sides, with {facts['bearing']:g} in minimum sheet bearing. The clear perimeter totals {total('perimeter'):g} ft before corner allowances. This is a framing check, separate from the deck cost. Verify actual seats, welds and load transfer. Do not bridge the opening with deck.",
        f"Inside {total('interrupted'):g} sf of interrupted panels, the takeoff omits {total('excluded'):g} sf for {total('physical'):g} sf of actual voids. Count the remaining {total('retained'):g} sf for gravity, uplift, attachments and cost. A missing strip breaks constant through-flow in series. The {base['panels']} complete panels use the harmonic stiffness. No extra shear capacity is assigned to the partial strips. Local redistribution at cut edges needs a finer model.",
        '', '|Opening|Physical sf|Omitted sf|No through-flow sf|Deck kept sf|Touching zones|Through axes|Peak sum kip|Nearby plf|',
        '|---|---:|---:|---:|---:|---|---:|---:|---:|']
    holds=[]
    for q,z in zip(facts['holes'],result['adjacent_zones']):
        k=q['tag'];a,b,c,t=q['box'];h=base['holes'][k]
        lines.append(f"|{k}|{q['physical']:g}|{q['excluded']:g}|{q['interrupted']:g}|{q['retained']:g}|{', '.join(z)}|{h['members']}|{h['coincident_kip']:.3f}|{h['near_plf']:.2f}|")
        for real,edge in zip((b,t),(q['grid'][1],q['grid'][3])):
            if real!=edge:
                holds.append(f"**Hold {k}** from x = {a:g} to {c:g} ft. The physical header at y = {real:g} ft is {abs(real-edge):g} ft from the grid stop at y = {edge:g} ft. Neither a seat at the grid stop nor an infill strip is inferred. Resolve the offset before cutting or attaching deck.")
    lines+=['',*holds,'',
        'Peak sum adds absolute crossing-bar forces within one load vector before taking the maximum. Nearby shear uses intact panels sharing an edge or corner with the broken bay group. These are transfer indicators, not weld or header capacity checks.',
        '', '### Sensitivity to the axial route','',
        'The workbook follows the specified continuous line grid and tabulated axial rigidities. The gap trial removes end-to-end axial transfer on intersected joist segments. It leaves the surrounding joists and girders in place.',
        f"LAT section 7.2 requires framing around the holes. Table 6-2 supplies no separate header rigidity. The coupled trial adds angles with square-corner area {facts['nominal_area']:.5f} sq in and E = {facts['E']:g} ksi, giving trial EA = {facts['trial_EA']:.1f} kip. It assumes no slip, parallel side angles over their actual lengths and linear interpolation of horizontal motion between girders. Bypass combines the gap and coupled trials. No trial adds ground supports. These idealizations are sensitivities only.",
        '', '|Model|Peak plf|Max shear ratio|Relative in|Absolute in|Chord kip|Collector kip|Class ratio|Spring fraction|',
        '|---|---:|---:|---:|---:|---:|---:|---:|---:|']
    for name,v in data.items():
        label='Grid' if name=='issued' else name.capitalize()
        lines.append(f"|{label}|{v['peak_plf']:.2f}|{v['shear_ratio']:.5f}|{v['dd']:.4f}|{v['absolute']:.4f}|{v['chord']:.3f}|{v['collector']:.3f}|{v['paired']:.4f}|{v['abs_spring_fraction']:.3g}|")
    lines+=['',f"All four variants keep the same shear mask. They isolate axial assumptions only. Excluding weak springs from reaction totals leaves at most {max(v['braces_only_kip'] for v in data.values()):.3g} kip vector imbalance and {max(v['braces_only_moment'] for v in data.values()):.3g} kip-ft imbalance about the centre. Including springs leaves at most {max(v['net_kip'] for v in data.values()):.2g} kip per axis and {max(v['net_moment'] for v in data.values()):.2g} kip-ft. The spring fraction uses the sum of absolute weak reactions on both axes divided by the applied resultant.",
            f"Against the {d['inplane_limit']:g} in diaphragm limit, the grid ratios are {base['dd']/d['inplane_limit']:.3f} relative to the moving support line and {base['absolute']/d['inplane_limit']:.3f} including support travel. Confirm the reference before relying on the relative check. The workbook uses the grid model only.",
            '','Hold for structural review. No fabrication or field release.']
    return ('\n'.join(lines)+'\n').encode()

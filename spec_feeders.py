"""Document-based conductor selection and three-phase bolted duty."""
from collections import defaultdict
from pathlib import Path
import math
import itertools
import re
import spec_references as ref
import sys
import ezdxf
import openpyxl
import pymupdf

DIST="26 20 00"
STUDY="26 05 73"
SWBD="26 24 13"
TRANSFER="26 36 23"


def unique(root,pattern):
    path,=Path(root).glob(pattern)
    if path.is_symlink() or '_superseded' in path.parts:raise ValueError(pattern)
    return path


def pdf(root,pattern):
    with pymupdf.open(unique(root,pattern)) as book:
        return '\n'.join(p.get_text() for p in book)


def geometry(path,tags):
    text=Path(path).read_text()
    assert re.search(r"IFCSIUNIT\(\*,\.LENGTHUNIT\.,\.MILLI\.,\.METRE\.\)",text)
    obj={k:(kind,v) for k,kind,v in re.findall(r'(?m)^#(\d+)=(IFC\w+)\((.*)\);',text)}
    def links(s):return re.findall(r'#(\d+)',s)
    def target(s,kind):
        key,=[k for k in links(s) if obj[k][0]==kind]
        return obj[key][1]
    def xyz(k):
        kind,s=obj[k]
        assert kind=='IFCCARTESIANPOINT'
        return tuple(float(v) for v in s.strip('()').split(','))
    properties=defaultdict(dict)
    for k,(kind,s) in obj.items():
        if kind!='IFCRELDEFINESBYPROPERTIES':continue
        entities=links(s)
        members=[v for v in entities if obj[v][0]=='IFCCABLECARRIERSEGMENT']
        if not members:continue
        pset=target(s,'IFCPROPERTYSET')
        for v in links(pset):
            if obj[v][0]!='IFCPROPERTYSINGLEVALUE':continue
            name,val=re.match(r"'(\w+)',\$,\w+\((.*?)\),",obj[v][1]).groups()
            for member in members:properties[member][name]=val.strip("'")
    runs=defaultdict(lambda:defaultdict(dict))
    for k,attrs in properties.items():
        tag=attrs['Reference']
        if tag not in tags or attrs['Status']!='NEW':continue
        s=obj[k][1]
        n,seg,diameter=re.search(r"'CND-"+re.escape(tag)+r"-(\d+)-(\d+)'.*?'([\d.]+)in'",s).groups()
        assert abs(float(diameter)*25.4-float(attrs['NominalDiameter']))<.001
        shape=target(s,'IFCPRODUCTDEFINITIONSHAPE')
        axis,=[obj[v][1] for v in links(shape) if "'Axis','Curve3D'" in obj[v][1]]
        line=target(axis,'IFCPOLYLINE')
        points=[xyz(v) for v in links(line)]
        length=sum(math.dist(a,b) for a,b in zip(points,points[1:]))/304.8
        assert length>0 and int(seg) not in runs[tag][int(n)]
        runs[tag][int(n)][int(seg)]=(length,float(diameter))
    out={}
    for tag,group in runs.items():
        lengths=[];diameters=set()
        for parts in group.values():
            assert set(parts)==set(range(1,len(parts)+1))
            lengths.append(sum(v[0] for v in parts.values()))
            diameters.update(v[1] for v in parts.values())
        if max(lengths)-min(lengths)>.01:raise ValueError(f'{tag} unequal parallel routes: {lengths}')
        d,=diameters
        out[tag]=(max(lengths),len(lengths),d)
    assert set(tags)==set(out)
    return out


def data(root):
    memo=pdf(root,'40_studies/FDB*Rev1.pdf')
    wires=pdf(root,'40_product_data/CDS*.pdf')
    ducts=pdf(root,'40_product_data/RDS*.pdf')
    std=pdf(root,'01_owner/IES*Rev4.pdf')
    fdb={}
    for tag,src,dst,volt,load,material in re.findall(
            r'(?m)^([A-Z\d-]+)\n([A-Z\d-]+|utility transformer\nsecondary)\n([A-Z\d-]+)\n(480|208)\n(\d+)\n(PVC Schedule 40|rigid metal conduit|electrical metallic)',memo):
        fdb[tag]=dict(src=src.replace('\n',' '),dst=dst,volt=int(volt),load=int(load),
                      material={'PVC Schedule 40':'PVC','rigid metal conduit':'RMC','electrical metallic':'EMT'}[material])
    cable={}
    for s,r,x,area,a,ocpd in re.findall(r'(?m)^(\d+(?:/0)?)\n([\d.]+)\n([\d.]+)\n([\d.]+)\n(\d+)\n(\d+)$',wires):
        cable[s]=dict(z=complex(float(r),float(x)),area=float(area),amp=int(a),ocpd=int(ocpd))
    sizes=list(cable)
    for j,s in enumerate(sizes):
        egc=sizes[j-1] if j>=sizes.index('250') else s
        cable[s].update(egc=egc,filled=4*cable[s]['area']+cable[egc]['area'])
    interior=defaultdict(dict)
    for values in re.findall(r'(?m)^([\d.]+)\n(0\.\d+|[1-9]\d*\.\d+)\n([\d.]+|not made)\n([\d.]+|not made)$',ducts):
        for mat,val in zip(('EMT','RMC','PVC'),values[1:]):
            if val!='not made':interior[mat][float(values[0])]=float(val)
    design_pf=float(re.search(r'design power factor is ([\d.]+) lagging',memo)[1])
    fill=float(re.search(r'exceed (\d+) percent',std)[1])
    allowance,branch,total,emergency=map(float,re.search(
        r'4\.7 Voltage drop.*?: (\d+) percent.*?, (\d+) percent.*?and (\d+) percent.*?system to (\d+) percent',
        ' '.join(std.split())).groups())
    assert len(fdb)==17 and len(cable)==18 and len(interior)==3
    dxf=ezdxf.readfile(unique(root,'30_drawings/E-601*RevC*.dxf')).modelspace()
    notes=[e.dxf.text for e in dxf if e.dxftype() in ('TEXT','MTEXT')]
    old={};motors={};buses={};life=set()
    for line in notes:
        header=re.match(r'^([A-Z\d-]+)\s+(?:PANELBOARD|SWITCHBOARD|AUTOMATIC TRANSFER SWITCH)$',line)
        if header:current=header[1]
        m=re.search(r'FEEDER ([\w-]+): (?:\((\d+)\) SETS )?4-#(\S+) CU',line)
        if m:old[m[1]]=(int(m[2] or 1),m[3])
        duty=re.search(r'TOTAL FLA ([\d.]+) A',line)
        if duty:motors[current]=float(duty[1])
        if 'ARTICLE 700' in line and line.startswith('EMERGENCY SYSTEM') and current.startswith('ATS-'):
            life.add(current)
        bus=re.match(r'(\d+)Y/\d+V 3PH 4W (\d+)A BUS(?: MAIN (\d+)A)?',line)
        if bus:buses[current]=(int(bus[1]),int(bus[2]),int(bus[3] or 0))
    assert len(life)==1 and len(buses)==11
    for tag,fd in fdb.items():
        if fd['src'] in life:life.add(fd['dst'])
        fd['limit']=emergency if fd['dst'] in life else allowance
    runs=geometry(unique(root,'50_bim/*RevC.ifc'),fdb)
    for tag,(length,count,d) in runs.items():
        fdb[tag].update(length=length,raceways=count,trade=d)
    return dict(fdb=fdb,cable=cable,interior=interior,pf=design_pf,fill=fill,allowance=allowance,
                branch=branch,total=total,emergency=emergency,old=old,motors=motors,buses=buses)


def evaluate(inp,tag,size,n,d):
    fd=inp['fdb'][tag]
    c=inp['cable'][size]
    pf=inp['pf']
    z=c['z']*fd['length']/1000/n
    vd=100*math.sqrt(3)*fd['load']*(z.real*pf+z.imag*math.sqrt(1-pf**2))/fd['volt']
    fill=100*c['filled']/inp['interior'][fd['material']][d]
    return dict(feeder=tag,route_length_ft=fd['length'],sets=n,size=size,raceway_in=d,vd_pct=vd,fill_pct=fill)


def issues(inp,design):
    fd=inp['fdb'][design['feeder']]
    c=inp['cable'][design['size']]
    n=design['sets']
    errors=[]
    if c['amp']*n<fd['load']:errors.append(f"{c['amp']*n} A < {fd['load']} A")
    if design['vd_pct']>fd['limit']:errors.append(f"drop {design['vd_pct']:.3f}% > {fd['limit']:g}%")
    if design['fill_pct']>inp['fill']:errors.append(f"fill {design['fill_pct']:.2f}% > {inp['fill']:g}%")
    if n>fd['raceways']:errors.append(f"{n} sets exceed {fd['raceways']} runs")
    return errors


def options(inp,tag):
    fd=inp['fdb'][tag]
    for d in sorted(inp['interior'][fd['material']]):
        if d<fd['trade']:continue
        feasible=[]
        for n in range(1,fd['raceways']+1):
            for size in inp['cable']:
                x=evaluate(inp,tag,size,n,d)
                if not issues(inp,x):feasible.append(x)
        if feasible:return feasible
    raise ValueError(f'No feasible design: {tag}')



def phase_schedule(circuits,voltage):
    """Keep 3-pole loads fixed. Enumerate small panels, bound larger ones by a feasible split."""
    base=[sum(a[4+j] for a in circuits if a[3]==3) for j in range(3)]
    single=sorted([(sum(a[4:7]),a[0]) for a in circuits if a[3]==1 and a[1]!='SPARE'],reverse=True)
    assignment=[]
    totals=base[:]
    for va,branch in single:
        phase=totals.index(min(totals))
        assignment.append(phase)
        totals[phase]+=va
    exact=len(single)<=12
    if exact:
        for trial in itertools.product(range(3),repeat=len(single)):
            current=base[:]
            for p,(va,_) in zip(trial,single):current[p]+=va
            if (max(current),-min(current))<(max(totals),-min(totals)):
                assignment=trial
                totals=current
    groups=[[] for _ in range(3)]
    for phase,(_,branch) in zip(assignment,single):groups[phase].append(branch)
    positions=' / '.join(name+' '+','.join(str(j) for j in sorted(group)) for name,group in zip('ABC',groups))
    return dict(phase_peak_a=max(totals)*math.sqrt(3)/voltage,phase_va=' / '.join(map(str,totals)),
                single_pole_reallocation=positions,phase_search='exhaustive' if exact else 'largest load first')


def select(inp,panels=None):
    """Honor FDB-01's three gates before secondary economic comparisons."""
    answer={}
    for tag,fd in inp['fdb'].items():
        opts=options(inp,tag)
        phase=(panels or {}).get(tag)
        if phase:
            opts=[x for x in opts if x['sets']*inp['cable'][x['size']]['amp']>=phase['phase_peak_a']]
        # Integral panel mains are downstream. If the catalog supports the full
        # main setting, choose it. Never enlarge an otherwise viable modeled run.
        main=inp['buses'].get(tag,(0,0,0))[2]
        def merit(x):
            n=x['sets'];c=inp['cable'][x['size']]
            cap=n*min(c['amp'],c['ocpd'])
            return (cap<main,cap<fd['load'],c['filled']*n,n,x['vd_pct'])
        best=min(opts,key=merit)
        if phase:best.update(phase)
        cable=inp['cable'][best['size']]
        cap=cable['amp']*best['sets']
        best.update(allowable_ampacity_a=cap,design_load_a=fd['load'],egc_size=cable['egc'],
                    material=fd['material'],limit_pct=fd['limit'],installed_raceway_in=fd['trade'])
        answer[tag]=best
    for tag,run in answer.items():
        parent=inp['fdb'][tag]['src']
        prev=answer.get(parent,{})
        paths=[prev.get('normal_path_pct',0)+run['vd_pct']]
        if 'alternate_path_pct' in prev:paths.append(prev['alternate_path_pct']+run['vd_pct'])
        elif tag.startswith("GEN-"):paths=[None,run['vd_pct']]
        else:
            backup=[r for k,r in answer.items() if inp['fdb'][k]['src']=='GEN-1' and inp['fdb'][k]['dst']==tag]
            if backup:paths.append(backup[0]['vd_pct'])
        if paths[0] is not None:run['normal_path_pct']=paths[0]
        if len(paths)>1:run['alternate_path_pct']=paths[1]
        worst=max(v for v in paths if v is not None)
        if worst>=inp['total']:raise ValueError(f'No branch budget at {tag}')
        run['remaining_branch_pct']=min(inp['branch'],inp['total']-worst)
    return answer


def z_rx(magnitude,xr):
    return magnitude*complex(1,xr)/math.hypot(1,xr)


def source_data(root):
    letter=' '.join(pdf(root,'40_studies/UP-*Rev2.pdf').split())
    basis=' '.join(pdf(root,'40_studies/SCB*Rev1.pdf').split())
    mva,xr=map(float,re.search(r'([\d.]+) MVA, X/R = ([\d.]+)',letter).groups())
    kva,sec=map(float,re.search(r'([\d.]+) kVA, (\d+)Y/',letter).groups())
    pct,tx_xr=map(float,re.search(r'Z = ([\d.]+) %, X/R = ([\d.]+)',letter).groups())
    primary=float(re.search(r'Primary voltage ([\d.]+) kV',letter)[1])*1000
    # Refer both source elements to transformer secondary before cable terms.
    utility=z_rx(primary**2/(mva*1e6),xr)*(sec/primary)**2
    service=z_rx(pct/100*sec**2/(kva*1e3),tx_xr)
    dry={k:tuple(map(float,(a,b,c))) for k,a,b,c in re.findall(
        r'(T-\w+) ([\d.]+) ([\d.]+) ([\d.]+)',basis.rsplit('Table 1',1)[-1].split('Table 2')[0])}
    ladder={int(v):[int(r) for r in values.split(', ')]
            for v,values in re.findall(r'(\d+) V equipment ([\d, ]+)',basis)}
    factor=int(re.search(r'Add (\d+) times the full-load amperes',basis)[1])
    assert len(dry)==4 and sorted(ladder)==[208,480]
    return dict(primary=primary,mva=mva,xr=xr,kva=kva,sec=sec,pct=pct,tx_xr=tx_xr,
                utility=utility,service=service,dry=dry,ladder=ladder,factor=factor)


def short(inp,chosen,source,motors=None):
    """Compute line-side impedance and propagate each motor only to its ancestors."""
    motors=inp['motors'] if motors is None else motors
    z={}
    additional=defaultdict(float)
    for node,amperes in motors.items():
        while node in inp['fdb']:
            fd=inp['fdb'][node]
            if fd['volt']!=480:break
            additional[node]+=amperes*source['factor']/1000
            node=fd['src']
    buses=[]
    for tag,fd in inp['fdb'].items():
        v=fd['volt'];parent=fd['src']
        if parent=='GEN-1':continue
        if parent=='utility transformer secondary':
            upstream=source['utility']+source['service']
        else:
            upstream=z[parent]*(v/inp['fdb'][parent]['volt'])**2
            if parent in source['dry']:
                kva,pct,xr=source['dry'][parent]
                upstream+=z_rx(pct/100*v**2/(kva*1000),xr)
        row=chosen[tag]
        impedance=inp['cable'][row['size']]['z']*row['route_length_ft']/1000/row['sets']
        z[tag]=upstream+impedance
        if tag not in inp['buses']:continue
        symmetrical=v/math.sqrt(3)/abs(z[tag])/1000
        total=symmetrical+additional[tag]
        rating=next(x for x in source['ladder'][v] if x>=max(total,14 if v==480 else 10))
        buses.append(dict(bus=tag,voltage_v=v,available_fault_ka=total,specified_rating_ka=rating,
                          source_ka=symmetrical,motor_ka=additional[tag],r_ohm=z[tag].real,x_ohm=z[tag].imag))
    assert {v['bus'] for v in buses}==set(inp['buses'])
    return buses



def rating(x):
    return f"{x} kcmil" if x.isnumeric() and int(x)>=250 else f"No. {x} AWG"


def reserve(root,inp,chosen,findings,register):
    """Count empty pole spaces separately from unassigned installed breakers."""
    pages=pdf(root,'10_criteria/UFC_3-520*C1.pdf')
    spare=tuple(float(x)/100 for x in re.search(
        r'([\d.]+)% empty space and ([\d.]+)% spare capacity',' '.join(pages.split())).groups())
    book=openpyxl.load_workbook(unique(root,'30_drawings/E-701*RevC.xlsx'),data_only=True,read_only=True)
    summary=[]
    for panel in book:
        tag=panel.title
        rows=list(panel.values)
        bus=rows[0][5]
        fd=inp['fdb'][tag]
        assert bus==inp['buses'][tag][1] and fd['load']==rows[1][1]
        circuits=[a for a in rows[3:] if type(a[0])==int]
        empty=sum(a[1]=='SPACE' for a in circuits)
        spare_cb=sum(a[1]=='SPARE' for a in circuits)
        installed=sum(int(a[3]) for a in circuits if a[1]!='SPACE')
        need=math.ceil(installed*spare[0]/(1-spare[0])-1e-9)
        count=max(need,empty)
        stubs=math.ceil((spare_cb+count)/3)
        if need>empty:
            findings.append(dict(document="E-701 Rev C",location=tag+" pole schedule",
                defect=f"{empty} empty of {installed+empty} pole positions ({100*empty/(installed+empty):.2f}%) below 15%. {spare_cb} spare breakers are occupied positions.",
                correction=f"Provide at least {count} empty positions with {installed} occupied poles. Provide {stubs} spare 3/4-inch conduits minimum and recalculate on final pole count. UFC 3-520-01 §3-2.1."))
        spare_amps=100*(bus-fd['load'])/bus
        if spare_amps<100*spare[1]:
            floor=math.ceil(fd['load']/(1-spare[1]))
            findings.append(dict(document='E-601 and E-701 Rev C',location=tag+' bus',
                defect=f"{bus} A bus with {fd['load']} A connected leaves {spare_amps:.2f}% spare ampacity, below 15%.",
                correction=f"Provide a bus of at least {floor} A, e.g. 250 A. Retain the separately protected feeder based on FDB-01."))
            register.append(dict(document='UFC 3-520-01 Change 1',clause='3-2.1 and E-701 Rev C '+tag,
                requirement=tag+' bus spare capacity after connected load',
                value=f"{fd['load']} A / 0.85, minimum {floor} A bus",applies_to=DIST))
        # Nominal L-N check is a coordination flag, not a new Table 1 load.
        ln=float(rows[0][3].split('/')[1].rstrip('V'))
        maxima=[sum(r[j] or 0 for r in circuits)/ln for j in range(4,7)]
        assert all(abs(am*ln-va)<.5 for am,va in zip(maxima,rows[-1][4:7]))
        max_amps=min(chosen[tag]['allowable_ampacity_a'],bus,inp['buses'][tag][2] or bus)
        minimum=min(x['sets']*inp['cable'][x['size']]['amp'] for x in options(inp,tag))
        screen=min(max_amps,minimum)
        if max(maxima)>screen:
            p=chosen[tag]
            proposed=f"Single-pole redistribution in Feeders gives {p['phase_va']} VA, peak {p['phase_peak_a']:.2f} A. Use {rating(p['size'])}, {p['allowable_ampacity_a']} A aggregate. Keep FDB-01 design load {fd['load']} A for drop."
            if p['phase_search']=='exhaustive':
                proposed+=f" All {3**sum(r[3]==1 and r[1]!='SPARE' for r in circuits)} phase assignments checked."
            limit=inp['cable'][p['size']]['ocpd']*p['sets']
            if p['phase_peak_a']>limit:
                cap=math.floor(limit*fd['volt']/math.sqrt(3))
                proposed+=f" Branch moves alone exceed {limit} A. Reallocate individual end loads within the same system, limit each phase to {cap} VA and verify before installation."
            findings.append(dict(document='E-701 Rev C',location=tag+' phase totals',
                defect=f"Scheduled phase VA at {ln:g} V give {maxima[0]:.1f} / {maxima[1]:.1f} / {maxima[2]:.1f} A before balancing, exceeding the {screen} A minimum-feeder screen.",
                correction=proposed))
        for circuit in circuits:
            if circuit[2] and max(circuit[4:7])/ln>circuit[2]:
                findings.append(dict(document='E-701 Rev C',location=f'{tag} circuit {circuit[0]}',
                    defect=f"{max(circuit[4:7])} VA on one phase implies {max(circuit[4:7])/ln:.1f} A at {ln:g} V vs {circuit[2]} A scheduled.",
                    correction="Confirm utilization voltage, pole count and nameplate. Redistribute load and coordinate branch wiring and protection before issue. Do not simply increase trip rating."))
        summary.append(f"{tag} {count}/{stubs}")
    book.close()
    return summary


def report_inputs(root,inp,chosen,source,buses):
    refs=ref.references(root)
    findings=[]
    def issue(doc,where,bad,fix):
        findings.append(dict(document=doc,location=where,defect=bad,correction=fix))
    for tag,run in chosen.items():
        fd=inp['fdb'][tag]
        if run['raceway_in']>fd['trade']:
            old=evaluate(inp,tag,run['size'],run['sets'],fd['trade'])
            issue(f'{refs.equipment}',tag+' raceway',
                  f"No compliant CDS-7 selection in {fd['trade']:g} in {fd['material']}. {rating(run['size'])} fills {old['fill_pct']:.2f}% vs {inp['fill']:g}% maximum.",
                  f"Increase {tag} to {run['raceway_in']:g} in {fd['material']}, the smallest feasible size per FDB-01 §6. New fill {run['fill_pct']:.2f}%. Notify the Contracting Officer before installation.")
        if tag in inp['old']:
            n,size=inp['old'][tag]
            draft=evaluate(inp,tag,size,n,fd['trade'])
            fail=issues(inp,draft)
            if fail:
                issue('E-601 Rev C',tag+' feeder, General Note 3',
                    f"35% selection {n} x {rating(size)}. "+', '.join(fail)+'.',
                    f"Use {run['sets']} set(s) of {rating(run['size'])} copper, {run['allowable_ampacity_a']} A aggregate, in {run['raceway_in']:g} in {fd['material']}. Coordinate upstream protection at {inp['cable'][run['size']]['ocpd']} A per set maximum.")
    msb=next(x for x in buses if x['bus']=='MSB')
    issue('SCB-01 Rev 1','Table 2, utility-fed buses',
          f'Preliminary totals, including 15.6 kA at MSB, use superseded {refs.retired} data.',
          f"DD-03 retains the method only. Use {refs.active}, {source['kva']:g} kVA at {source['pct']:g}%, and revised feeder impedances. MSB {msb['available_fault_ka']:.3f} kA requires {msb['specified_rating_ka']} kA.")
    w=openpyxl.load_workbook(unique(root,'40_studies/M-601*.xlsx'),read_only=True,data_only=True)
    grouped=defaultdict(float)
    for r in list(w.active.values)[1:]:
        if r[8] and r[12]:grouped[r[12]]+=float(r[8])
    w.close()
    for bus,fla in inp['motors'].items():
        parent=inp['fdb'][bus]['src']
        if not grouped[parent] or abs(grouped[parent]-fla)<.01:continue
        changed={**inp['motors'],bus:grouped[parent]}
        sensitivity=short(inp,chosen,source,changed)
        shifts=[x['bus'] for x,y in zip(buses,sensitivity) if x['specified_rating_ka']!=y['specified_rating_ka']]
        issue("E-601 Rev C / M-601",bus+" motor contribution",
              f"One-line shows {fla:g} A total. M-601 motors on {parent} sum to {grouped[parent]:g} A. The schedules are inconsistent.",
              f"Use E-601 connected-bus FLA for SCB-01. Verify nameplates and simultaneous duty before settings. At the M-601 sum MSB duty is {sensitivity[0]['available_fault_ka']:.3f} kA. "+
              ("Review ratings at "+", ".join(shifts)+"." if shifts else "No rating step changes."))
    return findings



def build(root):
    refs=ref.references(root)
    inp=data(root)
    w=openpyxl.load_workbook(unique(root,'30_drawings/E-701*RevC.xlsx'),read_only=True,data_only=True)
    panels={sh.title:phase_schedule([r for r in sh.values if type(r[0])==int],inp['fdb'][sh.title]['volt']) for sh in w}
    w.close()
    chosen=select(inp,panels)
    src=source_data(root)
    rows=short(inp,chosen,src)
    findings=report_inputs(root,inp,chosen,src,rows)
    register=[]
    allsecs=', '.join([STUDY,DIST,SWBD,TRANSFER])
    def reg(doc,clause,req,val,where=DIST):
        register.append(dict(document=doc,clause=clause,requirement=req,value=val,applies_to=where))
    counts=reserve(root,inp,chosen,findings,register)
    reg(f'{refs.sow}','1.3 and 1.3.1','Use routed IFC axes, including vertical legs, for each one-way run.',
        f'{refs.equipment}, mm / 304.8 for ft, six 4 in concrete-encased PVC service ducts',DIST+', '+SWBD)
    reg(refs.opr,'5.1','Feeder and branch conductor material','Copper throughout',DIST+', '+SWBD)
    for clause,what,value in [
        ('1.5','Obtain lengths and trade sizes from the contract model and report conflicts.',f'{refs.drawing}, notify Contracting Officer'),
        ('4.1–4.2','Copper wire insulation','XHHW-2 feeders, THHN/THWN-2 branches'),
        ('4.3','Phase colors in A/B/C and neutral order','480Y brown/orange/yellow/gray, 208Y black/red/blue/white'),
        ('4.4–4.5','Conduit by location, no MC, AC, ENT, LFNC or surface nonmetallic raceway.','EMT concealed, RMC outdoors or exposed below 8 ft in equipment rooms, underground PVC Schedule 40, LFMC vibration connections ≤6 ft'),
        ('4.6','Each set occupies its own raceway. Count four phase-size wires plus EGC.','40% max fill. EGC same below 250 kcmil, one CDS-7 size down at or above 250 kcmil'),
        ('4.7','Limit each Article 700 source and downstream feeder, including both sides of the transformer.','2% ATS-L, GEN-ATSL, T-E1 and LE1. Article 702 and service 3%')]:
        reg('IES-26 Rev 4',clause,what,value)
    reg('UFC 3-501-01 (2024)','3-2.7.1','Feeder/service, branch, cumulative voltage drop limits','3%, 3%, 5% from Government ownership')
    reg('FDB-01 Rev 1','Table 1 and §§2–3','Use individual feeder design current, one-way length and AC impedance.','Three phase, 0.9 lagging, parallel paths divide impedance')
    reg('E-701 Rev C','Phase columns A, B and C','Check redistributed single-pole loads with three-pole loads fixed alongside the balanced FDB-01 sizing.','Compare phase VA at nominal line voltage divided by square root of three. Reconcile branch protection before release.')
    reg('FDB-01 Rev 1','§§4–6','Check simultaneous ampacity, drop and fill at installed size.','CDS-7 column 5 at 75 C, RDS-1 areas. Report smallest viable same-material replacement')
    reg('CDS-7','Columns 2–5','Use insulated wire area and copper impedance.','AC ohm per 1000 ft at 75 C, overall square inches, 75 C ampacity',DIST+', '+STUDY)
    reg('RDS-1','Trade size table','Use interior areas by material, not an area calculated from trade diameter.','EMT / RMC / PVC Schedule 40')
    reg(f'{refs.active}','Service data table','Utility source and transformer inputs',
        f"{src['primary']/1000:g} kV, {src['mva']:g} MVA, X/R {src['xr']:g}. {src['kva']:g} kVA, {src['sec']:g} V, Z {src['pct']:g}%, X/R {src['tx_xr']:g}",allsecs)
    reg('DD-03','1–2','Recalculate ratings with current utility and actual cable data.','SCB-01 Rev 1 method only, Table 2 superseded',allsecs)
    reg('SCB-01 Rev 1','§2 and Table 1','Bolted 3-phase fault, complex impedances referred to each bus.','1.0 pu prefault, squared voltage ratio, cable Z divided by sets',allsecs)
    reg('SCB-01 Rev 1','§3','Select first standard rating at or above unrounded duty.',
        ' / '.join(f"{v} V: {', '.join(map(str,r))} kA" for v,r in src['ladder'].items()),allsecs)
    reg('SCB-01 Rev 1','§4 and E-601 Rev C','Add motor contribution at connected and upstream 480 V buses to utility duty.',
        f"{src['factor']} × FLA, "+', '.join(f'{b} {i:g} A' for b,i in inp['motors'].items())+'. No 208 V motor contribution.',allsecs)
    reg('UFC 3-520-01 Change 1','3-2','Full individual interrupting ratings. No series combinations.','14 kA at 480 V, 10 kA at 240 V and below, or higher as calculated',allsecs)
    reg('UFC 3-520-01 Change 1','3-2.1','Empty poles and spare ampacity are separate allowances.',
        '15% each. 3/4 in minimum spare conduit count = ceiling((spare breakers + empty poles)/3)',DIST+', '+SWBD)
    reg(f'{refs.sow}','3.4–3.5','Construction studies use as-built data on both sources, settings and labels.',
        'Registered professional engineer, 5 years power system study experience, seals studies. DOR review.',STUDY)
    reg('IES-26 Rev 4','9.2','Power study software and native deliverable.','SKM PowerTools native model files',STUDY)
    bytag={x['bus']:x for x in rows}
    for bus,r in bytag.items():
        sec=SWBD if bus=='MSB' else TRANSFER if bus.startswith('ATS-') else DIST
        reg('SCB-01 Rev 1','§§2–4, '+bus+' updated per DD-03',f"{bus} minimum at {r['voltage_v']} V",
            f"{r['source_ka']:.3f} + {r['motor_ka']:.3f} = {r['available_fault_ka']:.3f} kA. Specify {r['specified_rating_ka']} kA symmetrical",sec+', '+STUDY)
    panels=list(k for k in bytag if k!='MSB' and not k.startswith('ATS-'))
    clauses={k:[] for k in (DIST,SWBD,STUDY,TRANSFER)}
    sw=bytag['MSB']
    clauses[SWBD].append(f"Provide MSB with a short-circuit current rating of at least {sw['specified_rating_ka']} kA rms symmetrical at {sw['voltage_v']} V. The calculated normal-source duty at the main terminals is {sw['available_fault_ka']:.3f} kA including motor contribution. Fully rate each circuit breaker for the available current without relying on series combinations.")
    clauses[STUDY].extend([
        f"Use the {src['primary']/1000:g} kV source at {src['mva']:g} MVA three-phase short-circuit capacity and X/R of {src['xr']:g} given in {refs.active}. The utility transformer is {src['kva']:g} kVA, 480Y/277 V, with {src['pct']:g} percent impedance and X/R of {src['tx_xr']:g}. Verify the utility data before final settings.",
        "Model the utility transformer secondary through "+', '.join(bytag)+". Evaluate the normal and generator sources separately, including the transfer paths and the as-built conductor lengths and parallel sets. Identify equipment with inadequate interrupting or withstand ratings before energizing.",
        "For the normal-source check use three-phase bolted faults at 1.0 per unit prefault voltage. Refer complex impedances by the square of the voltage ratio and add four times connected motor full-load current at each 480 V bus and every upstream 480 V bus. Exclude 208 V motors from that contribution. Reconcile nameplate motor currents with the final mechanical schedule."
    ])
    for v in (480,208):
        ratings=', '.join(f"{k} {bytag[k]['specified_rating_ka']} kA" for k in panels if bytag[k]['voltage_v']==v)
        clauses[DIST].append(f"Provide minimum panelboard short-circuit current ratings at {v} V of {ratings}, rms symmetrical. Use fully rated breakers. Series ratings are prohibited.")
    clauses[DIST].append("Allow at least 15 percent empty pole space and 15 percent spare bus ampacity. Do not count a spare breaker as empty space. Provide one spare conduit of at least 3/4 inch for each group of three spare breakers and empty pole positions combined, rounding up. For flush-mounted panels, extend spare conduits above the ceiling and below raised floors where applicable.")
    clauses[DIST].append("Reserve the following minimum empty pole positions and spare conduits, stated in that order, for the scheduled breakers. "+', '.join(counts)+". Increase the quantities where necessary to retain the prescribed percentages and conduit ratio in the furnished equipment.")
    for k in panels:
        if inp['buses'][k][1]*.85<chosen[k]['design_load_a']:
            clauses[DIST].append(f"Size the {k} bus for the {chosen[k]['design_load_a']} A design load with at least 15 percent of bus ampacity remaining spare.")
    for k,run in chosen.items():
        if run['raceway_in']>run['installed_raceway_in']:
            clauses[DIST].append(f"Provide a {run['raceway_in']:g}-inch {run['material']} raceway for {k} with three {rating(run['size'])} copper phase conductors, one full-size neutral and one {rating(run['egc_size'])} copper equipment grounding conductor. Coordinate {inp['cable'][run['size']]['ocpd']} A feeder protection at the source. Report the coordination model discrepancy to the Contracting Officer before proceeding.")
    service=chosen['MSB']
    clauses[DIST].append(f"Install the underground secondary service in six concrete-encased 4-inch Schedule 40 PVC ducts. Provide {service['sets']} parallel sets of {rating(service['size'])} copper, each in a separate duct with a full-size neutral and a {rating(service['egc_size'])} copper equipment grounding conductor.")
    for bus,r in bytag.items():
        if bus.startswith('ATS-'):
            clauses[TRANSFER].append(f"Provide {bus} with a withstand and closing rating of at least {r['specified_rating_ka']} kA rms symmetrical at {r['voltage_v']} V with the specified upstream protective device. Verify the listed combination against the final study.")
    return dict(Feeders=list(chosen.values()),ShortCircuit=rows,Register=register,Findings=findings,clauses=clauses)



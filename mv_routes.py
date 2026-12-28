"""Participant-side schematic alignment and clipping calculations. Coordinates in site feet."""
import csv
import math
import re
from pathlib import Path
from collections import defaultdict

import ezdxf
import openpyxl


def bounds(pts):
    x,y=zip(*pts)
    return min(x),min(y),max(x),max(y)


def read_site(root):
    drawing=Path(root)/"20_drawings"
    model=ezdxf.readfile(next(drawing.glob("C-101*Rev4.dxf"))).modelspace()
    def rects(layer):
        return [bounds([tuple(map(float,p)) for p in e.get_points("xy")])
                for e in model.query("LWPOLYLINE") if e.dxf.layer==layer]
    trees=[]
    with next((drawing/"site").glob("*Survey.csv")).open() as f:
        tree_rows=list(csv.DictReader(f))
        for t in tree_rows:
            if t['status'].lower()=="retain":
                trees.append(tuple(float(t[a]) for a in ("x_ft","y_ft","dbh_in")))
    sue=defaultdict(list)
    with next((drawing/"survey").glob("*QLB.csv")).open() as f:
        for row in csv.DictReader(f):
            sue[row['utility_id']].append(tuple(float(row[k]) for k in
                ("x_ft","y_ft","outside_diameter_in","top_of_pipe_depth_in")))
    utilities=[]
    for vals in sue.values():
        assert len(set(v[2:] for v in vals))==1
        assert any(len(set(v[i] for v in vals))==1 for i in (0,1))
        utilities.append(vals[0][:2]+vals[-1])
    rail=[e for e in model.query("LINE") if e.dxf.layer=='RAIL' and e.dxf.start.y==e.dxf.end.y]
    x,y,X,Y=bounds([tuple(p)[:2] for e in rail for p in [e.dxf.start,e.dxf.end]])
    logs={}
    for file in sorted((Path(root)/"30_geotech/boring_logs").glob("B-*.csv")):
        with file.open() as f:
            data=list(csv.reader(f))
        attrs=dict(data[:data.index([])])
        p=tuple(float(attrs[k]) for k in ("x_ft","y_ft"))
        gw=attrs["groundwater_depth_ft"]
        logs[p]=dict(id=attrs["boring_id"],water=float(gw) if gw!="not encountered" else math.inf,
                     layers=[(float(r[0]),r[2],float(r[4] or 0)) for r in data[data.index([])+2:]])
    fuel=next(tuple(e.dxf.center)[:2] for e in model.query("CIRCLE") if e.dxf.layer=="FUELING")
    rooms={}
    w=openpyxl.load_workbook(next(drawing.glob("A-501*.xlsx")),data_only=True,read_only=True)
    for row in w.active.values:
        if isinstance(row[1],(int,float)):
            rooms[row[0]]=(*row[1:5],*row[-2:])
    w.close()
    w=openpyxl.load_workbook(next(Path(root).glob("40_electrical_data/cable/*.xlsx")),
                             data_only=True,read_only=True)
    acsr={str(r[0]):float(r[5]) for r in w['ACSR'].values if r[0] and isinstance(r[5],(float,int))}
    w.close()
    return dict(paving=rects("PAVEMENT"),buildings=rects("BLDG"),trees=trees,utilities=utilities,
                utility_names=list(sue),channel=rects("CHANNEL")[1],banks=rects("CHANNEL")[0],
                rail=(x,y-12,X,Y+12),fuel=fuel,logs=logs,rooms=rooms,area=rects("AREA-CONGESTED"),
                tree_rows=tree_rows,notes=[e.dxf.text for e in model.query("TEXT")],acsr=acsr)


def clearance(p,rect):
    x,y=p
    a,b,c,d=rect[:4]
    return math.hypot(max(0,a-x,x-c),max(0,b-y,y-d))


def mh_ok(site,point):
    return (math.dist(point,site["fuel"])>=200
            and min(clearance(point,r) for r in site["paving"])>=50
            and min(clearance(point,r) for r in site["buildings"]+[site['channel'],site['rail']])>=8
            and min(math.dist(point,t[:2])-t[2] for t in site['trees'])>=8
            and min(clearance(point,u)-u[4]/24 for u in site["utilities"])>=8)


def at(a,b,t):
    return tuple(x+(y-x)*t for x,y in zip(a,b))


def nearest(logs,p):
    return min(logs,key=lambda a:math.dist(a,p))


def soil(log,depth):
    wet=depth>log['water']
    types=[('C' if s[:1] in 'GS' or strength<=0.5 else
            'B' if strength<1.5 or 'FILL' in s else 'A')
           for top,s,strength in log['layers'] if depth>top]
    return ('C' if wet else max(types)), ('Y' if wet else 'N')


def intervals(a,b,logs):
    """Intersect the run with each Voronoi cell via squared-distance halfplanes."""
    cuts={0.,1.}
    def ds(p,q):return (p[0]-q[0])**2+(p[1]-q[1])**2
    for i,p in enumerate(logs):
        for q in list(logs)[:i]:
            left=ds(a,p)-ds(a,q)
            right=ds(b,p)-ds(b,q)
            if left*right<0:
                cuts.add(left/(left-right))
    parts=[]
    for start,end in zip(sorted(cuts),sorted(cuts)[1:]):
        cell=nearest(logs,at(a,b,(start+end)/2))
        if parts and parts[-1][0]==cell: parts[-1][2]=end
        else: parts.append([cell,start,end])
    return parts


def segment(a,b,method,cover=None,reinforced=False):
    return dict(points=[list(a),list(b)],method=method,length_ft=math.dist(a,b),cover_in=cover,
                reinforced='Y' if reinforced else 'N',shared_with='',soil_type='',
                protective_system='none',slope_h_per_v=0,dewatering='N')


def align(row,terms,site,alt):
    """Set design stations relative to entry zones and the surveyed obstacles."""
    item=row['item']
    a=tuple(terms[row['a']][0])
    finish=terms[row['b']]
    b=tuple(finish[0])
    _,road,lot,yard,_=site['paving']
    left,right=road[0]-8,road[2]+8
    logs=site['logs']
    segs=[]
    cursor=a
    def step(dest,method='CE',cover=18,reinforced=False):
        nonlocal cursor
        if math.dist(cursor,dest)<1e-6:return
        if method=='CE':
            method={'UEDB':'UE','DBC':'DB','HDD':'HDD'}.get(alt,'CE') if not (alt=='HDD' and item=='C03') else 'CE'
            if method=='HDD':cover=120
            if method=='DB':cover=max(cover,36)
        if method in ('CE','UE','DB'):
            for cell,s,t in intervals(cursor,dest,logs):
                log=logs[cell]
                x=at(cursor,dest,s)
                y=at(cursor,dest,t)
                # Keep the bank below the shallow granular interface in the wet pocket.
                depth=max(cover,24) if log['water']<math.inf else cover
                seg=segment(x,y,method,depth,reinforced and method=='CE')
                seg['boring']=log['id']
                trench=(depth+({'CE':23,'UE':17,'DB':4}[method])+3)/12
                seg['soil_type'],seg['dewatering']=soil(log,trench)
                if trench>=5:seg['protective_system']='box'
                segs.append(seg)
        else:
            seg=segment(cursor,dest,method,cover)
            if method in ('HDD','JB','JS'):
                log=logs[nearest(logs,at(cursor,dest,.5))]
                seg['soil_type'],seg['dewatering']=soil(log,(cover+8)/12)
            segs.append(seg)
        cursor=dest
    def cross(y):
        step((left,y))
        water=site['utilities'][site['utility_names'].index('W-12')]
        step((right,y),'HDD',max(48,math.ceil(water[5]+water[4]+12)))
    if item=='C05':
        # Oblique departure crosses the 2-h wall inside COR-1.
        mr=site['rooms']['MR-2']
        turn=(mr[0]+20,mr[3]-5)
        step(turn,alt,None)
        step(b,alt,None)
    elif alt=='OH':
        span=210
        if item=='C06':
            start=(a[0]+70,site['area'][0][1]-10)
            stop=(b[0]-58,b[1]+30)
            wire=next(label for label,amp in site['acsr'].items() if amp>=row['phase_pickup_a'])
            span={'1/0':300,'3/0':280,'336.4':250,'477':220}[wire]
        else:
            # Hypothetical constructibility pricing only for prohibited corridors.
            if item=='C03':start=(a[0]+35,a[1]+45);stop=(b[0],b[1]-45)
            elif item=='C07':start=(a[0]+35,a[1]+75);stop=(b[0]-55,b[1]-55)
            else:start=(a[0]+60,a[1]);stop=(b[0]-75,b[1]-60 if item=='C02' else b[1])
        step(start)
        n=math.ceil(math.dist(start,stop)/span)
        for i in range(1,n+1):
            step(at(start,stop,i/n),'OH',None)
        step(b)
    elif item=='C01':
        y=b[1]+20
        step((left-60,y))
        cross(y)
        step((b[0],y))
    elif item=='C02':
        y=b[1]-35
        step((560,458))
        step((590,440))
        step((630,416),cover=60)
        step((left-60,y))
        cross(y)
        step((b[0],y))
        step(b)
    elif item=='C03':
        # At 45 degrees, 6 ft station offsets give 8.49 ft beyond pavement.
        start=(lot[0]-6,lot[1]-6)
        end=(start[0]+lot[3]+6-start[1],lot[3]+6)
        step(start)
        if alt=='HDD':step(end,'HDD',54)
        else:step(end,cover=24,reinforced=True)
        x=end[0]+20
        step((x,end[1]+20),cover=54)
        step((x,b[1]),cover=54)
    elif item=='C04':
        y=a[1]
        step((yard[2]+6,y),cover=24,reinforced=True)
        cross(y)
        step((1090,y))
        step((site['channel'][0]-45,b[1]))
        step((site['channel'][0]-5,b[1]))
        step((site['channel'][2]+5,b[1]),'HDD',120)
        step(b)
    elif item=='C06':
        step((a[0]+55,265))
        cross(210)
        step(b)
    elif item=='C07':
        x=terms[row['a']][1][0]-5
        cursor=(x,a[1])
        y0,y1=site['rail'][1],site['rail'][3]
        step((x,math.floor(y0)))
        step((x,math.ceil(y1)),'JB' if y1-y0<=50 else 'JS',48)
        y=site['buildings'][3][1]-9
        step((x,y))
        cross(y)
        step((b[0],y))
        step(b)
    else:raise ValueError(item)
    return segs



def admissibility(item,method,site):
    if method=='CEDB':
        return 'Y','PCSFA-IEDS Rev 3 §§4.2–4.5, 4.8; UFC 3-550-01 §3-11.2.1. Encased primary with prescribed crossings.'
    if method in ('UEDB','DBC'):
        return 'N','PCSFA-IEDS Rev 3 §4.2; UFC 3-550-01 §§3-11.2.1, 3-11.3.1. Primary requires encasement.'
    if method=='HDD':
        rule='PCSFA-IEDS Rev 3 §§4.3, 4.7; UFC 3-550-01 §3-11.4.1; RFP Amd 0002 §1.4.'
        if item=='C03':
            return 'Y',rule+' P-1 operating parking lot crossed by bore for most of alignment. CE ends.'
        return 'N',rule+' Approved crossings only. General route by bore excluded.'
    if method=='OH':
        rule='PCSFA-IEDS Rev 3 §§4.1, 4.9; C-101 Rev 4 industrial boundary.'
        if item=='C06':
            return 'Y',rule+' South of restricted area after underground lead.'
        return 'N',rule+' Industrial or crane restrictions prevent predominant direct aerial alignment.'
    if method=='EMT':
        return 'N','UFGS 26 20 00 §3.1.6.7, PCSFA-IEDS Rev 3 §1.3. Over 600 V conduit restricted to RMC or IMC.'
    if method=='TRAY-EN':
        spaces='/'.join(str(site['rooms'][x][4]) for x in ('COR-1D','MR-2'))
        return 'N',f'PCSFA-IEDS Rev 3 §5.1 and A-501 Rev 1. Below IT-1, COR-1D/MR-2 offer {spaces} in vs 18 required.'
    if method=='TRAY-LD':
        return 'N','UFC 3-520-01 Table 3-1 Art 328. Indoor MV requires raceway or fully enclosed tray.'
    if method=='RMC':
        return 'Y','UFC 3-520-01 Table 3-1 Arts 328/344; UFGS 26 20 00 §3.1.6.7. Rigid metal, 6 in per PCSFA-IEDS §5.1.'
    raise ValueError(method)


def register(site):
    std='PCSFA-IEDS Rev 3'
    ufc='UFC 3-550-01 Change 3'
    rules=[
        ('RFP 01 11 00 Amd 0002','1.3–1.5','Evaluate all types by predominant length. Compare permitted TPC.','Zone entries perpendicular; pad centers per C-101','All'),
        (std,'1.3','Use stricter criteria, survey over drawings and logs over summaries.','SUE / arborist / boring logs','Site'),
        (std,'4.1, 4.9','Overhead excluded from industrial and W-3 crane areas. Underground leads at equipment.','Poles ≥25 ft from buildings and ≥6 ft from roads','C06'),
        (std,'4.9','Span caps by 1/0, 3/0, 336.4 and 477 ACSR. Class 3 wood poles.','300 / 280 / 250 / 220 ft; height 45 ft or 50 ft each side of road','C06'),
        (std,'4.2','Primary ductbanks concrete-encased.','No UE or DB','Site'),
        (std,'4.3','No open cut on existing roads or DC-1. Reinforce paved cuts through P-1 or yard.','5 ft extension; bore overrun ≤50 ft per bank','Site'),
        (std,'4.4','Separate A/B feeder banks and structures.','20 ft outside 50 ft terminal exceptions','C01 C02 C03 C06'),
        (std,'4.5','Active rail jack RGS for ≤50 ft between 12 ft rail offsets, sleeve longer crossings.','50 in below rail head = 42 in below grade','C07'),
        (std,'4.7','HDPE SDR 11. End transition exception within 10 ft.','48 in paved / 120 in other','Site HDD'),
        (std,'4.8','EB-20 PVC in concrete with bare 4/0 copper per bank.','5 in min; 3 in spacing and concrete','Site CE'),
        (std,'4.10','Field long sweeps require available tangents. No MH in pavement.','25 ft radius; 6×8×7 ft MH','Site'),
        (std,'4.12','Nearest boring, least stable layer. Dewater below water table.','5 ft excavation triggers shield or slope; MH 8 ft','Site'),
        (std,'4.13','Parallel edge separation and crossing clearance.','5 ft horizontal / 12 in vertical','Site'),
        (std,'4.14','Retained arborist trees protected from excavation.','1 ft radius per DBH inch','Site'),
        (std,'5.1','SCIF offset and available vertical space.','10 ft / 6 in conduit / 18 in tray','C05'),
        (std,'5.2–5.3','Firestop every rated penetration. Support and seismically brace.','10 ft RMC supports; 40/80 ft braces; 270° max','C05'),
        (ufc,'3-11.2.2','At least one third of bank empty.','≥1 spare. 3 in clear. 18/24 in min depth','Site'),
        (ufc,'3-11.4.1, Appendix B-1.1','HDD restricted to approved crossings.','5 in HDPE min; 30% fill max','Site HDD'),
        (ufc,'3-11.5.5','Air Force MH setbacks from paving / hydrant lateral control pit / fueling.','50 / 50 / 200 ft','Site MH'),
        (ufc,'3-11.6','With pulling calculation, limit MH spacing and terminal lead.','600 ft max; 200 ft at pad or riser','Site MH'),
        ('UFGS 33 71 02','3.7.9','Minimum earth cover to top of concrete.','18 in normal / 24 in paved','Site CE'),
        ('29 CFR 1926 Subpart P','§1926.652; Appendices A and B','Granular or submerged soils C. Use trench shield for deep trenches.','B 1:1, C 1.5:1 if sloped','Site'),
        ('UFC 3-520-01 (2025)','Table 3-1, Arts 328 and 344','Interior MV in raceway or fully enclosed tray.','RMC allowed','C05'),
        ('UFGS 26 20 00','3.1.6.7','Conduit for >600 V circuits.','RMC or IMC only','C05'),
    ]
    return [dict(document=d,clause=c,requirement=r,value=v,applies_to=a) for d,c,r,v,a in rules]


def findings(site):
    results=[]
    def add(d,l,x,y):
        results.append(dict(document=d,location=l,defect=x,correction=y))
    for name,u in zip(site['utility_names'],site['utilities']):
        for note in site['notes']:
            if '('+name+')' in note:
                m=re.search(r'APPROX (\d+) IN',note)
                if m and float(m[1])!=u[5]:
                    add('C-101 Rev 4',name,
                        f'Record top depth {m[1]} in vs SUE-24-0117 {u[5]:g} in.',
                        f'Use surveyed {u[5]:g} in, OD {u[4]:g} in, undercross with 12 in clearance.')
                    break
    for t in site['tree_rows']:
        if t['status']=='retain' and not any(t['tree_id'] in note for note in site['notes']):
            add('C-101 Rev 4',t['tree_id'],
                f"Missing tree at {t['x_ft']},{t['y_ft']} on C-101. TS-24-0117 retains it.",
                f"Protect {t['dbh_in']} ft radius per IEDS 4.14.")
    for log in site['logs'].values():
        if soil(log,8)[0]=='C':
            top,material,_=next(a for a in log['layers'] if a[1][0] in 'SG')
            add('GEO-24-0117',f"Table 2, {log['id']}",
                f"Summary B conflicts with logged {material} from {top:g} ft, water {log['water']:g} ft.",
                f"Class C for cuts entering {material}. Dewater below {log['water']:g} ft per IEDS 4.12.")
    return results


def build(root,inputs):
    site=read_site(root)
    routes={}
    for row in inputs['rows']:
        item=row['item']
        cases=routes[item]={}
        for alt in row['to_price']:
            segs=align(row,inputs['terminals'],site,alt)
            adm,clause=admissibility(item,alt,site)
            cases[alt]=dict(admissible=adm,governing_clause=clause,segments=segs,
                            length_ft=sum(s['length_ft'] for s in segs))
    return dict(routes=routes,site=site,register=register(site),findings=findings(site))


"""Two-pass roof calculation and delivery. The model ranks complete options. Never evaluate a supplied expression."""
from pathlib import Path
import os,sys,json,re,math,hashlib,io,zipfile
import numpy as np
import openpyxl,ezdxf
from openpyxl.styles import PatternFill,Font,Alignment
from openpyxl.utils import get_column_letter
from shapely.geometry import box
from shapely.ops import unary_union
from measure_roof import plan
import opening_path
from roof_duty import add_sources,performance,reconcile,critical,price
from design_inputs import read_sources,Manual,one
from zones import optimize,demand_map,demands,assemble
HERE=Path(__file__).resolve().parent
def configure():
    tx=Manual('project/*admin/*Transmittal*.pdf')
    assert 'geometry of record' in tx.text
    p=plan(Path.cwd());d=reconcile(p,read_sources(p))
    top=optimize(p,d)
    alt=top.pop('alternative',None)
    attempts=top.pop('attempts');passed=top.pop('feasible')
    opts=[top]+([alt] if alt else [])
    snapshot=dict(plan=p,inputs=d,options=opts,attempts=attempts,passed=passed)
    with (HERE/'candidates.json').open('x') as f:json.dump(snapshot,f,allow_nan=False)
    print('OPTIONS '+json.dumps([dict(index=i,cost=q['cost'],worst_ratio=max(q['ratios'].values()),regions=len(q['regions']),penalty=q['penalty']) for i,q in enumerate(opts)]))
def sheet(book,key,rows):
    ws=book[key]
    headers=[c.value for c in ws[1]]
    assert rows and all(len(r)==len(headers) for r in rows)
    for i in range(2,ws.max_row+1):
        for cell in ws[i]:cell.value=None
    for i,row in enumerate(rows,2):
        for j,value in enumerate(row,1):
            if isinstance(value,(float,np.floating)):
                assert math.isfinite(value)
                value=round(float(value),6)
            ws.cell(i,j,value)
    ws.sheet_view.showGridLines=False;ws.freeze_panes='B2'
    ws.auto_filter.ref=f'A1:{get_column_letter(len(headers))}{len(rows)+1}'
    for j,t in enumerate(headers,1):
        width=max(len(t)+3,16,max(len(str(row[j-1]))+2 for row in rows))
        ws.column_dimensions[get_column_letter(j)].width=min(65,width)
    for i in range(1,len(rows)+2):
        ws.row_dimensions[i].height=44 if key=='Register' else 26
        for cell in ws[i]:
            cell.font=Font(name='Arial',size=10,bold=i==1,color='FFFFFF' if i==1 else '1A3B4C')
            cell.fill=PatternFill('solid',fgColor='133B50' if i==1 else ('DEF1EE' if not i%2 else 'F4F8F9'))
            cell.alignment=Alignment(vertical='center',wrap_text=True)
def recheck(p,d,choice):
    regions=np.array(choice['regions']);labels=choice['ids'];materials=choice['profiles']
    assert len(regions)==len(labels)<=14 and len(set(labels))<=12
    assert len(set(m['gage'] for m in materials))<=2
    assert len({(m['n'],m['connector'],m['ns']) for m in materials})<=3
    assert all(m['lead']<=d['max_lead'] for m in materials)
    union=unary_union([box(*r) for r in regions])
    assert math.isclose(union.area,p['net_sf']) and math.isclose(sum(box(*r).area for r in regions),p['net_sf'])
    assert union.equals(unary_union([box(*r) for r in p['rectangles']]))
    maps,wind,snow=demand_map(p,d)
    solve=assemble(p,d)
    dx,dy=p['pitch'];h=solve.panel_depth
    x,y=np.meshgrid(np.arange(0,p['width'],dx),np.arange(0,p['height'],dy))
    tile=np.full(x.shape,-1)
    for (a,b,c,e),k in zip(regions,labels):tile[(x>=a)&(x<c)&(y>=b)&(y<e)]=k
    assert np.count_nonzero(tile>=0)==p['deck_cells']
    panels=[]
    for a,b in solve.segments:
        parts=tile[round(b/dy):round((b+h)/dy),round(a/dx)]
        assert np.all(parts>=0)
        panels.append(parts.tolist())
    g=np.array([len(ids)/sum(1/materials[k]['G'] for k in ids) for ids in panels])
    cases,_,field=solve(g,details=True)
    for case in cases:
        for val in cases[case]:
            if val=='classification':assert cases[case][val]==choice['cases'][case][val]
            elif val=='pairs':
                pairs=cases[case][val]
                prior=choice['cases'][case][val]
                assert len(pairs)==len(prior)
                for q,r in zip(pairs,prior):
                    assert q.keys()==r.keys() and q['ecc']==r['ecc']
                    assert (q['ratio']>1)==(r['ratio']>1)
                    assert all(abs(q[k]-r[k])<1.e-9 for k in q)
            else:assert abs(cases[case][val]-choice['cases'][case][val])<1e-5
    detail=[]
    for i,m in enumerate(materials):
        mask=tile==i
        loads=demands(maps,wind,mask,m,p,d)
        where=[j for j,ids in enumerate(panels) if i in ids]
        force={s:max(v[j] for j in where) for s,v in field.items()}
        ratios={**{s:q/m['gravity'] for s,q in loads['loads'].items()},**{s:q/m['shear'] for s,q in force.items()},'S09':loads['up']/m['uplift']}
        for scenario,total in loads['loads'].items():
            net=total-d['collateral']-m['wt']
            length=dx*12
            delta=.0069*(net/12)*length**4/(d['deckE']*1000*m['I'])
            ratios[scenario]=max(ratios[scenario],delta*d['deflection']/length,.4*total*dx/m['bearing'])
        area=int(mask.sum())*dx*dy
        detail.append(dict(id=f'Z{i+1}',m=m,case=max(ratios,key=ratios.get),force=max(force.values()),area=area,loads=loads,ratios=ratios))
    return detail,snow,cases
def issued_load_rows(rows,p,d,main,lat):
    """Tie the numeric loads to the published tables, with no inference about erection loads."""
    source=Manual('project/*structural/*Structural*Roof*Rev*.pdf')
    lateral=Manual('project/*structural/*Lateral*.pdf')
    def demand(ok,why):
        if not ok:raise ValueError(why)
    def match(pattern):
        values,=re.findall(pattern,source.text)
        return values
    def append(clause,value,scope,doc=main):
        rows.append([doc,clause,value,scope])
    b=d['basis']
    items=source.grid(2,'Item')
    demand(items[0][1]=='Load (psf)' and items[2][0].startswith('Suspended'),'dead load units')
    cover,mep,total=[float(r[1])for r in items[1:4]]
    demand(cover==d['roofing'] and total==d['collateral'] and math.isclose(cover+mep,total),'dead load split')
    append('Section 3',f'Suspended services {mep:g} psf','Included once in gravity and excluded from uplift resistance')
    wt=lateral.grid(3,'Component')
    demand(wt[0][1]=='Weight (psf)' and wt[-1][0].startswith('Total') and len(wt)==7,'weight units')
    values=[float(r[1]) for r in wt[1:]]
    demand(values[:2]==[cover,mep] and math.isclose(sum(values[:-1]),values[-1]) and
           values[-1]==d['seismic_dead'],'diaphragm dead load sum')
    for row,amount,part in zip(wt[3:-1],values[2:-1],['Steel roof deck','Roof framing','Miscellaneous']):
        demand(row[0].startswith(part),'weight component changed')
        append('Table 5-2',f'{part} {amount:g} psf','Seismic weight contribution only',lat)
    limit,r1=map(float,match(r'At not exceeding ([\d.]+) sq ft, R1 = ([\d.]+)\. '))
    demand(d['cover']*p['pitch'][0]<=limit and r1==1,'live load reduction no longer justified')
    append('4.2',f'R1 = {r1:g} up to {limit:g} sq ft','Tributary area reduction factor')
    ft,inch=map(int,match(r'The parapet on this project is (\d+) ft-(\d+) in high on all four sides'))
    demand(0<=inch<12 and math.isclose(ft+inch/12,d['parapet'],abs_tol=0.0005),'parapet height vs model')
    append('5.4.6',f'Parapet height {ft+inch/12:g} ft','Windward drift above the roof on all sides')
    terrain,h=match(r'building is classified Exposure ([A-Z])\. The mean roof height is h = ([\d.]+) ft-0 in')
    demand(float(h)==d['site_height'] and source.grid(3,'Parameter')[2][2]==terrain,'exposure or height')
    append('6.1',f'Exposure {terrain} at mean roof height {h} ft','Velocity pressure reference elevation')
    inside=float(match(r'Enclosure classification - Enclosed building Internal pressure coefficient GCpi \+/- ([\d.]+) '))
    demand(inside>0,'internal pressure must be a positive magnitude')
    append('6.1',f'GCpi = +/- {inside:g}','Enclosed building, positive internal pressure governs uplift')
    table=source.grid(4,'Zone')
    demand(table[0][2:]==['GCp','GCp - GCpi','Net uplift qh(GCp - GCpi) (psf)'] and
           len(table)-1==len(d['net_gc'])==4,'pressure units or count')
    for line,coef,region in zip(table[1:],d['net_gc'],('corner','perimeter','interior zone 1','interior zone 1-prime')):
        label,description=line[:2]
        demand(description==region or description.startswith(region+' '),'pressure region order')
        external,net,pressure=map(float,line[2:])
        demand(math.isclose(external-inside,net) and net<0 and math.isclose(-net,coef)
               and abs(b['QH_PSF']*net-pressure)<=0.050001,'signed wind pressure does not reconcile')
        append('Table 6-2',f'GCp = {external:g}, tabulated uplift = {pressure:g} psf',
               label+' before dead load resistance, outward negative')
    span,maximum=map(float,match(r'Zone width\..*?giving a = ([\d.]+) ft and 2a = ([\d.]+) ft'))
    demand(span==b['A_ZONE_FT'] and math.isclose(2*span,maximum),'wind band width')
    append('6.2.1',f'2a = {maximum:g} ft','Inside limit of intermediate pressure band')
    cap=float(match(r'bare deck under the erection load is additionally limited to ([\d.]+) in\.'))
    demand(cap>0,'erection criterion missing')
    append('9.1',f'Bare deck deflection limit {cap:g} in','OPEN - erection loading unknown, no construction clearance')


def register(p,d,detail):
    b=d['basis'];w=d['wind'];ea=d['EA'];cc,lc=d['splices']
    main=one('project/*structural/*Structural*Roof*Rev*.pdf').stem.split('_')[0]+' Rev '+str(d['revision'])
    lat=one('project/*structural/*Lateral*.pdf').stem.split('_')[0]
    cat='NORDECK B-36 Roof Deck Design Manual'
    met=one('project/*site/*Snow*.pdf').stem.split('_')[0]
    rows=[]
    def include(ref,sec,v,applies):rows.append([ref,sec,str(v),applies])
    def rule(sec,v,a):include(main,sec,v,a)
    rule('Table 2-1',f"Is = {b['IS']:g}, Ie = {b['IE']:g}",'Snow and seismic importance')
    rule('Section 3',f"Roofing {d['roofing']:g} psf, collateral {d['collateral']:g} psf",'Dead load before deck weight')
    rule('4.2',f"Unreduced Lr = {b['LR_PSF']:g} psf",'Deck live load')
    include(met,'6',f"pg = {b['PG_PSF']:g} psf",'Site-specific snow load')
    rule('5.1',f"Ce = {b['CE']:g}, Ct = {b['CT']:g}, Is = {b['IS']:g}, pf = {b['PF_PSF']:.2f} psf",'Balanced snow')
    rule('5.2',f"Snow density {b['GAMMA_PCF']:.2f} pcf",'Drift conversion')
    rule('5.3',f"Balanced depth {b['PF_PSF']/b['GAMMA_PCF']:.3f} ft",'Clear height')
    rule('5.4.1','Minimum fetch 20 ft','Snow source')
    rule('5.4.2','Full drift width 4 hd, truncated width limited to 8 hc','Drift bands')
    rule('5.4.3','Windward multiplier 0.75','Windward drift')
    rule('5.4.5','Maximum across 4 directions','Snow envelope')
    rule('5.4.6','Continuous parapet forms a windward drift','All parapet runs')
    rule('5.5','Clear height above balanced snow greater than 2 ft','Obstructions')
    rule('6.1',f"V = {w['V']:g} mph, Kz = {w['Kz']:g}, Kd = {w['Kd']:g}, qh = {b['QH_PSF']:.2f} psf",'Velocity pressure')
    rule('6.2.1',f"a = {b['A_ZONE_FT']:g} ft",'Corner and edge band')
    rule('6.2.3','Resisting roofing and deck dead load factor 0.9','No suspended load credit')
    rule('7.1',f"SDS = {b['SDS']:g}, Ie = {b['IE']:g}, R = {b['R']:g}",'Diaphragm force')
    rule('7.2',f"Dead weight {d['seismic_dead']:g} psf, include {100*d['share']:g}% of balanced snow above {d['threshold']:g} psf",'Seismic weight')
    rule('7.3','Eccentricity 0.05 times transverse plan dimension','Both senses')
    rule('7.4',f"Collector amplification {d['omega']:g}",'Seismic collector')
    rule('9.1',f"Limit span / {d['deflection']:g}",'Live or snow deflection')
    rule('9.2',f"Limit {d['inplane_limit']:g} in",'Diaphragm deflection')
    rule('9.3',f"Flexible above {d['drift_factor']:g} times average storey drift",'Classification')
    rule('10.1',f"Shear factor {d['phid']:g}, tension factor {d['phit']:g}",'Factored design strengths')
    rule('10.2','At most 2 gages, 3 attachment patterns, 12 zones and 14 rectangles','Buildability')
    rule('10.3',f"Maximum sidelap spacing {d['spacing']:g} in",'Connector spacing')
    rule('10.4',f"Minimum 36/{d['mins'][0]} support pattern, {d['mins'][1]} sidelap connectors per span",'Boundary and opening zones')
    rule('10.6',f"Minimum bearing {d['bearing_min']:g} in",'Deck supports')
    include(lat,'Table 4-1',f"X {b['WIND_X_KIP']:g} kip, Y {b['WIND_Y_KIP']:g} kip",'Roof wind resultants')
    include(lat,'4.3','75% wind with eccentricity 0.15 times transverse dimension','Torsional wind')
    include(lat,'6.2.1',f"Chord {cc:g} kip, collector {lc:g} kip",'Splice capacities')
    include(lat,'Table 6-2',f"Joist {ea[0]:g} kip, girder {ea[1]:g} kip, edge {ea[2]:g} kip",'Axial stiffness EA')
    include(cat,'1.1',f"E = {d['deckE']:g} ksi",'Elastic modulus')
    include(cat,'3.3','Continuous deflection coefficient 0.0069','Three-span deflection')
    for gauge in sorted(set(v['m']['gage'] for v in detail)):
        m=next(v['m'] for v in detail if v['m']['gage']==gauge)
        include(cat,'Table 2-1',f"Weight {m['wt']:g} psf, Ix {m['I']:g} in^4/ft",f'Gage {gauge} properties')
        include(cat,'Table 3-1',f"Allowable {m['gravity']:g} psf at {p['pitch'][0]:g} ft",f'Gage {gauge} gravity')
        include(cat,'Table 4-1',f"Allowable reaction {m['bearing']:g} lb/ft",f'Gage {gauge} web crippling')
    include(lat,'5.1','Lower factor 0.2, upper factor 0.4','Bounds on seismic force coefficient')
    include(lat,'Table 6-1',f"Splices {cc:g} kip and {lc:g} kip",'Chord and collector limits')
    include(lat,'Table 3-1',f"Frame stiffness range {min(t[-1] for t in d['frames']):g} to {max(t[-1] for t in d['frames']):g} kip/in",'Braced frame springs')
    include(lat,'7.2','Remove shear at framed openings','Local redistribution')
    include(lat,'8.2.1','One bay on the perimeter','Collector envelope')
    rule('5.4.4','Use the obstruction length along the wind','Leeward snow fetch')
    rule('5.4.7','Peak pressure within each area','Zone gravity envelope')
    rule('6.2.2','Corner squares and perimeter band extend to a, inner band out to twice a','Pressure regions')
    rule('8.1','0.9 D plus 1.0 W','Uplift load combination')
    rule('8.2','Snow and live load act separately','Gravity scenarios')
    rule('10.5','No decking over framed openings','Plan exclusions')
    include(one('project/*admin/*Basis*.docx').stem.split('_')[0],'5',f"{d['max_lead']:g} weeks",'Release to site limit')
    include(one('project/*admin/*Transmittal*.pdf').stem.split('_')[0],'3.1','Rev C','Roof geometry of record')
    include(one('project/*admin/*Transmittal*.pdf').stem.split('_')[0],'3.2','Rev C','Screen location')
    include(one('project/*admin/*Transmittal*.pdf').stem.split('_')[0],'3.3',f"Criteria revision {d['revision']}",'Live load and seismic weight')
    include(cat,'1.2','Use continuous spans','Gravity and diaphragm tables')
    include(cat,'4.1',f"Bearing {d['bearing_min']:g} in",'Web crippling')
    include(cat,'6.2',f"Head coefficient {d['pull_factor']:g} and Fu of {d['fu']:g} ksi",'Nominal pull-over')
    include(cat,'6.3','Use tributary area per support screw','Uplift capacity')
    include(cat,'7.1',f"{12*d['cover']:g} in cover width",'Support pattern')
    include(cat,'7.2','Exclude fasteners at supports from sidelap count','Sidelap spacing')
    for gauge in sorted(set(v['m']['gage'] for v in detail)):
        m=next(v['m'] for v in detail if v['m']['gage']==gauge)
        include('Deck Stock Availability','Availability',f"{gauge} gage available in {m['lead']} weeks",'Lead time')
        n=m['uplift']*3*p['pitch'][0]/(m['n']*d['phit'])
        include(cat,'Table 6-1',f"Gage {gauge} nominal {n:g} lb per fastener",'Pull-over')
    for v in detail:
        m=v['m']
        include(cat,'Table 5-'+str([22,20,18,16].index(m['gage'])+1),
            f"{m['pattern']}, {m['connector']}, {m['ns']} per span, nominal {m['nominal']} plf, G prime {m['G']:g} kip/in",v['id']+' shear and stiffness')
    issued_load_rows(rows,p,d,main,lat)
    add_sources(rows,p,d,detail,main,lat,cat)
    return rows
def workbook(book):
    stream=io.BytesIO()
    from copy import copy
    # This is a new calculation. Preserve the source workbook and its original properties.
    original = book.properties
    generated = copy(original)
    author = 'Field Recheck (automated calculation)'
    generated.creator = author
    generated.lastModifiedBy = None
    try:
        book.properties = generated
        book.save(stream)
    finally:
        book.properties = original
    read=openpyxl.load_workbook(io.BytesIO(stream.getvalue()),data_only=True)
    if read.properties.creator != author or read.properties.lastModifiedBy:
        raise ValueError('Unexpected authorship on generated workbook')
    if read.sheetnames != book.sheetnames:
        raise ValueError('Changed sheet list')
    for sh in read:
        for a,b in zip(sh.values,book[sh.title].values,strict=True):
            assert len(a)==len(b)
            for x,y in zip(a,b):
                if isinstance(x,(float,int)):assert math.isclose(x,y,abs_tol=1e-8)
                else:assert x==y
    return stream.getvalue()
def drawing(p,zones,facts):
    cad=ezdxf.new('R2010',units=2)
    ms=cad.modelspace()
    for layer,color in [('S-DECK-ZONE',3),('S-DECK-TEXT',2),('S-FRAMING',8),('S-OPENING',1)]:
        cad.layers.add(layer,color=color)
    for lines in p['framing'].values():
        for a,b in lines:ms.add_line(a,b,dxfattribs=dict(layer='S-FRAMING'))
    def outline(layer,x,y,r,t):
        ms.add_lwpolyline([(x,y),(r,y),(r,t),(x,t)],close=True,dxfattribs=dict(layer=layer))
    cad.linetypes.add('EXCLUSION',pattern=[2.0,1.3,-.7],description='Grid cutback')
    cad.layers.add('S-DECK-CUT',color=6,linetype='EXCLUSION')
    cad.layers.add('S-DECK-NOTE',color=7)
    dx,dy=p['pitch']
    for a,b,r,t in p['openings']:
        outline('S-OPENING',a,b,r,t)
        bound=(math.floor(a/dx)*dx,math.floor(b/dy)*dy,math.ceil(r/dx)*dx,math.ceil(t/dy)*dy)
        if bound!=(a,b,r,t):outline('S-DECK-CUT',*bound)
    for j,name in enumerate(sorted(set(z[0] for z in zones))):
        row=next(s for s in zones if s[0]==name)
        g,pat,con,count=row[5:]
        ms.add_text(f'{name}   {g} GA   {pat}   {con} x {count} / SPAN',height=1.8,dxfattribs={'layer':'S-DECK-NOTE'}).set_placement((0,-6-4*j))
    ms.add_text('OPENING IN RED   DASHED = ADDITIONAL GRID CUTBACK   VERIFY TRIM AND LAPS',height=1.5,dxfattribs={'layer':'S-DECK-NOTE'}).set_placement((0,-12-4*j))
    ms.add_text('STUDY ONLY   GRID IN FEET   +Y NORTH',height=1.5,dxfattribs={'layer':'S-DECK-NOTE'}).set_placement((0,-16-4*j))
    for name,x,y,r,t,*tail in zones: outline('S-DECK-ZONE',x,y,r,t)
    for name in sorted(set(z[0] for z in zones)):
        x,y,r,t=max((z[1:5] for z in zones if z[0]==name),key=lambda q:(q[2]-q[0])*(q[3]-q[1]))
        from ezdxf.enums import TextEntityAlignment
        ms.add_text(name,height=1.8,dxfattribs={'layer':'S-DECK-TEXT'}).set_placement(
            ((x+r)/2+.55,(y+t)/2+.65),align=TextEntityAlignment.MIDDLE_CENTER)
    opening_path.overlay(cad,ms,facts)
    buf=io.StringIO()
    cad.write(buf);text=buf.getvalue()
    read=ezdxf.read(io.StringIO(text))
    assert not read.audit().has_errors and read.units==2
    polylines=read.modelspace().query('LWPOLYLINE[layer=="S-DECK-ZONE"]')
    assert len(polylines)==len(zones) and all(e.closed for e in polylines)
    for e,zone in zip(polylines,zones):
        coords=np.array(e.get_points('xy'))
        assert np.allclose(np.r_[coords.min(axis=0),coords.max(axis=0)],zone[1:5])
    names=set()
    for e in read.modelspace().query('TEXT[layer=="S-DECK-TEXT"]'):
        names.add(e.dxf.text)
        x,y=e.dxf.insert[:2] if isinstance(e.dxf.insert,tuple) else tuple(e.dxf.insert)[:2]
        assert any(n==e.dxf.text and a<x<c and b<y<d for n,a,b,c,d,*_ in zones)
    assert names=={z[0] for z in zones}
    return text.encode('utf8')
def checked_screen(plan, tag):
    """Only resolve a horizontal screen unambiguously tagged beside its left end."""
    if plan.units != 2:
        raise ValueError('drawing must declare feet')
    model = plan.modelspace()
    anchor, = [e for e in model.query('TEXT') if e.dxf.text.strip()==tag]
    ax, ay = tuple(anchor.dxf.insert)[:2]
    spans = []
    for e in model.query('LWPOLYLINE'):
        if e.dxf.layer!=anchor.dxf.layer or not e.closed:
            continue
        pairs = [(float(x),float(y)) for x,y in e.get_points('xy')]
        xs, ys = zip(*pairs)
        l,r,s,n = min(xs), max(xs), min(ys), max(ys)
        if not (0<n-s<r-l and 0<l-ax<10 and abs(ay-(s+n)/2)<1e-5):
            continue
        if set(pairs)!={(l,s),(l,n),(r,s),(r,n)} or e.has_arc:
            raise ValueError('unsupported screen outline')
        spans.append((l,s,r,n))
    bounds, = spans
    return bounds

def screen_change(current, archived, dimensions):
    if len(dimensions)!=5 or dimensions[-1]<=0:
        raise ValueError('missing modeled height')
    if any(abs(v-w)>1.e-4 for v,w in zip(current,dimensions[:4],strict=True)):
        raise ValueError('screen bounds conflict between CAD and IFC')
    x0, south, x1, north = current
    axis=(south+north)/2
    old=(archived[1]+archived[3])/2
    if abs(axis-old)<1.e-4 or x0>=x1 or south>=north:
        raise ValueError('unresolved relocation')
    return axis,old

def site_load(basis, study, criteria):
    """Reconstruct the governing pressure from two independent documents."""
    from design_inputs import pull, val
    row=study.grid(2,'Ground snow')[0]
    pressure,=re.findall(r'^\s*(\d+(?:\.\d+)?)\s+psf\s*$',row[1],re.I)
    ref=study.path.stem.split('_')[0]
    snow_class,=re.findall(r'Risk Category ([IV]+) structure',study.grid(3,'Basis')[0][1])
    references=re.findall(r'site-specific case study ([A-Z\d-]+),',criteria.text)
    case,=set(references)
    category,=re.findall(r'facility is classified Risk Category ([IV]+)\.',criteria.text)
    if case!=ref or case not in study.text:
        raise ValueError('different referenced snow study')
    ground=float(pressure)
    pg=pull(criteria.text,r'ground snow load pg = ([0-9.]+) psf')
    factor=pull(criteria.text,r'pf = ([0-9.]+) Ce Ct Is pg')
    ce=pull(criteria.text,r'exposure factor Ce = ([0-9.]+)')
    ct=pull(criteria.text,r'thermal factor Ct = ([0-9.]+)')
    importance, = [val(r[2]) for r in criteria.grid(1,'Quantity') if r[1]=='Is']
    flat=factor*ground*ce*ct*importance
    checks={'PG_PSF':ground,'CE':ce,'CT':ct,'IS':importance,'PF_PSF':flat}
    if pg!=ground or factor<=0 or any(v<=0 or not math.isclose(v,basis[k],rel_tol=1e-9) for k,v in checks.items()):
        raise ValueError('unreconciled snow pressure')
    return (f'{ref} (site-specific ground snow load case study, Table 6-1) supplies pg = {ground:g} psf '
            f'on a Risk Category {snow_class} basis. The current roof criteria, sections 2.2 and 5.1, '
            f'adopt this site result in place of a generic map value. For this Risk Category {category} facility, '
            f'apply Is once. Balanced roof snow pf = {factor:g} × {ce:g} (Ce) × {ct:g} (Ct) × '
            f'{importance:g} (Is) × {ground:g} psf = {flat:.3f} psf. Local drift is a separate surcharge.')

def revision_decision(d):
    transfer=Manual('project/*admin/*Transmittal*.pdf')
    (clause,sheet,revision,tag,old),=re.findall(
        r'(\d+\.\d+) ([A-Z]+-\d+) Rev ([A-Z]) relocates [^.]*? ([A-Z]+-[A-Z0-9]+)\. '
        r'[^;]*?on \2 Rev \3 and in the roof structure model Rev \3 governs; '
        r'the position shown on \2 Rev ([A-Z]) is withdrawn',transfer.text)
    if revision==old:
        raise ValueError('revisions are indistinguishable')
    base=f'project/*drawings/architectural/'
    now=one(base+sheet+'*REV'+revision+'.dxf')
    stale=one(base+'archive/'+sheet+'*REV'+old+'.dxf')
    def locate(path,rev):
        drawing=ezdxf.readfile(path)
        if len([t for t in drawing.modelspace().query('TEXT') if t.dxf.text.strip()=='REV '+rev])!=1:
            raise ValueError('drawing revision mismatch')
        return checked_screen(drawing,tag)
    current, archived=locate(now,revision),locate(stale,old)
    position,previous=screen_change(current,archived,d['obstacles'][tag])
    offset=position-previous
    note=(f'{transfer.path.stem.split("_")[0]} §{clause} selects {sheet} Rev {revision}. '
          f'{tag} centerline on the drawing grid is y = {position:g} ft. The screen runs from x = '
          f'{current[0]:g} to {current[2]:g} ft. Its four plan limits agree with the Rev {revision} IFC. '
          f'The withdrawn {sheet} Rev {old} shows y = {previous:g} ft. The signed shift is '
          f'{offset:+g} ft. Use the current coordinates directly for drift and zoning.')
    snow=site_load(d['basis'],Manual('project/*site/*Snow*.pdf'),Manual('project/*structural/*Structural*Roof*Rev*.pdf'))
    return [note,'',snow]



def narrative(p,d,det,ch,b,cases):
    notes=['# Roof deck design study','',
        '## Documents and geometry','',
        'The issued transmittal, clauses 3.1 to 3.3, establishes the Rev C structural IFC and current drawings as the geometric record. The current northern screen location governs drift. The archived screen position and withdrawn roof criteria are excluded.',
        f"Roof criteria revision {d['revision']} controls roof live load and effective seismic weight. The site snow study supersedes a generic map value. Lateral reactions are estimated from the issued frame data. The deck catalogue supplies the resistance and stiffness pairs.",
        f"The opening rule removes {p['dropped']} grid cells, including {p['buffer_sf']:.0f} sf beyond the actual openings. The plan retains {p['net_sf']:.0f} sf of deck.",
        '', '## Vertical and lateral actions','',
        f"Deck live load is unreduced at {b['LR_PSF']:g} psf. The balanced snow pressure is 0.7 times exposure, thermal and importance factors times ground snow of {b['PG_PSF']:g} psf, giving {b['PF_PSF']:.3f} psf. Face surcharges use clear height above this layer and the nearest point in each intersected cell.",
        f"Seismic weight includes {d['seismic_dead']:g} psf of dead weight and {d['share']:.0%} of balanced snow. Applying the bounded response coefficient over the full roof yields {b['FPX_KIP']:.3f} kip. Uplift uses velocity pressure {b['QH_PSF']:.3f} psf and credits only roofing and deck weight.",
        '', '## In-plane model','',
        'Axial joists, girders and perimeter bars connect constant-shear panels. Stacked strips combine by harmonic mean. A bay cut by a void is omitted from the shear path. Half of each frame stiffness acts at each end. Wind enters at the wall lines and seismic load follows tributary area. Both eccentricity signs are enveloped.',
        f"Maximum unbalanced fraction from the stabilizing springs is {max(t['reg_fraction'] for t in cases.values()):.3g}. In-plane distortion excludes the interpolated movement of the framing supports. The maximum absolute displacement including support movement is {max(v['absolute'] for v in cases.values()):.3f} in.",
        f"The two-times-average-drift test gives {b['DIAPHRAGM_CLASS']}. The amplified collector check uses a factor of {d['omega']:g}.",
        '', '## Attachment schedule','',
        f"Estimated installed cost including allowances is USD {ch['cost']:,.2f}. The search varies connections by region because changing stiffness redistributes force to the frames. This is a bounded search with no guarantee of a global minimum.",'']
    for t in det:
        m=t['m']
        notes.append(f"- {t['id']} covers {t['area']:.0f} sf with {m['gage']} gage, {m['pattern']} at supports and {m['ns']} {m['connector']} per span. Governing case {t['case']} reaches {max(t['ratios'].values()):.1%} utilization. Shear flexibility uses G' of {m['G']:g} kip/in. Peak gravity deflection is {t['loads']['delta']:.3f} in.")
    notes+=['', '## Location and pressure used in the calculation', '']
    notes+=revision_decision(d)
    notes+=['','The design is a benchmark calculation. The treatment of interrupted panels, the torsional load distribution and support motions require independent verification before engineering use.']
    return ('\n'.join(notes)+'\n').encode()
def export(index):
    a=json.loads((HERE/'candidates.json').read_text())
    p,d,ch=a['plan'],a['inputs'],a['options'][index]
    detail,snow,cases=recheck(p,d,ch)
    facts=opening_path.evidence(p,d)
    paths=opening_path.study(p,d,ch,facts)
    rows=register(p,d,detail)
    opening_path.citations(rows,p,d,facts)
    constraints=openpyxl.load_workbook(one('templates/constraint*.xlsx'))
    sheet(constraints,'Register',rows)
    book=openpyxl.load_workbook(one('templates/deck*.xlsx'))
    basis=dict(d['basis'])
    basis['DIAPHRAGM_CLASS']='FLEXIBLE' if any(t['classification']=='FLEXIBLE' for t in cases.values()) else 'SEMI-RIGID'
    sheet(book,'DesignBasis',[[k,basis[k]] for k,_ in list(book['DesignBasis'].values)[1:] if k])
    sheet(book,'Drifts',[[k,v,*snow[k,v]] for k,v,*_ in list(book['Drifts'].values)[1:] if k])
    zones=[]
    for rect,k in zip(ch['regions'],ch['ids']):
        t=detail[k];m=t['m']
        zones.append([t['id'],*rect,m['gage'],m['pattern'],m['connector'],m['ns']])
    sheet(book,'Zones',zones)
    ch['shortest']=critical(p,d,zones)
    calc=[];sf={};support=lap=0;connectors={}
    for q in detail:
        m=q['m'];g=m['gage'];sf[g]=sf.get(g,0)+q['area']
        n=q['area']/(3*p['pitch'][0]);assert n.is_integer()
        support+=int(n)*m['n'];lap+=int(n)*m['ns']
        connectors[m['connector']]=connectors.get(m['connector'],0)+int(n)*m['ns']
        calc.append([q['id'],q['case'],q['force'],m['shear'],q['loads']['total'],m['gravity'],q['loads']['up'],m['uplift']])
    assert sum(sf.values())==p['net_sf']
    price(d,ch,sf,support,connectors)
    sheet(book,'CalcSummary',calc)
    sheet(book,'Diaphragm',[[k,'Y' if k in ('S06','S08') else 'X',v['shear'],v['deflection'],v['chord'],v['collector'],v['classification']] for k,v in cases.items()])
    sheet(book,'BOM',[[f'deck area {g} gage',int(area),'sf'] for g,area in sf.items()]+[['support fasteners',support,'ea'],['sidelap connectors',lap,'ea']])
    entries={'deck_design.xlsx':workbook(book),'constraint_register.xlsx':workbook(constraints),'roof_deck_plan.dxf':drawing(p,zones,facts),
             'design_basis.md':narrative(p,d,detail,ch,basis,cases)+performance(p,d,ch,detail,cases)+opening_path.appendix(p,d,facts,paths)}
    target=HERE/'submission.zip'
    with zipfile.ZipFile(target,'x') as z:
        for name,raw in entries.items():z.writestr(zipfile.ZipInfo(name),raw,compress_type=zipfile.ZIP_DEFLATED)
    with zipfile.ZipFile(target) as z:
        assert z.testzip() is None and len(z.namelist())==len(entries) and all(z.read(k)==v for k,v in entries.items())
    print(f"Checked {len(zones)} deck rectangles and {len(rows)} source rows. Net {p['net_sf']:,.0f} sf. Option {index}, estimated USD {ch['cost']:,.2f}. Screened {a['attempts']} schedules, {a['passed']} passed the local approximation. Hold for cutback support, transfer around openings, laps, pull-out and erection checks.")
if __name__=='__main__':
    if sys.argv[1]=='prepare':configure()
    elif sys.argv[1]=='export':export(int(sys.argv[2]))
    else:raise SystemExit('prepare | export <index>')

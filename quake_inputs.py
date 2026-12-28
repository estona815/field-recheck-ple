"""Source-linked lateral model for a one-story roof with wall openings."""
from pathlib import Path
import csv,math,re,json
from collections import defaultdict
import numpy as np
import openpyxl,ezdxf,pymupdf
from survey import single,register,openings,slice_wall
def text(pattern):
    with pymupdf.open(single(pattern)) as doc:return ' '.join(' '.join(p.get_text() for p in doc).split())
def value(rx,t):
    m=re.search(rx,t,re.I)
    if not m:raise ValueError(rx)
    return float(m[1])
def design():
    issue=text('30*/SDC*.pdf')
    risk=re.search('assigned Risk Category ([IV]+)',issue)[1]
    site=re.search('site class is Site Class ([A-F])',issue)[1]
    hazard=json.loads(single('30*/*7-22*RiskCat'+risk+'*Class'+site+'*.json').read_text())['response']['data']
    assert risk=='III' and hazard['sdc']=='D'
    Ie=value(r'Ie = ([0-9.]+)',issue)
    doc=ezdxf.readfile(single('10*/architectural/A-101*.dxf')).modelspace()
    raw=' '.join(e.dxf.text for e in doc if e.dxftype()=='TEXT' and e.dxf.layer=='NOTE')
    roof=value(r'ROOF DEAD LOAD.*?= (\d+) PSF',raw)
    wall=value(r'PANELS, (\d+) PSF',raw)
    h=value(r'ROOF DECK EL. \+(\d+)',raw)
    top=value(r'PARAPET EL. \+(\d+)',raw)
    frame=ezdxf.readfile(single('10*/structural/S-201*.dxf')).modelspace()
    tags=[e.dxf.text for e in frame if e.dxf.layer=='NOTE' and e.dxftype()=='TEXT']
    lines={}
    for i,key in enumerate(tags):
        if not re.fullmatch(r'(CH-|DR-|OP-)\w+',key):continue
        fixed=float(tags[i+2].split()[-1][:-1])
        ab=[float(q[:-1]) for q in tags[i+3:i+5]]
        lines[key]=[(v,fixed) if '(X)' in tags[i+1] else (fixed,v) for v in ab]
    zones={};holes=[];name=''
    for e in frame:
        if e.dxf.layer not in ('ROOF','DECK'):continue
        if e.dxftype()=='LWPOLYLINE':
            poly=np.asarray(e.get_points('xy'))
            extent=(poly.min(0),poly.max(0))
            if e.dxf.layer=='ROOF':holes.append(extent)
            else:name=extent
        if e.dxftype()=='TEXT' and re.fullmatch('Z[0-9]+',e.dxf.text):zones[e.dxf.text]=name
    W,H=np.max([q for p,q in zones.values()],axis=0)
    points,registration=register()
    apertures=openings()
    for k,op in apertures.items():
        cloud=slice_wall(points,op['side'],W,H)
        lo,hi=op['from'],op['to']
        mid=cloud[(cloud[:,0]>lo+.25)&(cloud[:,0]<hi-.25),1]
        levels=np.histogram(mid,bins=np.arange(0,top+1))[0]
        gap=np.flatnonzero(levels<.10*max(levels))
        assert len(gap)>0 and np.all(np.diff(gap)==1)
        op['bottom']=int(gap[0]);op['height']=len(gap)
        op['spandrel']=gap[0]>0
        central=cloud[(cloud[:,1]>gap[0]+.75)&(cloud[:,1]<gap[-1]+.25),0]
        for edge in [lo,hi]:
            assert min(abs(central-edge))<.35,(k,edge)
        assert np.mean((central>lo+.25)&(central<hi-.25))<.001
    def rows(pattern):
        book=openpyxl.load_workbook(single(pattern),read_only=True,data_only=True)
        return list(book.active.values)
    units=[dict(mark=r[0],x=r[2],y=r[3],w=r[4]/1000,phase=r[5]) for r in rows('10*/M-601*.xlsx') if str(r[0]).startswith('RTU-')]
    tickets=rows('60*/PCS*.xlsx')[4:]
    costs=rows('70*/PROC*.xlsx')
    prices={r[1]:r[4] for r in costs[4:] if len(r)>4 and isinstance(r[4],(float,int))}
    limit=next(float(next(x for x in r if isinstance(x,(float,int)))) for r in costs if 'CAPITAL CAP' in str(r[0]))
    assert set(lines)==set(json.loads(Path('templates/design_record.json').read_text())['collector_lines'])
    cases=[(k,d,int(e),mass,paired=='100/30',phase) for k,d,e,mass,paired,phase in re.findall(r'(S\d\d) ([XY]) ([+-]1) (base|future|erection) (100/30|-) (final|erection)',issue)]
    assert len(cases)==12
    segments={};tributary={};density={}
    for side in 'SNWE':
        length=W if side in 'SN' else H
        line=sorted([op for op in apertures.values() if op['side']==side],key=lambda r:r['from'])
        # The first moment of the wall weight above the foundation gives the support reaction.
        gross=wall*top*top/(2*h)
        tributary[side]=gross*length/1000
        for op in line:tributary[side]-=wall*op['width']*op['height']*(op['bottom']+op['height']/2)/h/1000
        density[side]=1000*tributary[side]/length
        breaks=[0.,length]
        for op in line:breaks+=[op['from'],op['to']]
        breaks=sorted(set(breaks))
        parts=[]
        for a,b in zip(breaks,breaks[1:]):
            opening=next((x for x in line if x['from']==a),None)
            if opening and not opening['spandrel']:continue
            parts.append(dict(id=side+str(len(parts)+1),start=a,length=b-a,kind='spandrel' if opening else 'pier',
                        solid=(1-opening['height']/h) if opening else 1.))
        segments[side]=parts
    issue_plan=ezdxf.readfile(single("10*/precast/PC-101*.dxf")).modelspace()
    nominal={e.dxf.text.split()[0]:float(e.dxf.text.split()[1].split("'")[0]) for e in issue_plan if e.dxftype()=='TEXT' and e.dxf.layer=='OPENING'}
    discrepancies={}
    for side,series in segments.items():
        # Independent shop lengths. Adjust cut locations only for field changes.
        sizes=[float(r[2]) for r in tickets if r[1]==side]
        continuous=[]
        for p in series:
            if not continuous or abs(continuous[-1][1]-p['start'])>.01:continuous.append([p['start'],p['start']+p['length']])
            else:continuous[-1][1]+=p['length']
        delta=sum(sizes)-sum(b-a for a,b in continuous)
        change=sum(r["width"]-nominal[k] for k,r in apertures.items() if r["side"]==side and not r["spandrel"])
        assert abs(delta-change)<1e-4
        discrepancies[side]=float(delta)
    return dict(risk=risk,site=site,sds=hazard['sds'],sd1=hazard['sd1'],sdc=hazard['sdc'],ie=Ie,
          wall=wall,roof=roof,h=h,top=top,W=W,H=H,lines=lines,zones=zones,holes=holes,units=units,
          registration=registration,apertures=apertures,prices=prices,limit=limit,cases=cases,segments=segments,
          tributary=tributary,density=density,tickets=tickets,discrepancies=discrepancies)
if __name__=='__main__':
    s=design();print(s['W'],s['H'],len(s['prices']),s['limit'],s['tributary'])
    print([(k,v['bottom'],v['height']) for k,v in s['apertures'].items()]);print(len(s['units']),len(s['tickets']),len(s['segments']))

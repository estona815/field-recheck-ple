"""Read the participant's engineering files in the project, not a saved set of computed inputs."""
from pathlib import Path
from collections import defaultdict
from zipfile import ZipFile
from xml.etree import ElementTree
import csv,re,math
import numpy as np
import pymupdf,openpyxl,ezdxf
def single(expr):
    x,=[p for p in Path('project').glob(expr) if 'archive' not in str(p) and 'SUPERSEDED' not in str(p)]
    return x
def pdf(name):
    with pymupdf.open(single('*/'+name+'*.pdf')) as doc:return ' '.join(' '.join(p.get_text() for p in doc).split())
def scalar(txt,rx):
    m=re.search(rx,txt,re.I)
    if not m:raise ValueError(rx)
    return float(m[1].replace(',',''))
def workbook(name):
    w=openpyxl.load_workbook(single('*/'+name+'*.xlsx'),data_only=True)
    t=w.worksheets[0]
    return list(t.values)[1:],' '.join(str(v[1]) for v in w['Notes'].values)
from ortho_step import File,profile
def panels(axes,props):
    source=File(str(single('20*/*.ifc')))
    slab,=source.by_type('IfcSlab')
    outline,_,voids=profile(slab)
    height=round(slab.translation[2]/304.8,6)
    assert abs(height-props['bearing'])<.05
    P={}
    scan=single('20*/*.ply')
    with scan.open() as f:
        for i,row in enumerate(f):
            if row.strip()=='end_header':break
        cloud=np.loadtxt(f)
    for w in source.by_type('IfcWall'):
        code=w.Name;axis=w.Description.split()[-1]
        line=axes['C-'+axis];v=int(line[0][0]==line[1][0]);z=1-v
        path,top,_=profile(w)
        a,b=path[:,v].min(),path[:,v].max()
        centre=path[:,z].mean();t=np.ptp(path[:,z]);x0=line[0][z]
        assert abs(centre-x0)<t+.01
        sub=cloud[(cloud[:,v]>a+.1)&(cloud[:,v]<b-.1)&(abs(cloud[:,z]-x0)<1.4),2]
        observed=round(float(np.median(sub)),1)
        assert len(sub)>6 and abs(observed-top)<.12,(code,observed,top)
        P[code]=dict(mark=code,line=axis,v=v,normal=1 if axis[0] in 'SW' else -1,cross=x0,
                     lo=a,hi=b,thick=t*12,top=observed,cuts=[],sample=len(sub))
    for cut in source.by_type('IfcOpeningElement'):
        w=cut.parent
        if w==slab:continue
        p=P[w.Name];v=p['v']
        path,h,_=profile(cut);a,b=path[:,v].min(),path[:,v].max()
        assert p['lo']-1e-5<=a<b<=p['hi']+1e-5
        p['cuts'].append((a,b))
    E=props['Ec'];h=12*height
    legs=[]
    for key,p in P.items():
        edge=p['lo'];t=p['thick']
        for k,(a,b) in enumerate(sorted(p['cuts'])+[(p['hi'],None)]):
            L=a-edge
            if L>=props['minimum']:
                A=t*12*L;I=t*(12*L)**3/12
                K=1./(h**3/(3*E*I)+1.2*h/(.4*E*A))
                mid=(a+edge)/2
                xy=(p['cross'],mid) if p['v'] else (mid,p['cross'])
                legs.append(dict(id=key+'-'+str(k+1),mark=key,line=p['line'],lo=edge,hi=a,xy=xy,axis=p['v'],length=L,k=K))
            edge=b
    return outline,voids,height,P,legs

def framing():
    model=ezdxf.readfile(single('10*/**/S-201*.dxf')).modelspace()
    text={e.dxf.text:np.array(e.dxf.insert[:2] if isinstance(e.dxf.insert,tuple) else list(e.dxf.insert)[:2]) for e in model if e.dxftype()=='TEXT' and e.dxf.layer=='S-ANNO'}
    ids={k:p for k,p in text.items() if re.fullmatch('[COK]-[WENS][12]?',k)}
    axes={};zones={}
    for e in model:
        if e.dxf.layer in ('S-CHORD','S-COLL'):
            a,b=np.array(e.dxf.start)[:2],np.array(e.dxf.end)[:2]
            mid=(a+b)/2
            key=min(ids,key=lambda k:np.linalg.norm(ids[k]-mid))
            assert key not in axes and np.linalg.norm(ids[key]-mid)<9
            axes[key]=sorted([tuple(a),tuple(b)])
        if e.dxf.layer=='S-DECK-ZONE':
            pts=np.array(e.get_points('xy'));lo,hi=pts.min(0),pts.max(0)
            options=[k for k,p in text.items() if re.fullmatch(r'Z\d+',k) and np.all(lo<p) and np.all(p<hi)]
            if options:zones[options[0]]=lo,hi
    assert len(axes)==len(ids) and len(zones)>0
    return axes,zones

def collect():
    crit=pdf('EOR-');geo=pdf('ALTA-');topo=pdf('TS-');cp=pdf('WT-');scan=pdf('SR-');conn=pdf('KRS-CN')
    with ZipFile(single('00*/OBD*.docx')) as f:ob=' '.join(ElementTree.fromstring(f.read('word/document.xml')).itertext())
    props=dict(speed=scalar(pdf('NDDC-AHJ'),r'Basic wind speed V ([\d.]+)'),Kzt=scalar(topo,r'Kzt = (\d+\.\d+)'),
       elev=scalar(geo,r'BM-2 [\d.,]+ [\d.,]+ ([\d.,]+)'),Kd=scalar(crit,r'Kd = (\d+\.\d+)'),
       Ec=scalar(crit,r'Ec = ([\d,]+) ksi'),minimum=scalar(crit,r'narrower than ([\d.]+) ft'),
       bearing=scalar(scan,r'bearing is ([\d.]+) ft'),max_types=scalar(ob,r'not more than (\d+) distinct'),
       limit=scalar(ob,r'capped at \$([\d,]+)'),defl=scalar(crit,r'must not exceed ([\d.]+) in'),
       cost_e=scalar(conn,r'\$([\d,]+) per embed'),cost_t=scalar(conn,r'\$([\d,]+) per panel'),
       spacing=scalar(conn,r'not more than (\d+) ft'),embed=scalar(conn,r'in-plane shear of ([\d.]+) kips'),
       base=scalar(conn,r'shear of ([\d.]+) kips per foot'),uplift=scalar(conn,r'uplift capacity of ([\d.]+) kips'))
    lines,zones=framing()
    outer,voids,h,panels_by_mark,legs=panels(lines,props)
    gir,note=workbook('SJ-');deck,tab=workbook('CDS-');segments,info=workbook('KRS-CH')
    props.update(omega=scalar(tab,r'omega_d = (\d+\.\d+)'),multiply=scalar(tab,r"multiply the tabulated G' by (\d+\.\d+)"),
                 special=re.search(r'deck zone (Z\d+)',note)[1],cost_bar=scalar(info,r'\$([\d.]+) per pound'),
                 Ec_steel=scalar(crit,r'Es = ([\d,]+) ksi'))
    span=scalar(note,r'span there is (\d+) ft')
    decks=[dict(code=r[0],capacity=r[4]/props['omega'],G=r[5],price=r[6]) for r in deck]
    bars=[dict(code=r[0],area=r[1],weight=r[2],ten=r[3],comp=r[4]) for r in segments]
    dirs={r[1].split()[-1]:(r[2],r[4]) for r in gir}
    bands={k:(float(a),float(b)) for k,a,b in re.findall(r'(B\d) = (\d+) to (\d+) ft',cp)}
    assert bands and max(y for x,y in bands.values())==h
    az=sorted(set(int(i) for i in re.findall(r'W\d\d (\d+) deg',crit)))
    rows=defaultdict(dict)
    with single('40*/*csv').open() as f:
        for r in csv.DictReader(f):rows[r['patch_id']][int(r['azimuth_deg'])]=float(r['cp'])
    def velocity(z):
        return .00256*2.01*(max(z,15)/900)**(2/9.5)*props['Kzt']*props['Kd']*math.exp(-.0000362*props['elev'])*props['speed']**2
    q=velocity(h)
    assert len(az)==8
    for key,p in panels_by_mark.items():
        wall=np.zeros(len(az));parapet=np.zeros_like(wall)
        for k,(a,b) in list(bands.items())+[('P',(h,p['top']))]:
            coeff=[rows[key+'-'+k][i] for i in az]
            part=parapet if k=='P' else wall
            part+=np.asarray(coeff)*velocity(b if k=='P' else h)*(b-a)*(b+a)/(2*h)
        p.update(wall=wall,parapet=parapet,intensity=p['normal']*(wall+parapet)/1000)
    return dict(outer=outer,voids=voids,h=h,panels=panels_by_mark,legs=legs,zones=zones,lines=lines,bars=bars,decks=decks,framing=dirs,span=span,props=props,pressure=q,az=az)
if __name__=='__main__':
    a=collect();print(a['props'],a['framing'],len(a['panels']),len(a['legs']),len(a['zones']),a['pressure'])

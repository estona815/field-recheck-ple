"""Input readers for the issued B-deck specification family. Stop on inconsistent units or ambiguous documents."""
import pymupdf as fitz,openpyxl,glob,re,math,json
from pathlib import Path
from zipfile import ZipFile
from functools import lru_cache
import ifcopenshell,ifcopenshell.geom as geom
import numpy as np
def one(expr):
    paths=sorted(Path('.').glob(expr))
    if len(paths)!=1:raise ValueError('Need one active '+expr)
    return paths[0]
def val(txt):
    return float(re.search(r'[-+]?[0-9]+(?:[.][0-9]+)?',str(txt).replace(',','')).group())
def pull(s,expr):
    m=re.search(expr,s,re.I)
    if not m:raise ValueError('source changed: '+expr)
    return val(m.group(1))
class Manual:
    def __init__(self,expr):
        self.path=one(expr); self.doc=fitz.open(self.path)
        self.text=' '.join(' '.join(p.get_text().split()) for p in self.doc)
    @lru_cache(None)
    def grids(self,i):
        pg=self.doc[i-1]
        return [g.extract() for g in pg.find_tables().tables]
    def grid(self,i,prefix):
        matches=[t for t in self.grids(i) if t[0][0].startswith(prefix)]
        if len(matches)!=1:raise ValueError('ambiguous table '+prefix)
        return matches[0]
def coordinates():
    f=ifcopenshell.open(str(one('15_model/*.ifc')))
    opt=geom.settings();opt.set(opt.USE_WORLD_COORDS,True)
    def extent(o):
        mesh=geom.create_shape(opt,o)
        v=np.array(mesh.geometry.verts).reshape(-1,3)/.3048
        return v.min(axis=0),v.max(axis=0)
    slab,=f.by_type('IfcSlab')
    z=extent(slab)[0][2]
    results={}
    for item in f.by_type('IfcBuildingElementProxy'):
        lo,hi=extent(item)
        if hi[2]<=z:continue
        results[item.Name]=[round(float(x),5) for x in [*lo[:2],*hi[:2],hi[2]-z]]
    parapets=[extent(i)[1][2]-z for i in f.by_type('IfcWall') if 'PARAPET' in i.Name.upper()]
    assert len(parapets)==4 and np.ptp(parapets)<.001
    return results,round(float(z),3),round(float(min(parapets)),3)
def read_sources(plan):
    crit=Manual('project/*structural/*Structural*Roof*Rev*.pdf')
    lat=Manual('project/*structural/*Lateral*.pdf')
    cat=Manual('project/*procurement/*Catalogue*.pdf')
    snow=Manual('project/*site/*Snow*.pdf')
    for label,manual in [('EOR-DC-RD',crit),('LAT-',lat),('B-36',cat)]:
        if label not in manual.text:raise ValueError('unsupported criteria')
    brief=crit.text;catalog=cat.text
    rev=int(pull(brief,r'Roof.*?Revision (\d+)'))
    assert rev==max(int(row[0]) for row in crit.grid(1,'Rev')[1:])
    obst,height,para=coordinates()
    assert height==pull(brief,r'mean roof height is h = ([0-9.]+) ft')
    W,H=plan['width'],plan['height']
    metrics=crit.grid(1,'Quantity')
    dead=crit.grid(2,'Item')
    weights=[val(r[1]) for r in dead[1:4]]
    assert math.isclose(sum(weights[:2]),weights[-1])
    wind={s:val(v) for _,s,v in crit.grid(3,'Parameter')[1:] if s!='-'}
    q=.00256*math.prod(wind[k] for k in ['Kz','Kzt','Kd','Ke'])*wind['V']**2
    uplift=[abs(val(row[3])) for row in crit.grid(4,'Zone')[1:]]
    spectrum,=[t for t in crit.grids(4) if any(row[1]=='SDS' for row in t)]
    seismic={''.join(k.split()):val(v) for _,k,v in spectrum[1:] if k!='-'}
    sds=seismic['SDS'];ie=seismic['Ie'];r=seismic['R']
    usgs=one('project/*site/usgs*/*7-22*RC-III*.json')
    assert sds==json.loads(usgs.read_text())['response']['data']['sds'] and ie==val(metrics[2][2])
    pg=val(snow.grid(2,'Ground snow')[0][1])
    ce=pull(brief,r'exposure factor Ce = ([0-9.]+)');ct=pull(brief,r'thermal factor Ct = ([0-9.]+)')
    importance=val(metrics[1][2])
    assert pg==pull(brief,r'ground snow load pg = ([0-9.]+) psf')
    pf=pull(brief,r'pf = ([0-9.]+) Ce Ct')*pg*ce*ct*importance
    density=min(.13*pg+14.,30.)
    lr=pull(brief,r'unreduced roof live load Lr = ([0-9.]+)')
    base=val(lat.grid(3,'Component')[-1][1])
    assert base==pull(brief,r'effective seismic weight is ([0-9.]+) psf')
    share=pull(brief,r'In addition, ([0-9.]+) per cent of the flat roof snow')/100
    threshold=pull(brief,r'flat roof snow load exceeds ([0-9.]+) psf')
    w=base+(share*pf if pf>threshold else 0.)
    fpx=max(.2,min(.4,1/r))*sds*ie*w*W*H/1000
    windxy=[val(row[1]) for row in lat.grid(2,'Direction of wind')[1:]]
    a=max(3.,.04*min(W,H),min(.1*min(W,H),.4*height))
    basis=dict(PG_PSF=pg,CE=ce,CT=ct,IS=importance,PF_PSF=pf,GAMMA_PCF=density,LR_PSF=lr,QH_PSF=q,
               A_ZONE_FT=a,SDS=sds,IE=ie,R=r,W_SEISMIC_PSF=w,FPX_KIP=fpx,WIND_X_KIP=windxy[0],WIND_Y_KIP=windxy[1])
    frames=[]
    for row in lat.grid(1,'Frame')[1:]:
        frames.append([row[1],pull(row[2],r'= ([0-9.]+) ft'),val(row[3]),val(row[4]),val(row[-1])])
    EA=[val(r[-1]) for r in lat.grid(4,'Member')[1:]]
    splices=[min(val(r[-1]),val(r[-2])) for r in lat.grid(3,'Member')[1:]]
    with ZipFile(one('project/*admin/*Basis*.docx')) as z:
        owner=' '.join(re.sub('<[^>]*>',' ',z.read('word/document.xml').decode()).split())
    allowance=pull(owner,r'within ([0-9.]+) weeks of release')
    def book(expr):return openpyxl.load_workbook(one('project/*procurement/'+expr),read_only=True,data_only=True)
    stock=book('*Stock*.xlsx');prices=book('*Cost*.xlsx')
    lead={r[0]:r[3] for r in stock['Availability'].values if isinstance(r[0],int)}
    rates={};indirect={}
    for r0,unit,rate,detail in prices['Rates'].values:
        if isinstance(rate,(float,int)):
            key=int(re.search(r'(\d+) gage',r0)[1]) if 'gage' in r0 else ('support' if 'Support' in r0 else r0.split(', ')[1])
            rates[key]=rate
    for name,unit,rate,desc in prices['Indirects'].values:
        if isinstance(rate,(float,int)):indirect[name.split()[0].lower()]=float(rate)
    capacity=cat.grids(1)[1];column=capacity[0].index(str(int(plan['pitch'][0]))+"'-0"+chr(34))
    spec={int(t[0]):[val(t[2]),val(t[3])] for t in cat.grids(1)[0][1:]}
    gravity={int(t[0]):val(t[column]) for t in capacity[1:]}
    bearing={int(t[0]):val(t[1]) for t in cat.grids(2)[0][1:]}
    pullout={int(t[0]):val(t[-1]) for t in cat.grids(5)[0][1:]}
    buck={int(g):val(q) for g,q in zip(*[t[1:] for t in cat.grids(3)[0]])}
    tables=[a for n in (3,4) for a in cat.grids(n) if a[0][0].startswith('Support')]
    gauges=[int(g) for g in re.findall(r'5\.\d+ Gage (\d+) Support pattern',catalog)]
    if len(gauges)!=len(tables):raise ValueError('mismatched deck tables')
    fast=[];deckE=pull(catalog,r'modulus of elasticity used throughout this manual is E = ([0-9,]+) ksi')
    phid=pull(brief,r'phi_d = ([0-9.]+)');phit=pull(brief,r'phi_t = ([0-9.]+)')
    minpat=int(pull(brief,r'not less than the 36/(\d+) support'))
    minsidelap=int(pull(brief,r'not less than (\d+) sidelap connectors per span'))
    for gauge,table in zip(gauges,tables):
        if lead[gauge]>allowance:continue
        wt,I=spec[gauge]
        for row in table[1:]:
            cover,n=map(int,row[0].split('/'))
            if n<minpat or row[1]=='BP' and gauge<20:continue
            for j in range(2,len(row),2):
                ns=int(table[0][j].split('=')[-1])
                if ns<minsidelap:continue
                unit=cover/12*plan['pitch'][0]
                area=plan['net_sf']
                nlines=area/unit
                usd=area*rates[gauge]+nlines*(n*rates['support']+ns*rates[row[1]])+sum(indirect.values())+indirect['rectangle']*(len(plan['rectangles'])-1)
                fast.append(dict(gage=gauge,pattern=row[0],connector=row[1],ns=ns,n=n,lead=lead[gauge],wt=wt,I=I,lines=nlines,
                                 gravity=gravity[gauge],bearing=bearing[gauge],uplift=phit*pullout[gauge]*n/unit,
                                 shear=phid*min(val(row[j]),buck[gauge]),G=val(row[j+1]),usd=round(usd,2)))
    assert fast and sum(len(set(x[k] for x in fast)) for k in ('gage','pattern'))>2
    return dict(revision=rev,basis=basis,frames=frames,EA=EA,splices=splices,omega=pull(brief,r'overstrength factor Omega_0 = ([0-9.]+)'),profiles=fast,
                deckE=deckE,parapet=para,obstacles=obst,net_gc=uplift,max_lead=allowance,lead=lead,
                collateral=weights[-1],roofing=weights[0],inplane_limit=pull(brief,r'design lateral load must not exceed ([0-9.]+) in'),
                deflection=pull(brief,r'must not exceed span / ([0-9]+)'),phid=phid,phit=phit,mins=[minpat,minsidelap],
                seismic_dead=base,share=share,threshold=threshold,wind=wind,site_height=height,fees=indirect)

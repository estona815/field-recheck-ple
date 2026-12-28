"""Ingest the issued DXF, cable data, price parts and environmental records in the task sandbox."""
from pathlib import Path
from math import ceil,dist,pi,sqrt
import csv,fitz,openpyxl,ezdxf,re
from functools import lru_cache
from types import SimpleNamespace as NS

def file(pattern):
    f,=[p for p in Path('project').glob(pattern) if 'SUPERSEDED' not in p.name]
    return f
def table(name,idx=0):
    w=openpyxl.load_workbook(file(name+'*.xlsx'),data_only=True,read_only=True)
    rows=list(w.worksheets[idx].values)
    w.close()
    return rows[1:]
def pdf(pattern):
    with fitz.open(file(pattern+'*.pdf')) as d:return ' '.join(' '.join(p.get_text().split()) for p in d)
def val(expr,s,i=1):
    x=re.search(expr,s,re.I)
    if not x:raise ValueError(expr)
    return float(x[i])
@lru_cache(None)
def sheet(number):
    return list(ezdxf.readfile(file('drawings/'+number+'*.dxf')).modelspace())
def notes(n):
    return '\n'.join(e.dxf.text for e in sheet(n) if e.dxftype()=='TEXT')
def read_bank():
    banks={}
    for section in notes('E-619').split('SECTION - DUCT BANK ')[1:]:
        label=section.split()[0]
        w,h=map(float,re.search(r'ENCASEMENT ([\d.]+) IN WIDE x ([\d.]+) IN DEEP',section).groups())
        inside,outside=map(float,re.search(r'EPC-40: ([\d.]+) IN INSIDE, ([\d.]+) IN OUTSIDE',section).groups())
        top=val(r'COVER TO TOP OF ENCASEMENT ([\d.]+)',section)
        spaces={n:(float(x),float(y)) for n,x,y in re.findall(r'([A-Z]\d+)\s+X ([\d.]+)\s+DEPTH ([\d.]+)\s+AVAILABLE',section)}
        assert top>=24 and spaces
        banks[label]=NS(points=spaces,width=w,height=h,depth=top+h/2,inner=inside,outer=outside,db=sqrt(4*w*h/pi))
    return banks
def weather(eds):
    with file('site/*.csv').open() as f:data=list(csv.DictReader(f))
    assert 365<=len(data)<=366
    high=ceil((max(float(x['DLY-TMAX-NORMAL']) for x in data)-32)*5/9)
    avg=(sum(float(x['DLY-TAVG-NORMAL']) for x in data)/len(data)-32)*5/9
    geo=pdf('site/GEO')
    mech=pdf('site/M-')
    return NS(high=high,roof=high+val(r'roof, add (\d+) K',eds),earth=avg+val(r'plus (\d+) K',eds),
        soil=val(r'stable with moisture content and is ([\d.]+)',geo),concrete=val(r'concrete specified .*?resistivity of ([\d.]+)',geo),
        native=val(r'NATIVE soil is ([\d.]+)',geo),cavity=val(r'Ceiling cavity .*?levels 1 and 2 (\d+)',mech),
        plant=val(r'fire pump room \d+ (\d+)',mech),solar=val(r'S = (\d+) W/m2',eds),
        h=val(r'h = ([\d.]+) W/',eds),absorptivity=val(r'alpha_s = ([\d.]+)',eds),
        width=val(r'([\d.]+) inch usable width',pdf('specs/26_05_33')))
def stock():
    spec=pdf('specs/26_05_19')
    assert 'Cascadia' in spec
    book=pdf('vendor/Cascadia')
    data={}
    for mat,part in zip(['CU','AL'],book.split('4.3 Aluminium')):
        for row in re.findall(r'(\d+(?:/0| kcmil)?) (\d{4,6}) ((?:\d+\.\d+ ){4}(?:\d+ ){5}\d+)\b',part):
            name,area,values=row
            od,r,xp,xs,*amps=map(float,values.split())
            data[mat,name]=NS(mat=mat,size=name,area=int(area),od=od,r=r,pvc=xp,steel=xs,race=amps[:3],air=amps[3:],
                r90=r*(1+70*(.00393 if mat=='CU' else .00403))/(1+55*(.00393 if mat=='CU' else .00403))/304.8)
    ref={s:float(t) for s,t in re.findall(r'(\d+(?:/0| kcmil)?) ([\d.]+)',book.split('4.4 Reference')[1].split(' 4.5 ')[0].split('Trade size (in)')[-1])}
    dims={float(t):float(d) for t,d in re.findall(r'(\d+(?:\.\d+)?) (\d+\.\d+) \d+\.\d+',book.split('4.6.1 Rigid')[1].split('4.7 Construction')[0])}
    conduit={val(r'([\d.]+) inch',x):(m,l) for x,unit,m,l,price in table('procurement/P') if 'inch' in x}
    with file('vendor/Cascadia*.csv').open() as f:
        header=' '.join(next(f) for i in range(3))
        rows={x[0]:list(map(float,x[1:])) for x in list(csv.reader(f))[1:]}
    for (mat,n),v in data.items():
        i=1 if mat=='CU' else 4
        v.cost=rows[n][i:i+2];v.term=rows[n][7:9]
        v.ref=ref[n]
    assert set(dims)==set(conduit) and all(('CU',s) in data for s in rows)
    return NS(catalog=data,race=dims,steel=conduit,sizes=list(rows),
        threshold=float(re.search(r'reaches ([\d,]+) feet',header)[1].replace(',','')),discount=val(r'deduct (\d+) percent',header)/100)
def criteria():
    standard=pdf('owner/*rev')
    code=notes('G-001')
    assert re.search(r'EDS-26 REV 4',code) and 'Rev 4' in standard
    criteria=pdf('criteria/UFC_3-501')
    inside=pdf('criteria/UFC_3-520')
    assert 'for the secondary feeders PLUS' in criteria and 'branch circuit' in criteria
    assert 'Aluminum conductors of equivalent ampacity' in inside
    return NS(eds=standard,nec=int(val(r'\(NEC\), (\d+) EDITION',code)),ibc=int(val(r'\(IBC\), (\d+) EDITION',code)),
        allowance=val(r'allowance of (\d+) feet at each end',standard),maxfeeder=val(r'service conductors must be limited to (\d+)%',criteria),
        maxbranch=val(r'branch circuits must be limited to (\d+)% voltage drop',criteria),
        maxtotal=val(r'no greater than (\d+)% total',criteria),loss=val(r'PLUS (\d+)% transformer',criteria)/100,
        ambient_floor=val(r'\((\d+) degrees C\) for ambient temperature correction',inside),
        stock_limit='ONE TWO THREE FOUR FIVE SIX SEVEN EIGHT NINE TEN'.split().index(re.search(r'more than (\w+) distinct phase',standard)[1])+1)
def read():
    rules=criteria()
    env=weather(rules.eds)
    supplier=stock()
    banks=read_bank()
    equipment={r[0]:r for r in table('schedules/*equipment')}
    motors={r[1]:r for r in table('schedules/*motor')}
    rises={n:float(x) for n,x in re.findall(r"(\S+) RISE ([\d.]+)'",notes('E-618'))}
    circuits={}
    for key,desc,src,dst,cls,volt,ph,oc,load,pf,inst,dwg,continuous in table('schedules/*connected'):
        assert key not in circuits and 'IN FEET' in notes(dwg)
        path,=[e for e in sheet(dwg) if e.dxf.layer=='E-RTE-'+key]
        assert not path.closed and not path.has_arc
        v=path.get_points('xy')
        horizontal=sum(dist(a,b) for a,b in zip(v,v[1:]))
        length=ceil(horizontal+rises[key]+2*rules.allowance-1e-8)
        equip=equipment[dst]
        service=cls=='Service entrance'
        fire=cls.startswith('Fire pump')
        tx=cls.startswith('Transformer')
        feeder=service or cls=='Feeder' or tx
        branch=cls.endswith('branch circuit')
        if key in motors:assert abs(load-motors[key][4])<.001
        demand=1.25*load
        if service:demand=equip[2]
        elif cls=='Feeder':demand=max(demand,oc)
        elif branch:demand=oc
        vd=oc if service or cls=='Feeder' else load
        if cls.startswith('Receptacle'):vd=oc*.8
        if tx:
            kva=val(r'([\d.]+) kVA',equipment[dst if 'primary' in cls else src][1])
            nominal=kva*1000/(sqrt(3)*volt)
            vd=nominal*(1+rules.loss if 'primary' in cls else 1)
            demand=nominal*1.25
        bank=inst.split()[-1] if 'Duct bank' in inst else None
        tray='tray' in inst
        ambient=env.earth if bank else env.roof if tray else max(rules.ambient_floor,env.plant if 'MCC' in src+dst or fire else env.cavity)
        circuits[key]=NS(id=key,desc=desc,src=src,dst=dst,cls=cls,volt=volt,ph=ph,oc=oc,load=load,pf=pf,inst=inst,dwg=dwg,plan=horizontal,
            length=length,service=service,fire=fire,feeder=feeder,demand=demand,vd=vd,bank=bank,tray=tray,ambient=ambient,
            ccc=2 if ph==1 else 3,cap=min(60 if oc<=100 else 75,equip[4]),largest=str(equip[5]),sets=min(6,equip[6]),locked=motors[key][5] if fire else 0)
    assert len(circuits)==len(rises)
    return NS(rules=rules,env=env,stock=supplier,banks=banks,lines=circuits)
if __name__=='__main__':
    d=read()
    print(vars(d.env),len(d.stock.catalog))
    print([(k,r.length) for k,r in d.lines.items()])

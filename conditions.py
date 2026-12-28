from intake import *
from types import SimpleNamespace as Row
from collections import Counter,defaultdict
from itertools import product

def idf(tag):
    text=re.sub(r'!.*','',find(tag).read_text(errors='replace'))
    for block in text.split(';'):
        a=[x.strip() for x in block.split(',')]
        if len(a)>2:yield a

def deg(f):return (f-32)/1.8
def weather():
    obs=[];pressure=[]
    for fn in sorted(Path("climate").glob("LCD*PHOENIX*csv")):
        with fn.open(encoding="utf-8-sig") as f:
            for r in csv.DictReader(f):
                if r['REPORT_TYPE'].strip() not in ('FM-15','FM-16'):continue
                def read(k):
                    m=re.match(r'^(-?\d+(?:\.\d+)?)',r['Hourly'+k].strip())
                    return float(m[1]) if m else None
                w,d,p=map(read,('WetBulbTemperature','DryBulbTemperature','StationPressure'))
                if p is not None:pressure.append(p)
                if w is not None and d is not None:obs.append((w,d))
    a,b=np.array(obs).T
    counts=Counter(zip(2*(a//2)+1,5*(b//5)+2.5))
    w,d,h=np.array([(u,max(u,v),t*8760/len(obs)) for (u,v),t in counts.most_common()]).T
    return Row(n=len(obs),pressure=np.mean(pressure)*3386.389,w=w,d=d,h=h,
        wet=np.quantile(a,.99)+5,fail=np.quantile(a,.996)+5,cold=np.quantile(b,.004))

def chemistry():
    bydate=defaultdict(dict)
    with find('WQP').open(encoding='utf-8-sig') as f:
        for row in csv.DictReader(f):
            k=row['CharacteristicName']
            if row['ResultSampleFractionText']!='Dissolved' or not row['ResultMeasure/MeasureUnitCode'].lower().startswith('mg/l'):continue
            if k=='Total dissolved solids' and not any(s.startswith("ROE") for s in row.values() if s):continue
            if k in ['Total dissolved solids','Calcium','Alkalinity','Sulfate','Silica'] and row['ResultMeasureValue']:
                bydate[row['ActivityStartDate']][k]=float(row['ResultMeasureValue'])
    date=max(t for t,v in bydate.items() if len(v)==5)
    data=bydate[date]
    with fitz.open(find('UFM_')) as man:
        s=next(t for page in reversed(range(len(man))) if 'Factor "B" for Temperature' in (t:=' '.join(man[page].get_text().split())))
    seq=s.split('30 -- ')[1].split(' -- Find')[0]
    B=[float(x) for x in seq.split() if '.' in x]
    prog=' '.join(doc('WT-01'))
    alk=capture(r'alkalinity at ([\d.]+) ppm',prog)
    hard=data['Calcium']*capture(r'multiplied by ([\d.]+)\.',prog)
    tds=data['Total dissolved solids']
    minpsi=capture(r'not less than ([\d.]+)\.',prog)
    def psi(temp,coc):
        A=(np.log10(tds*coc)-1)*.1
        C=np.log10(hard*coc)-.4
        D=np.log10(alk)
        pH=9.3+A+np.interp(temp,32+2*np.arange(len(B)),B)-C-D
        return 2*pH-(1.485*D+4.54)
    def limit(temp):return np.minimum(150/data['Silica'],10**((psi(temp,1)-minpsi)/1.8))
    return Row(date=date,raw=data,psi=psi,limit=limit)

def sat(t,p):
    k=t+273.15
    ps=np.exp(-5800.2206/k+1.3914993+k*(-.048640239+k*(.000041764768-.000000014452093*k))+6.5459673*np.log(k))
    return .62198*ps/(p-ps)
def enthalpy(t,hum):return 1004.84*t+hum*(2500940+1858.95*t)

def evaporation(p,w,d,air,heat):
    wet,dry=deg(w),deg(d)
    ws=sat(wet,p)
    hum=np.maximum(.00001,((2501-2.381*wet)*ws-(dry-wet))/(2501+1.805*dry-4.186*wet))
    mass=air*.00047194745*p/(287.*(dry+273.15)*(1+1.6077687*hum))
    h=enthalpy(wet,ws)+heat/3.412142/mass
    grid=np.linspace(-10,90,5001)
    out=np.interp(h,enthalpy(grid,sat(grid,p)),grid)
    wo=sat(out,p)
    t=np.maximum(4,(dry+out)/2)
    rho=1000*(1-(t+288.9414)*(t-3.9863)**2/(508929.2*(t+68.12963)))
    return np.maximum(0,mass*(wo/(1+wo)-hum/(1+hum))/rho*(60/.0037854118))

def equipment():
    lib={x[1].lower():x for x in idf("EnergyPlus_datasets_Ch")}
    tower=one(x for x in idf("EnergyPlus_datasets_Perf") if x[0].endswith(':YorkCalc'))
    limits=np.array(tower[2:11],float)
    coeff=np.array(tower[11:],float).reshape(3,3,3)
    fans={r[0]:r for r in table('VD-02',0)[1:]}
    cells=[]
    for name,record in re.findall(r'(CTX-\d+-[SH]) ((?:[\d,.]+ ){7}x (?:[\d,.]+ ){4}\d+)',pdf('VD-01')[0]):
        nom,lo,hi,hp,bhp,cfm,x,y,weight,_,gap,db=nums(record)
        motor=one(r for r in table('VD-02',1) if r[0]==hp and 'Premium' in r[3])
        cells.append(Row(name=name,nom=nom,lo=lo,hi=hi,hp=hp,bhp=bhp,cfm=cfm,x=x,y=y,weight=weight,gap=gap,db=db,
            eff=motor[4],pole=motor[1],encl=motor[2],amin=fans[name][5],free=fans[name][6],kw=bhp*.7457/(motor[4]/100*table('VD-02','Drives')[2][1])))
    plants=[]
    pump=doc('DC-02')
    letters=doc('PW-LTR-014')
    def curve(key):
        r=lib[key.lower()]
        if r[0].lower()=='curve:biquadratic':
            a,b,c,d,e,f,x1,x2,y1,y2=map(float,r[2:12])
            def bi(x,y):
                x=max(x1,min(x,x2))
                y=np.clip(y,y1,y2)
                return a+b*x+c*x*x+(d+e*y+f*x)*y
            return bi
        assert r[0].lower()=='curve:quadratic'
        a,b,c,u,v=map(float,r[2:7])
        def quad(x):
            x=np.clip(x,u,v)
            return a+(b+c*x)*x
        return quad
    for i,(p,key,record) in enumerate(re.findall(r'\b(CUP|ANNEX|LAB) (ElectricEIRChiller .*?) (\d+ \d+ \d+ \d+ [\d.]+ [\d.]+ \d+)',pdf('VD-03')[0])):
        _,_,low,high,tmin,tmax,_=nums(record)
        machines=[r for r in table('M-601') if r[1]==p and r[2]==key]
        lm=table('M-603',p)
        spare=table('E-601',i)[7][1]
        if p=='LAB':
            note=doc('RFI-034')[5]
            spare-=len(set(re.findall(r'EF-L\d+',note)))*capture(r'([\d.]+) hp',note)*.7457/(capture(r'([\d.]+) percent',note)*.01*capture(r'of ([\d.]+) at rated',note))
        n=pump.index(p,80)
        m=lib[key.lower()]
        h=next(j for j,r in enumerate(letters) if r.startswith(p+' -'))
        alloc,day,dis=[float(r.replace(',','')) for r in letters[h+1:h+4]]
        if p=='ANNEX':alloc=capture(r'therefore ([\d,]+) thousand',doc('PW-LTR-019')[4])
        plants.append(Row(name=p,n=len(machines),low=low,high=high,tmin=tmin,tmax=tmax,
            loads=np.array([r[:2] for r in lm[1:7]],float).T,design=lm[7][1],chilled=deg(lm[8][1]),
            spare=spare,pump=list(map(float,pump[n+1:n+7])),ref=float(m[2])/1e3,cop=float(m[3]),
            cap=curve(m[8]),eir=curve(m[9]),part=curve(m[10]),minplr=float(m[11]),unload=float(m[14]),
            alloc=alloc,day=day,dis=dis))
    assert len(plants)==len(book('M-603').sheetnames) and len(cells)>=2
    return plants,cells,limits,coeff

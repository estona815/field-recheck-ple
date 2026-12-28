"""Lay out service paths and a coordinated architectural background in millimetres."""
import math
from itertools import combinations
from collections import Counter

SECTIONS={'CableTray':(683,127),'Busway':(128,147),'ChilledWater':(165.1,165.1)}
def background(p):
    solids=[]
    def add(kind,tag,x,y,z,w,d,h,front=1,**extra):
        solids.append([kind,tag,x,y,z,w,d,h,front,extra])
    for k,(x,y) in enumerate(sorted(p['columns']),1):
        add('Column','COL-%02d'%k,x,y,0,600,600,p['soffit'])
    for k,(x,y) in enumerate(sorted(p['perimeter']),1):
        add('CRAH','CRAH-%02d'%k,x+600,y,0,1200,900,2000,Capacity_kW=100,Placement='Perimeter')
    for n,r in enumerate(p['rows'],1):
        name=r['name'];y=r['y'];d=r['depth'];f=r['front']
        for j,(x,w) in enumerate(r['racks'],1):
            add('Rack','RACK-'+name+'%02d'%j,x+w/2,y,0,w,d,2000,f,Row=name,RU=42,
                CabinetType=('C' if w==600 else 'N')+('1' if d==1200 else '2'),Power_kW=8)
        for j,x in enumerate(r['coolers'],1):
            add('CRAH','CRAH-'+name+'%02d'%j,x+300,y,0,600,d,2000,f,Row=name,Capacity_kW=50,Placement='InRow')
        x,cy=r['pdu']
        add('PDU','PDU-%02d'%n,x+381,cy,0,762,813,1959,f,Row=name,Rating_kVA=225)
    for k,(x,y) in enumerate(p['heads'],1):
        add('Sprinkler','SP-%03d'%k,x,y,p['soffit']-25.4,26,26,25.4,Level='Ceiling')
    for a in p['aisles']:
        pair=[r for r in p['rows'] if r['name'] in a['label']]
        spans=sorted((x,x+w) for r in pair for x,w in r['racks']+[[v,600] for v in r['coolers']])
        # Both shop drawings interrupt the kit at the common transverse aisle.
        key='CAC-'+a['label'];cy=a['center'];half=a['clear']/2
        ranges=[];right=spans[0][0];left=right
        for x,b in spans:
            if x-right>1200:
                ranges.append([left,right]);left=x
            right=max(right,b)
        ranges.append([left,right])
        if len(ranges)!=2:raise ValueError('unresolved aisle break')
        for c,(lo,hi) in enumerate(ranges):
            for j,edge in enumerate((lo-30,hi+30)):
                add('ContainmentDoor',key+'-D'+str(2*c+j+1),edge,cy,0,60,2*half,2055.5,Aisle=key)
            cut=[lo,hi]
            for x,y in p['columns']:
                if abs(y-cy)<half+400 and lo<x<hi:cut.extend([x-300,x+300])
            for j,(u,v) in enumerate(zip(sorted(cut)[::2],sorted(cut)[1::2])):
                add('ContainmentRoof',key+'-R%d-%d'%(c+1,j+1),(u+v)/2,cy,2000,v-u,2*half+200,55.5,Aisle=key)
        for k,x in enumerate(a['heads'],1):
            if not any(l<x<h for l,h in ranges):raise ValueError('head outside kit')
            add('Sprinkler',key+'-SP%02d'%k,x,cy,1890,26,26,110,Level='InAisle',Aisle=key)
    return solids

def route(p,reserve):
    out=[];entry=p['entry'];rows=p['rows']
    def put(k,z,a,b):
        x,y=a;u,v=b
        w,h=SECTIONS[k]
        if (x==u)==(y==v):raise ValueError('non-orthogonal')
        d=abs(x-u)+abs(y-v)
        extra=dict(Service={'CableTray':'Telecom','Busway':'Power','ChilledWater':'CHW'}[k],
                   Axis='X' if x!=u else 'Y',Length_mm=d,Elevation_mm=z,StartX=x,EndX=u,StartY=y,EndY=v,
                   Tier='Overhead' if z>0 else 'Underfloor',SectionWidth_mm=w)
        if k=='ChilledWater':extra.update(OutsideDiameter_mm=114.3,Insulation_mm=25.4,NominalDiameter_mm=100)
        if k=='Busway':extra['MaxSupportSpacing_mm']=1500
        out.append([k,k+'-%02d'%(1+sum(o[0]==k for o in out)),(x+u)/2,(y+v)/2,z-h/2,
                    d if x!=u else w,d if y!=v else w,h,1,extra])
    def comb(k,z,x,levels):
        half=SECTIONS[k][0]*.5
        ys=[entry]+[y for y,_ in levels]
        put(k,z,(x,min(ys)-half),(x,max(ys)+half))
        put(k,z,(0,entry),(x-half,entry))
        for y,stop in levels:put(k,z,(x+half,y),(stop,y))
    def reach(pair,k):
        end=max(r['span'][0]+(r['span'][1]-r['span'][0])*reserve for r in pair)
        if k=='ChilledWater':
            end=max(end,max(x+300 for r in pair for x in r['coolers']))
        return math.ceil(end/25)*25
    pairs=[rows[j:j+2] for j in range(0,len(rows),2)]
    def center(pair):return round(sum(r['y'] for r in pair)/len(pair))
    if p['overhead']:
        for k,z in [('CableTray',2990),('Busway',-265)]:
            comb(k,z,1100,[(center(g),reach(g,k)) for g in pairs])
    else:
        if len(pairs)!=2 or entry<rows[-1]['y']:raise ValueError('no space for a return bend')
        # The two feeds enter on opposite halves of one riser opening. Use nested
        # return paths: no crossing even though the required stacked height is too large.
        for side,k,z in [(1,'CableTray',-345),(-1,'Busway',-145)]:
            h=SECTIONS[k][0]/2
            x=875+side*370
            far=max(reach(g,k) for g in pairs)+370+side*370
            feed=entry+side*365
            low=center(pairs[0])-side*390
            high=center(pairs[1])+side*390
            put(k,z,(0,feed),(x-h,feed))
            put(k,z,(x,feed+h),(x,high-h))
            put(k,z,(x+h,high),(far-h,high))
            put(k,z,(far,high+h),(far,low-h))
            put(k,z,(far-h,low),(rows[0]['span'][0],low))
    # Water also reaches the independent perimeter coolers. Tie these into the
    # first branch and use the shorter pairing if the clearance checks permit it.
    k='ChilledWater'
    groups=[rows[:1]]+[rows[j:j+2] for j in range(1,len(rows),2)]
    water=[]
    for i,g in enumerate(groups):
        if i==0:
            y=1700
            right=max(x+600 for x,_ in p['perimeter'])
            stop=max(reach(g,k),right-math.floor(math.sqrt(2350**2-(y-450)**2)))
        else:
            y=center(g)
            if len(g)==1:y=max(g[0]['y']-1800,min(entry,g[0]['y']+1800))
            avoid=[v for u,v in p['columns'] if abs(y-v)<500]
            if avoid:y=min(avoid)-530
            stop=reach(g,k)
        water.append((y,stop))
    comb(k,2700 if p['overhead'] else -505,650,water)
    return out

def bounds(item):
    k,t,x,y,z,w,d,h,_,_=item
    return (x-w/2,y-d/2,z),(x+w/2,y+d/2,z+h)
def gaps(a,b):
    lo,hi=bounds(a);p,q=bounds(b)
    return tuple(max(x-v,y-u) for x,u,y,v in zip(lo,hi,p,q))
def audit(p,solids):
    links={a[1]:set() for a in solids if a[0] in SECTIONS}
    errors=[];clearance=1e6
    for a,b in combinations(solids,2):
        gap=gaps(a,b)
        if max(gap)<-1e-5:errors.append(('clash',a[1],b[1]))
        if a[0]==b[0] and a[0] in SECTIONS and max(gap)<1.e-5:
            links[a[1]].add(b[1]);links[b[1]].add(a[1])
        if {a[0],b[0]}=={'CableTray','Busway'}:clearance=min(clearance,max(gap))
        if {a[0],b[0]}=={'ChilledWater','PDU'} and max(gap[:2])<=0 and max(a[4],b[4])>0:errors.append(('dedicated',a[1],b[1]))
    if clearance<300:errors.append(('separation',clearance))
    mincover=1;farthest=0;lengths={};offsets={}
    for k in SECTIONS:
        items=[a for a in solids if a[0]==k]
        lengths[k]=round(sum(a[-1]['Length_mm'] for a in items))
        offsets[k]=min(abs(a[3]-p['entry']) for a in items if abs(bounds(a)[0][0])<.01)
        if offsets[k]>400:errors.append(('ingress',k))
        todo=[items[0][1]];seen=set()
        while todo:
            n=todo.pop()
            if n not in seen:seen.add(n);todo.extend(links[n])
        if len(seen)!=len(items):errors.append(('disconnect',k))
        for a in items:
            lo,hi=bounds(a)
            if lo[2]<-p['plenum'] or (hi[2]>-55 and (lo[2]<2600 or hi[2]>p['soffit']-485.4)):errors.append(('tier',a[1]))
            if min(lo[:2])<0 or hi[0]>p['w'] or hi[1]>p['h'] or all(v>u for u,v in zip(p['notch'],hi)):errors.append(('outside',a[1]))
        for r in p['rows']:
            x0,x1=r['span']
            cov=max([0]+[max(0,min(x1,bounds(a)[1][0])-max(x0,bounds(a)[0][0]))/(x1-x0) for a in items
                         if a[-1]['Axis']=='X' and abs(a[3]-r['y'])<=2500])
            mincover=min(cov,mincover)
            if cov<.80:errors.append(('coverage',k,r['name'],cov))
        if k=='ChilledWater':
            for unit in (a for a in solids if a[0]=='CRAH'):
                distances=[math.hypot(*(max(l-x,0,x-h) for x,l,h in zip(unit[2:4],*bounds(b)))) for b in items]
                farthest=max(farthest,min(distances))
    if farthest>2500:errors.append(('reach',farthest))
    if errors:raise ValueError(errors[:8])
    return dict(min_cover=round(mincover,4),max_crah_mm=round(farthest),tray_power_mm=round(clearance,1),
                entry_offsets_mm=offsets,length_mm=lengths,total_mm=sum(lengths.values()))


"""Route-dependent feeder sizing, sweep checks and optimal segmentation for a simulated study."""
import math,re,copy,itertools
import openpyxl,pymupdf
from feeder_check import current
from math import dist,ceil,atan2,degrees
from collections import defaultdict
BORED=('HDD','JB','JS')
INDOOR=('RMC','EMT','TRAY-EN','TRAY-LD')
def steps(segs):
    return [(tuple(a),tuple(b),s) for s in segs for a,b in zip(s['points'],s['points'][1:]) if dist(a,b)>1.e-6]
def turn(a,b,c):
    u,v=b[0]-a[0],b[1]-a[1]
    x,y=c[0]-b[0],c[1]-b[1]
    return atan2(abs(u*y-v*x),u*x+v*y)
def point(a,b,t):
    return tuple(x+(y-x)*t for x,y in zip(a,b))
def nextval(values,x):return min(v for v in values if v>=x)
def nearest(holes,p):return min(holes,key=lambda c:dist(c,p))
class Design:
    def __init__(self,root,inputs):
        def text(pat):
            with pymupdf.open(current(root,pat)) as d:return ' '.join(' '.join(p.get_text() for p in d).split())
        def book(pat):
            w=openpyxl.load_workbook(current(root,pat),read_only=True,data_only=True)
            v={s.title:list(s.values)[5:] for s in w}
            w.close()
            return v
        g=next(iter(book('30*/*xlsx').values()))
        self.rho={(x[1],x[2]):x[5] for x in g if str(x[0]).startswith('B-')}
        self.w=book('40*/cable/*.xlsx')
        data=text('40*/cable/TD*pdf')
        self.phys={k:(float(a.replace(',','')),float(b),float(c)) for k,a,b,c in re.findall(
            r'(\S+ (?:AWG|kcmil)) [\d.]+ ([\d,]+) ([\d.]+) ([\d.]+) [\d.]+',data)}
        self.press=float(re.search(r'bearing pressure: (\d+) lb/ft',text('40*/cable/SUB*pdf'))[1])
        q=text('50*/Supplier*')
        self.dims={(s,int(v)):(float(od),float(i)) for s,v,od,i in re.findall(
            r'(PVC Type EB-20|PVC Schedule 40|HDPE SDR 11|Rigid galvanized steel|EMT) (\d) ([\d.]+) ([\d.]+)',q)}
        self.acsr={str(r[0]):r[5] for r in self.w['ACSR'] if r[0] and isinstance(r[5],(float,int))}
        assert len(self.phys)==8 and len(self.dims)==10 and self.rho
        self.tables={s:{tuple(r[:-1]):r[-1] for r in self.w[s] if r[0]} for s in ['Air','Ductbank','Direct_Burial','Single_Conduit_in_Earth']}
        self.ambient={r[0]:r[2] for r in self.w['Earth_Ambient_Correction']}
        self.depth={r[0]:dict(zip((30,48,72,120,180),r[1:])) for r in self.w['Depth_Correction_Ductbank']}
        self.findings=[]
        for issue in inputs['issue_conflicts']:
            if 'diagram' in issue:
                self.findings.append(dict(document='E-001 Rev B',location=issue['item']+' phase pickup',defect='One-line %.0f A vs settings %.0f A'%(issue['diagram'],issue['used']),correction='Use %.0f A per '%issue['used']+issue['basis']))
            else:self.findings.append(dict(document='TD-15AL-133 Rev 3',location='4.2',defect='Catalog %.0f vs approved %.0f lb/ft'%(issue['catalogue'],issue['used']),correction='Use approved %.0f lb/ft per '%issue['used']+issue['basis']))
        self.register=[dict(document=d,clause=c,requirement=req,value=v,applies_to=a) for d,c,req,v,a in [
           ('PCSFA-IEDS Rev 3','2.1–2.4','Three single-core shielded aluminum conductors per set. Rate at phase pickup and check full breaker-failure duty on each set.','133% XLPE, MV-105, minimum 1/0 AWG','All'),
           ('PCSFA-IEDS Rev 3','4.6','Minimum along route excluding short bored crossings. Count occupied ducts.','25% max exclusion, 25 C earth, 40 C air','All'),
           ('GEO-24-0117','Table 3 and Appendix C','Use the closest field reading at 3 ft','C-cm/W rounded up to table bin','Underground'),
           ('TD-15AL-133 Rev 3','Ampacity Notes 5–8','Next larger bin without interpolation. Multiply ambient and bank depth corrections.','90 C conductor','All'),
           ('TD-15AL-133 Rev 3','4.1, 4.3–4.9','Check three conductors, capstan tension both ways and outgoing bend pressure.','100 lb initial, no D/d 2.8–3.2, max 40% fill, reel 2500 ft','Pulls'),
           ('SUB-33 71 02-07 approved','Letter 1–3','Limit bend pressure and eye load','%g lb/ft, lesser of 10000 lb and 0.012 x circular mils'%self.press,'Pulls'),
           ('UFC 3-550-01 Change 3','3-11.2.2, App B','Provide empty primary ducts and check HDPE fill','1/3 of bank empty minimum, 30% bore fill limit','Site'),
           ('UFC 3-550-01 Change 3','3-11.5.5, 3-11.6','Site access around manholes, justify spacing by pulls','50 ft paving, 200 ft fueling, 600 ft max separation, 200 ft to risers and transformers','Site'),
           ('PCSFA-IEDS Rev 3','4.10, 4.11, 5.3','Allow tangent distance at bends, limit indoor elbows','25 ft sweep, 36 in equipment elbow, 270 deg between indoor pulls','All')]]
    def conditions(self,segs):
        ug=sum(s['length_ft'] for s in segs if s['method']!='OH')
        bore=sum(s['length_ft'] for s in segs if s['method'] in BORED)
        result=set()
        for a,b,s in steps(segs):
            m=s['method']
            if m=='OH' or (m in BORED and bore<=ug*.25):continue
            if m in INDOOR:result.add((m,0,0));continue
            # Voronoi intervals on a chord. Endpoints and bisectors partition the segment.
            cuts={0,1}
            for h,j in itertools.combinations(self.rho,2):
                d=dist(a,h)**2-dist(a,j)**2
                e=dist(b,h)**2-dist(b,j)**2
                if d*e<0:cuts.add(d/(d-e))
            ts=sorted(cuts)
            rho=max(self.rho[nearest(self.rho,point(a,b,(x+y)/2))] for x,y in zip(ts,ts[1:]))
            result.add((m,nextval((60,90,120,150),rho),nextval((30,48,72,120,180),s['cover_in'])))
        return sorted(result)
    def amp(self,k,n,lf,condition):
        m,r,d=condition
        if m in INDOOR:return self.tables['Air'][k,'covered tray' if 'TRAY' in m else 'conduit in air',40]
        if m=='DB':v=self.tables['Direct_Burial'][k,r,lf,30,20]
        elif m in BORED or m=='UE':v=self.tables['Single_Conduit_in_Earth'][k,r,d,lf,20]
        else:v=self.tables['Ductbank'][k,nextval((1,2,3,4,6),n),r,lf,30,20]*self.depth[k][d]
        return v*self.ambient[k]
    def size_options(self,row,segs):
        cond=self.conditions(segs)
        for size in list(self.phys)[list(self.phys).index(row['minimum_for_fault_only']):]:
            area,od,w=self.phys[size]
            for n in range(1,7):
                amp,limit=min((self.amp(size.split()[0],n,row['load_factor_pct'],c),c) for c in cond)
                if n*amp<row['phase_pickup_a']:continue
                layouts={}
                for m in {s['method'] for s in segs}:
                    if m in ('DB','OH'):continue
                    key={'CE':'PVC Type EB-20','UE':'PVC Schedule 40','HDD':'HDPE SDR 11','EMT':'EMT'}.get(m,'Rigid galvanized steel')
                    for nominal in ([4] if m=='EMT' else [5] if m in INDOOR else [5,6]):
                        OD,ID=self.dims[key,nominal]
                        ratio=ID/od
                        if m!='EMT' and (2.8<=ratio<=3.2 or 300/ratio**2>(30 if m=='HDD' else 40)):continue
                        count=n if m in INDOOR else ceil(n*1.5)
                        if any(s['method']=='HDD' for s in segs):count=2*ceil(count/2)
                        if count>6:continue
                        rows=2 if count in (4,6) else 1
                        layouts[m]=(rows,count//rows,nominal,count-n,ID)
                        break
                    if m not in layouts:break
                else:
                    yield size,n,amp,limit,layouts
                    break
    def plans(self,row,route,kind,site,legal):
        segs=route['segments']
        options=list(self.size_options(row,segs))
        # EMT and unbuildable concepts still require a budget comparison.
        for size,n,amp,condition,layout in options:
            sg=copy.deepcopy(segs)
            for j,s in enumerate(sg,1):
                m=s['method']
                r,c,d,e,i=layout.get(m,(None,None,None,None,0))
                s.update(duct_rows=r,duct_cols=c,duct_size_in=d,spare_ducts=e,id_in=i,seg_no=j,item_id=row['item'])
                s['route']='; '.join('%.6f,%.6f'%tuple(p) for p in s['points'])
            wire=None
            if kind=='OH':
                wire=next((k for k,v in self.acsr.items() if v>=row['phase_pickup_a']),list(self.acsr)[-1])
            item=dict(item_id=row['item'],type=kind,recommended_type=kind,cable_size=size,sets=n,overhead_conductor=wire,
                      design_current_a=row['phase_pickup_a'],ampacity_per_set_a=amp,route_length_ft=sum(s['length_ft'] for s in sg),limit=condition)
            structures,pulls,flags=self.partition(row,item,sg,site,legal)
            yield item,sg,structures,pulls,flags
    def pull(self,legs,size,start,end):
        area,od,w=self.phys[size]
        def evaluate(path,first,last):
            t=100.;maxp=0;angle=0.;jam=math.inf;fill=0.;slack=0;errors=[]
            for j,(a,b,s) in enumerate(path):
                m=s['method']
                f={'CE':.35,'UE':.35,'HDD':.30,'TRAY-EN':.15,'TRAY-LD':.15,'DB':.15}.get(m,.4)
                D=s['id_in'] or 6
                ratio=D/od
                jam=min(jam,ratio);fill=max(fill,300/ratio**2)
                tri=ratio<2.8
                wc=(1-(od/(D-od))**2)**-.5 if tri else 1+4/3*(od/(D-od))**2
                coeff=wc/2 if tri else (3*wc-2)/3
                def bend(theta,r):
                    nonlocal t,maxp,angle
                    angle+=theta
                    t*=math.exp(wc*f*theta)
                    maxp=max(maxp,t*coeff/r)
                if j==0 and first:bend(math.pi/2,3)
                t+=wc*f*3*w*dist(a,b)
                if j+1<len(path):
                    theta=turn(a,b,path[j+1][1])
                    r=(2 if 'TRAY' in m else 3) if m in INDOOR else 25
                    tangent=r*math.tan(theta/2)
                    if theta>1e-6:bend(theta,r)
                else:
                    tangent=0
                    if last:bend(math.pi/2,3)
                if slack+tangent>dist(a,b)+1e-4:errors.append('sweep')
                slack=tangent
            if maxp>self.press:errors.append('swbp')
            if t>min(.012*area,10000):errors.append('eye')
            if m in INDOOR and degrees(angle)>270.0001:errors.append('rotation')
            return t,maxp,jam,fill,errors
        left=evaluate(legs,start,end)
        right=evaluate([(b,a,s) for a,b,s in reversed(legs)],end,start)
        best=min(left,right,key=lambda z:z[:2])
        return dict(length_ft=sum(dist(a,b) for a,b,s in legs),max_tension_lb=best[0],max_sidewall_lb_per_ft=best[1],
                  jam_ratio=best[2],fill_pct=best[3],reverse=best is right,flags=best[4])

    def partition(self,row,item,sg,site,legal):
        import mv_routes as routes
        size=item['cable_size']
        structs=[];pulls=[];flags=[]
        for s in sg:
            m=s['method']
            if m not in ('CE','UE','DB'):continue
            if m=='DB':h=2.155*self.phys[size][1]
            else:
                od=self.dims['PVC Type EB-20' if m=='CE' else 'PVC Schedule 40',s['duct_size_in']][0]
                h=(od+3)*s['duct_rows']-3+(6 if m=='CE' else 0)
            depth=(s['cover_in']+h+3)/12
            q=point(*s['points'],.5)
            s['soil_type'],s['dewatering']=routes.soil(site['logs'][nearest(site['logs'],q)],depth)
            s['protective_system']='box' if depth>=5 else 'none'
        def structure(q,kind,**extra):
            key=item['item_id']+'-S%02d'%(len(structs)+1)
            structs.append(dict(item_id=item['item_id'],kind=kind,x_ft=q[0],y_ft=q[1],structure_id=key,protective_system='box' if kind=='MH' else 'none',slope_h_per_v=0,**extra))
            return key
        def log(a,b,v):
            flags.extend(v['flags'])
            if v['reverse']:a,b=b,a
            pulls.append(dict(v,item_id=item['item_id'],pull_id=item['item_id']+'-P%02d'%(len(pulls)+1),from_id=a,to_id=b))
        legs=steps(sg)
        if item['type'] in INDOOR:
            log('START','END',self.pull(legs,size,True,True))
            return structs,pulls,flags
        overhead=[(a,b) for a,b,s in legs if s['method']=='OH']
        poles={}
        if overhead:
            pts=[overhead[0][0]]+[b for a,b in overhead]
            roads=[site['paving'][i] for i in (0,1,4)]
            from mv_takeoff import _clip
            for idx,p in enumerate(pts):
                end=idx in (0,len(pts)-1)
                angle=0 if end else degrees(turn(pts[idx-1],p,pts[idx+1]))
                guy=1 if end else (2 if angle>60 else int(angle>5))
                tall=any(_clip(a,b,r) for a,b in overhead if p in (a,b) for r in roads)
                poles[p]=structure(p,'RISER_POLE' if end else 'POLE',pole_height_ft=50 if tall else 45,guys=guy,dead_end='Y' if end or angle>60 else 'N')
        for oh,g in itertools.groupby(legs,lambda l:l[2]['method']=='OH'):
            if oh:continue
            group=list(g);left=group[0][0];right=group[-1][1]
            start=poles.get(left,'START');end=poles.get(right,'END')
            if item['type']=='DBC':continue
            # Nodes at permitted manholes. Dynamic program minimizes structures then peak utilization.
            section=[];pos=[0];stations={0}
            for a,b,s in group:
                k=ceil(dist(a,b)/15) if s['method'] in ('CE','UE') else 1
                for n in range(k):
                    x,y=point(a,b,n/k),point(a,b,(n+1)/k)
                    section.append((x,y,s))
                    pos.append(pos[-1]+dist(x,y))
                    if s['method'] in ('CE','UE') and legal(site,y):stations.add(len(section))
            stop=len(section);stations.add(stop)
            terminal_a=start!='START' or row['a'].startswith('TX-')
            terminal_b=end!='END' or row['b'].startswith('TX-')
            def interval(i,j):
                pieces=[]
                for a,b,s in section[i:j]:
                    if pieces and pieces[-1][2] is s:pieces[-1]=(pieces[-1][0],b,s)
                    else:pieces.append((a,b,s))
                return self.pull(pieces,size,i==0,j==stop)
            best={0:((0,0,0),[])}
            for j in sorted(stations-{0}):
                choices=[]
                for i,((issues,hops,peak),path) in best.items():
                    length=pos[j]-pos[i]
                    if length>600.0001 or length<10:continue
                    if not i and j==stop and (terminal_a or terminal_b):continue
                    if ((not i and terminal_a) or (j==stop and terminal_b)) and length>200.0001:continue
                    v=interval(i,j)
                    ratio=max(v['max_tension_lb']/min(.012*self.phys[size][0],10000),v['max_sidewall_lb_per_ft']/self.press)
                    choices.append(((issues+len(v['flags']),hops+1,max(peak,ratio)),path+[(j,v)]))
                if choices:best[j]=min(choices,key=lambda x:x[0])
            if stop not in best:
                flags.append('access spacing')
                log(start,end,interval(0,stop))
                continue
            for j,v in best[stop][1]:
                key=end if j==stop else structure(section[j-1][1],'MH')
                log(start,key,v);start=key
        return structs,pulls,flags

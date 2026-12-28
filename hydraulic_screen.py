"""Simulation-only first-stage engineering screen. No site authorization, fleet booking or field instructions."""
from circuit_index import circuits,labels,rows
from pathlib import Path
from itertools import combinations
import math,re,sys,json,zipfile
import xml.etree.ElementTree as et
import pypdf
GPM=60*1728/231
def water_loss(q,d,L,k,rough,nu):
    v=q/GPM/(math.pi*d*d/4)
    re=v*d/nu
    if re<2000:f=64/re
    else:
        x=7.0
        for _ in range(50):
            y=-2.*math.log10(rough/(3.7*d)+2.51*x/re)
            if abs(x-y)<1.e-11:break
            x=y
        else:raise ValueError('friction convergence')
        f=x**-2
    return dict(fps=v,re=re,darcy=f,loss_ft=f*(L/d+k)*v**2/(2*32.174))
def curve_at(curve,q):
    for (a,b),(c,d) in zip(curve,curve[1:]):
        if a<=q<=c:return b+(d-b)*(q-a)/(c-a)
    return None
def source(root):
    def one(p):
        f,=root.glob(p)
        if f.is_symlink():raise ValueError('link')
        return f
    def doc(p):
        with zipfile.ZipFile(one(p)) as z:
            idx=et.fromstring(z.read('word/document.xml'))
            return [' '.join(''.join(t.text or '' for t in x.findall('.//{*}t')).split()) for x in idx.findall('.//{*}p')]
    def pages(p):
        reader=pypdf.PdfReader(str(one(p)))
        for i,page in enumerate(reader.pages):yield i+1,page.extract_text()
    def number(pat,text):
        m=re.search(pat,text,re.I)
        if not m:raise ValueError(pat)
        return float(m[1])
    steel=doc('specs/23_21_16*')
    rough={k:float(next(l for l in steel if l.startswith(name)).split()[-1]) for k,name in {
        'CS':'Carbon steel, new','GALV':'Galvanized steel, new','CU':'Copper, drawn','hose':'Temporary lay-flat flush hose'}.items()}
    spec=' '.join(doc('specs/23_25_16*'))
    nu=number(r'kinematic viscosity ([\d.eE+-]+) ft2/s',spec)
    fast=number(r'namely ([\d.]+) ft/s for any circuit',spec)
    slow=number(r'and ([\d.]+) ft/s otherwise',spec)
    for page,t in pages('standards/UFC_3-230*'):
        txt=' '.join(t.split())
        if 'keep foulants in suspension' in txt and 'feet per second' in txt:
            base=number(r'water velocity \(([\d.]+) feet per second',txt)
            break
    else:raise ValueError('suspension velocity')
    elevations={}
    for path in sorted(root.glob('drawings/M-ISO*RevC.dxf')):
        current=None
        for a,x,y,n in labels(path):
            if a!='G-NOTE':continue
            if re.match(r'^C\d+ PCW',n):current=n.split()[0]
            pair=re.search(r"(TIE-IN|HIGH POINT) EL\. ([+-])(\d+)'-([\d.]+)",n)
            if pair:
                z=(int(pair[3])+float(pair[4])/12)*(-1 if pair[2]=='-' else 1)
                if pair[1]=='TIE-IN':start=z
                else:
                    if not current or current in elevations or 'AV-'+current+'-' not in n:raise ValueError('ISO tie')
                    elevations[current]=dict(ft=z-start,doc=path.name)
                    current=None
    pumps={}
    for i in (1,2):
        t=next(pages(f'vendor_data/VD-0{i}*'))[1]
        model=re.search(r'FS-\d+',t)[0]
        curve=[tuple(map(float,m)) for m in re.findall(r'(?m)^[ \t]*(\d+)[ \t]+(\d+)[ \t]*$',t)]
        if len(curve)<3 or curve[0][0]!=0 or curve!=sorted(curve):raise ValueError('pump')
        pumps[model]=dict(curve=curve,diam=number(r'hose connection\s+([\d.]+) in',t)/12,
            kw=number(r'connected load\s+([\d.]+) kW',t),rate=number(r'rental rate\s+\$([\d.]+)',t))
    delivery=' '.join(doc('site/SI-05*'))
    units=sorted(set(re.findall(r'FS-\d+-[A-Z]',delivery)))
    if len(units)!=3:raise ValueError('fleet')
    late=re.search(r'(FS-\d+-[A-Z]) will be delivered .*?hour (\d+)',delivery)
    fleet={name:dict(pumps[name.rsplit('-',1)[0]],available=int(late[2]) if name==late[1] else 0) for name in units}
    t=' '.join(next(pages('vendor_data/VD-05*'))[1].split())
    hose=number('supply plus return ([0-9.]+) ft',t)
    strain=number('drop, clean ([0-9.]+) ft',t)
    rated=number('rated flow of ([0-9.]+) gpm',t)
    plant={x['A']:x for x in list(rows(one('schedules/M-602*RevC.xlsx')))[1:]}
    return dict(rough=rough,nu=nu,fast=fast,slow=slow,base=base,ref_page=page,elevations=elevations,fleet=fleet,
                hose=hose,strain=strain,rated=rated,plant=plant)
def assess(v,k,s):
    fast=any(re.search('plate-and-frame|cold-plate',s['plant'][item['tag']]['B'],re.I) for item in v['plant'])
    floor=max(s['fast' if fast else 'slow'],s['base'])
    limiting=max(v['legs'],key=lambda line:line['n']*line['id_in']**2)
    area=math.pi*(limiting['id_in']/24)**2*limiting['n']
    flow=math.ceil(floor*GPM*area*10)/10
    test={}
    for line in v['legs']:
        x=water_loss(flow/line['n'],line['id_in']/12,line['ft'],line['ld'],s['rough'][line['material']],s['nu'])
        x['main']=line['n']==1
        if x['fps']<floor:raise ValueError('insufficient flow')
        test[line['line']]=x
    lift=s['elevations'][k]['ft']
    fixed=sum(m['loss_ft'] for m in test.values() if m['main'])+lift
    isolated=[];in_path=[]
    for item in v['plant']:
        tag=item['tag']
        if item['can_bypass']:
            isolated.append(tag);continue
        in_path.append(tag)
        u=s['plant'][tag]
        dp=float(u['F'])*(flow/float(u['G']))**2
        if dp>float(u['H']):raise ValueError(('component differential',tag,dp))
        fixed+=dp
    ok=[];discard=[]
    for n in (1,2,3):
        for ids in combinations(s['fleet'],n):
            q=flow/n
            units=[]
            for name in ids:
                u=s['fleet'][name];available=curve_at(u['curve'],q)
                loss=water_loss(q,u['diam'],s['hose'],0,s['rough']['hose'],s['nu'])
                need=fixed+loss['loss_ft']+s['strain']*(q/s['rated'])**2
                if available is None or need>available:
                    discard.append(dict(units=list(ids),failed=name,need_ft=need,available_ft=available));break
                units.append(dict(name=name,share_gpm=q,need_ft=need,available_ft=available,reserve_ft=available-need))
            else:ok.append(dict(units=units,available_h=max(s['fleet'][i]['available'] for i in ids),kw=sum(s['fleet'][i]['kw'] for i in ids)))
    return dict(lift_ft=lift,source=s['elevations'][k]['doc'],target_fps=floor,flow_gpm=flow,limiting_line=limiting['line'],
                all_lines=test,common_head_ft=fixed,bypass_assumption=isolated,retained=in_path,pass_duty=ok,failed_duty=discard)

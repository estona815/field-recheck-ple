"""Reconcile current P&ID panels against valve, line and equipment schedules.
Geometry in DXF sheet space assigns tags to panels. No inference from line-number prefixes.
"""
import sys,zipfile,re,json,math,hashlib,xml.etree.ElementTree as et
from pathlib import Path

def rows(path):
    with zipfile.ZipFile(path) as z:
        if z.testzip():raise ValueError(path.name)
        shared=[]
        if 'xl/sharedStrings.xml' in z.namelist():
            shared=[''.join(t.text or '' for t in x.findall('.//{*}t')) for x in et.fromstring(z.read('xl/sharedStrings.xml'))]
        tree=et.fromstring(z.read('xl/worksheets/sheet1.xml'))
        for row in tree.findall('.//{*}row'):
            obj={}
            for cell in row.findall('{*}c'):
                raw=cell.findtext('{*}v','')
                if cell.get('t')=='s':raw=shared[int(raw)]
                if cell.get('t')=='inlineStr':raw=''.join(t.text or '' for t in cell.findall('.//{*}t'))
                obj[re.sub('[0-9]','',cell.get('r'))]=raw.strip()
            yield obj

def labels(path):
    text=path.read_text(encoding='utf-8-sig').splitlines()
    it=iter(text);active=False;tag=None
    for code,v in zip(it,it):
        code=code.strip()
        if code=='2' and v=='ENTITIES':
            active=True;continue
        if not active:continue
        if code=='0':
            if tag:yield tag['8'],float(tag['10']),float(tag['20']),tag['1'].strip()
            tag={} if v=='TEXT' else None
            if v=='ENDSEC':return
        elif tag is not None:tag[code]=v

def circuits(root):
    digests={}
    def one(pattern):
        a,=[x for x in root.glob(pattern) if 'SUPERSEDED' not in x.name and not x.is_symlink()]
        digests[a.name]=hashlib.sha256(a.read_bytes()).hexdigest()
        return a
    def schedule(n):
        sheet=list(rows(one('schedules/M-'+n+'_*_RevC.xlsx')))
        m={a['A']:a for a in sheet[1:]}
        if len(m)!=len(sheet)-1:raise ValueError('duplicate identifier')
        return m
    pipes,equip,valves=[schedule(n) for n in ('601','602','603')]
    out={}
    for k,v in valves.items():
        row=out.setdefault(v['D'],dict(sheet=v['C'],description=v['E'],ties=[],legs=[],plant=[]))
        if v['C']!=row['sheet'] or v['E']!=row['description']:raise ValueError('inconsistent valve pair')
        row['ties'].append(k)
    def clean(s):return re.sub('[^A-Z0-9]','',s.upper())
    for drawing in sorted({v['sheet'] for v in out.values()}):
        source=one('drawings/'+drawing+'_*RevC*.dxf')
        text=list(labels(source))
        if not any(a=='G-TBLK' and t.startswith('REV C ') and 'ISSUED FOR CONSTRUCTION' in t for a,x,y,t in text):
            raise ValueError('revision')
        pins={t:(x,y) for a,x,y,t in text if a=='P-TIEIN'}
        tie_pairs=[]
        for ref,v in out.items():
            if v['sheet']!=drawing:continue
            if len(v['ties'])!=2 or any(k not in pins for k in v['ties']):raise ValueError('terminal mismatch')
            left=min(pins[k][0] for k in v['ties'])
            headers=[(x,t) for a,x,y,t in text if a=='G-NOTE' and t.startswith('PCW ') and x<=left and y>0]
            start,desc=max(headers)
            if clean(v['description'])!=clean(desc):raise ValueError(('panel title mismatch',ref,desc,v['description']))
            tie_pairs.append((start,ref))
        if sorted(pins)!=sorted(k for ref in out if out[ref]['sheet']==drawing for k in out[ref]['ties']):raise ValueError('unallocated valve')
        for a,x,y,t in text:
            if a not in ('P-LINE-TAG','P-EQUIP-TAG'):continue
            _,ref=max((u,v) for u,v in tie_pairs if u<=x)
            item=out[ref]
            if a=='P-EQUIP-TAG':
                q=equip.pop(t)
                if q['C']!=drawing:raise ValueError('equipment drawing')
                item['plant'].append(dict(tag=t,gal=float(q['D']),can_bypass=q['L'].startswith('Full-size')))
            else:
                m=re.fullmatch(r'([\d.]+)"-PCW-(\d+)-(\w+)(?: \(x(\d+)\))?',t)
                if not m:raise ValueError('line format '+t)
                size,tag,metal,legs=m.groups();v=pipes.pop(tag)
                if v['B']!=drawing or int(v['I'])!=int(legs or 1) or float(v['D'])!=float(size):
                    raise ValueError(('schedule mismatch',tag))
                inside=float(v['G']);length=float(v['H']);count=int(v['I'])
                gal=math.pi*(inside/2)**2*(length*12)*count/231
                item['legs'].append(dict(line=tag,nominal=float(size),id_in=inside,material=metal,ft=length,n=count,ld=float(v['J']),gal=gal))
    if equip or pipes:raise ValueError('unplaced components')
    for ref,item in out.items():
        if not item['legs']:raise ValueError('empty circuit')
        item['pipe_gal']=sum(q['gal'] for q in item['legs'])
        item['equipment_gal']=sum(q['gal'] for q in item['plant'])
        item['system_gal']=item['pipe_gal']+item['equipment_gal']
    return dict(sources=digests,circuits=out)


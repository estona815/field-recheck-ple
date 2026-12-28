"""Parse the participant issue set for a simulated conveyance study. No field authorization."""
import json,sys,hashlib,re,math,itertools,zipfile
from pathlib import Path
import pymupdf as pdf
import ezdxf,openpyxl
def current(root,pattern):
    f,=root.glob(pattern)
    assert f.is_file() and not f.is_symlink() and not any(x in f.parts for x in ('archive','superseded'))
    return f
def coordinates(file,indoor):
    drawing=ezdxf.readfile(file)
    if drawing.units!=2:raise ValueError('feet required')
    layer='EQUIP' if indoor else 'TERMINALS'
    site=[v for v in drawing.modelspace() if v.dxf.layer==layer]
    def xy(v):return [float(v.x),float(v.y)]
    spans=[]
    for v in site:
        if v.dxftype()=='LINE':spans.append([xy(v.dxf.start),xy(v.dxf.end)])
        if v.dxftype()=='CIRCLE' and indoor:spans.append([xy(v.dxf.center)]*2)
        if v.dxftype()=='POINT':spans.append([xy(v.dxf.location)]*2)
    nodes={}
    for v in site:
        if v.dxftype()!='TEXT':continue
        title=v.dxf.text
        words=title.split()
        key=words[0]
        if 'STUB-OUT' in title:key='SS1-'+key
        if 'ENTRY ZONE' in title:
            if key.startswith('MSG-'):key='MB1-ER'+key[-1]
            elif key.startswith('SWG-'):key='CUP1-'+words[1][0]
            else:raise ValueError('unknown switchgear')
        if key in nodes:raise ValueError('duplicate terminal')
        def delta(seg):
            center=[sum(u)/2 for u in zip(*seg)]
            return math.dist(center,xy(v.dxf.insert))
        span=min(spans,key=delta)
        if delta(span)>10:raise ValueError('terminal offset')
        spans.remove(span)
        nodes[key]=span
    if spans:raise ValueError('unconnected terminal')
    return nodes
def thermal(clearing,ka,rating,times):
    i=next(j for j,t in enumerate(times) if t>=clearing)
    sizes=[(l,d[i]) for l,d in rating if d[i]>=ka]
    if not sizes:raise ValueError('unsupported duty')
    return dict(time_checked=times[i],minimum_for_fault_only=sizes[0][0],capacity_ka=sizes[0][1],
                alternatives_excluded_by_fault_only=len(rating)-len(sizes))
def collect(root):
    files={}
    def file(p):
        f=current(root,p)
        files[f.name]=hashlib.sha256(f.read_bytes()).hexdigest()
        return f
    def paper(s):
        with pdf.open(file(s)) as d:return '\n'.join(x.get_text() for x in d)
    refs=paper('00_admin/Transmittal*')
    assert all(v in refs for v in ['Amendment 0002','Rev D','Rev 4','Rev 3','Rev B','Approved'])
    document=paper('00_admin/RFP*Amd0002.pdf')
    items=re.findall(r'(?m)^(C\d\d)\n([A-Z0-9-]+)\n([A-Z0-9-]+)\n([A-Z0-9-]+)\n',document)
    assert len(items)==len(set(t[0] for t in items))==7
    outdoor,inside=document.split('1.4 Conveyance types')[1].split('Each type is evaluated')[0].split('Item C05:')
    types=[[w for w in re.findall(r'([A-Z]{2,}(?:-[A-Z]+)?) \(',v)] for v in (outdoor,inside)]
    assert list(map(len,types))==[5,4]
    policy=' '.join(paper('10_criteria/installation/*Rev3.pdf').split())
    assert 'current protective device settings schedule, which governs over device ratings' in policy
    assert 'approved project submittals, which govern over manufacturers' in policy
    assert 'full available fault current' in policy and 'equal to or next longer' in policy
    mission1,mission2,mission,normal=re.search(r'Mission feeders (\w+) and (\w+) from SS-1: (\d+) %. All other feeders: (\d+) %',policy).groups()
    settings=openpyxl.load_workbook(file('40_electrical_data/Protect*RevD.xlsx'),read_only=True,data_only=True)
    table=[r for r in settings.active.values if any(r)];settings.close()
    assert 'Revision D' in table[2][0] and table[4][6]=='Phase pickup (A)'
    design={row[0]:dict(phase_pickup_a=float(row[6]),fault_ka=float(row[12]),backup_s=float(row[13])) for row in table[5:] if row[0] in {a[3] for a in items}}
    one_line=paper('20_drawings/E-001*RevB.pdf')
    diagram={k:float(a) for k,a in re.findall(r'(?m)^([A-Z0-9-]+)\n51P PICKUP (\d+) A$',one_line)}
    if len(design)!=7 or design.keys()!=diagram.keys():raise ValueError('feeder reconciliation')
    lab=paper('40_electrical_data/cable/TD*pdf')
    approved=paper('40_electrical_data/cable/SUB*APPROVED.pdf')
    assert 'APPROVED - NO EXCEPTIONS TAKEN' in approved and 'supersedes the general catalogue' in approved
    read=lambda t:float(re.search(r'([\d,]+) lb/ft of\s+bend radius',t)[1].replace(',',''))
    sw_default=read(lab);sw=read(approved)
    series=lab.split('4.10 Conductor short-circuit capability.')[1].split('5. Notes')[0]
    seconds=[float(x) for x in re.findall(r'(?m)^([\d.]+) s$',series)]
    rows=re.findall(r'(?m)^(\S+ (?:AWG|kcmil))\n((?:[\d.]+\n){'+str(len(seconds))+'})',series)
    limits=[(name,list(map(float,values.split()))) for name,values in rows]
    assert seconds==sorted(seconds) and len(seconds)==4 and len(limits)==8
    ends=coordinates(file('20_drawings/C-101*Rev4*'),False)
    ends.update(coordinates(file('20_drawings/E-101*Rev2*'),True))
    assert set(ends)=={v for _,a,b,_ in items for v in (a,b)}
    results=[];findings=[]
    if sw!=sw_default:findings.append(dict(issue='catalogue vs approved bend pressure',catalogue=sw_default,used=sw,basis='IEDS 1.3, approved pulling letter §1'))
    for item,a,b,k in items:
        row=design[k]
        if row['phase_pickup_a']!=diagram[k]:
            findings.append(dict(issue='phase pickup mismatch',item=item,diagram=diagram[k],used=row['phase_pickup_a'],basis='IEDS 1.3, E-PDS-001 D'))
        def gap(i):
            p=sorted(u[i] for u in ends[a]);q=sorted(u[i] for u in ends[b])
            return max(0,p[0]-q[1],q[0]-p[1])
        results.append(dict(item=item,feeder=k,a=a,b=b,**row,load_factor_pct=int(mission if k in (mission1,mission2) else normal),
          **thermal(row['backup_s'],row['fault_ka'],limits,seconds),to_price=types[int(item=='C05')],
          geometric_floor_ft=round(math.hypot(gap(0),gap(1)),5)))
    return dict(status='participant input reconciliation only, not a selected design',rows=results,issue_conflicts=findings,
        pricing_cases=sum(len(v['to_price']) for v in results),sources=files,terminals=ends,score=None,submitted=False)

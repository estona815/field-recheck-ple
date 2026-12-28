"""Run only inside a participant session. No key material, evaluator files or network fetches."""
import tempfile,io,json,re,zipfile
from pathlib import Path
import taskbridge
from mv_book import make
from mv_estimate import estimate
COPY="""python3 - <<'MV_COPY'
import io,zipfile,pathlib
base=pathlib.Path('.')
out=io.BytesIO()
with zipfile.ZipFile(out,'w',zipfile.ZIP_DEFLATED) as z:
    for pattern in ['00_admin/*','10_criteria/installation/*Rev3.pdf','10_criteria/dod/UFS*Data*xlsx','10_criteria/usace/*Vol7*pdf','20_drawings/**/*','30_geotech/**/*','40_electrical_data/**/*','50_cost/**/*','templates/*']:
        for file in sorted(base.glob(pattern)):
            if not file.is_file() or file.is_symlink() or any(p in ('archive','superseded') for p in file.parts) or 'SUPERSEDED' in file.name:continue
            if file.suffix not in ('.pdf','.dxf','.csv','.json','.txt','.xlsx'):continue
            z.write(file,str(file))
raw=out.getvalue()
for j,offset in enumerate(range(0,len(raw),4000000)):
    name='/tmp/mv-input-%d.bin'%j
    with open(name,'xb') as f:f.write(raw[offset:offset+4000000])
    print(name)
MV_COPY"""
def unpack(raw,root):
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        if sum(x.file_size for x in z.infolist())>45_000_000:raise ValueError('participants size')
        for f in z.namelist():
            p=Path(f)
            if p.is_absolute() or '..' in p.parts or not re.fullmatch(r'[a-zA-Z0-9_./ -]+',f):raise ValueError('path')
            target=root/p;target.parent.mkdir(parents=True,exist_ok=True)
            with target.open('xb') as out:out.write(z.read(f))
def shortlist(study):
    t,ds,info=study
    groups=[[ds[x['item'],k] for k in x['to_price'] if ds[x['item'],k]['alt']['admissible']=='Y'] for x in info['rows']]
    import itertools
    entries=[]
    for choice in itertools.product(*groups):
        cost=sum(x['alt']['total_project_cost_usd'] for x in choice)
        flags=sum(len(x['flags']) for x in choice)
        entries.append(dict(index=len(entries),price_usd=round(cost,2),issues=flags,
                        methods=[x['item']['type'] for x in choice],peak_pressure=round(max(p['max_sidewall_lb_per_ft'] for x in choice for p in x['pulls']),2)))
    best=min(entries,key=lambda x:(x['issues'],x['price_usd']))
    options=entries[:3]
    if best not in options:options[-1]=best
    for i,x in enumerate(options):x['index']=i
    assert best['methods']==[x['recommended_type'] for x in t['Items']]
    return options,best
async def propose(session,decide):
    if not all(f in session.instruction.lower() for f in ('conveyance_study.xlsx','conveyance_study_report','output/submission.zip')):return
    try:
        a=await session.exec("if [ -f task.md ]; then printf '.\\n'; else find . -mindepth 2 -maxdepth 2 -type f -name task.md -exec dirname {} \\; ; fi")
        base=a['output'].strip()
        if a['exit_code'] or not re.fullmatch(r'\.(?:/[A-Za-z0-9_-]+)?',base):raise ValueError('workspace')
        prefix='' if base=='.' else base[2:]+'/'
        dest=prefix+'output/submission.zip'
        a=await session.exec('cd '+base+' && cat task.md && test ! -e output/submission.zip')
        if a['exit_code'] or a.get('truncated') or 'conveyance_study.xlsx' not in a['output']:raise ValueError('index')
        a=await session.exec('cd '+base+' && '+COPY)
        names=a['output'].strip().splitlines()
        if a['exit_code'] or not 0<len(names)<=6 or names!=['/tmp/mv-input-%d.bin'%j for j in range(len(names))]:raise ValueError('part count')
        data=b''.join([await session.read_file(n) for n in names])
        with tempfile.TemporaryDirectory(prefix='convey-') as tmp:
            root=Path(tmp);unpack(data,root)
            study=estimate(root)
            choices,best=shortlist(study)
            blob=make(root,study)
            await session.write_file(dest,blob)
            vote=await decide(json.dumps(dict(objective='Require zero issues, pressure below 600 and minimize project cost in USD.',options=choices)))
            match=re.fullmatch(r'\s*(?:[Oo]ption\s*)?([0-2])\s*\.?\s*',vote)
            good=bool(match and int(match[1])==best['index'])
            await session.log('Conveyance selection '+str(best['index'])+(' as ranked' if good else ' by feasibility guard')+' '+json.dumps(choices))
            if await session.read_file(dest)!=blob:raise ValueError('readback')
            return 'Prepared a study workbook and report at '+dest+'. Screened '+str(len(study[1]))+' alternatives. Verify subsurface conflicts, access, pull geometry and subsurface conditions before releasing a design for construction.'
    except Exception as e:
        await session.log('Conveyance proposal unsupported '+type(e).__name__+' '+str(e)[:125])

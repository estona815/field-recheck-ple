"""Inference-time tailoring from supplied project documents only."""
import tempfile,io,json,re,zipfile
from pathlib import Path
from spec_files import calculate
from spec_emergency import _inputs,_schedule
from mv_adapter import unpack
COPY="""python3 - <<'SPEC_COPY'
import io,zipfile,pathlib
base=pathlib.Path('.')
out=io.BytesIO()
with zipfile.ZipFile(out,'w',zipfile.ZIP_DEFLATED) as z:
    for pattern in ['00_contract/*','01_owner/*','10_criteria/UFC_3-520*C1.pdf','10_criteria/federal/10CFR431*xml','20_guide_specifications/*SpecsIntact/*.SEC','20_guide_specifications/*PDF/*26 51 00.pdf','30_drawings/*','40_product_data/**/*','40_studies/*','50_bim/*']:
        for file in sorted(base.glob(pattern)):
            if not file.is_file() or file.is_symlink() or any(p.startswith('_') for p in file.parts) or 'SUPERSEDED' in file.name:continue
            if file.suffix.lower() not in ('.pdf','.dxf','.csv','.json','.txt','.xlsx','.docx','.ifc','.sec','.ies','.xml'):continue
            z.write(file,str(file))
raw=out.getvalue()
for j,offset in enumerate(range(0,len(raw),4000000)):
    name='/tmp/spec-input-%d.bin'%j
    with open(name,'xb') as f:f.write(raw[offset:offset+4000000])
    print(name)
SPEC_COPY"""
def candidate_steps(root):
    data=_inputs(root)
    phases,_,simultaneous=_schedule(data)
    options=[]
    def proposal(n,peak,delay):
        options.append(dict(index=len(options),steps=n,voltage_dip=round(peak,4),recovery=round(delay,4)))
    proposal(2,simultaneous['voltage_dip_pct'],simultaneous['recovery_s'])
    proposal(len(phases),max(p['voltage_dip_pct'] for p in phases),max(p['recovery_s'] for p in phases))
    return dict(objective='Pick the fewest steps meeting BOTH limits, lowest dip on ties.',limits=dict(voltage_dip=data['vd'],recovery=data['seconds']),options=options)
async def propose(session,decide):
    if not all(f in session.instruction.lower() for f in ('design_basis.xlsx','specs/','output/submission.zip','photometric','stepload')):return
    try:
        a=await session.exec("if [ -f task.md ]; then printf '.\\n'; else find . -mindepth 2 -maxdepth 2 -type f -name task.md -exec dirname {} \\; ; fi")
        base=a['output'].strip()
        if a['exit_code'] or not re.fullmatch(r'\.(?:/[A-Za-z0-9_-]+)?',base):raise ValueError('workspace')
        prefix='' if base=='.' else base[2:]+'/'
        dest=prefix+'output/submission.zip'
        a=await session.exec('cd '+base+' && cat task.md && test ! -e output/submission.zip')
        if a['exit_code'] or a.get('truncated') or 'design_basis.xlsx' not in a['output']:raise ValueError('index')
        a=await session.exec('cd '+base+' && '+COPY)
        names=a['output'].strip().splitlines()
        if a['exit_code'] or not 0<len(names)<=6 or names!=['/tmp/spec-input-%d.bin'%j for j in range(len(names))]:raise ValueError('spec part count')
        data=b''.join([await session.read_file(n) for n in names])
        with tempfile.TemporaryDirectory(prefix='specs-') as tmp:
            root=Path(tmp);unpack(data,root)
            metrics=candidate_steps(root)
            blob,t=calculate(root)
            await session.write_file(dest,blob)
            vote=await decide(json.dumps(metrics))
            feasible=[x for x in metrics['options'] if all(x[k]<=v for k,v in metrics['limits'].items())]
            best=min(feasible,key=lambda x:(x['steps'],x['voltage_dip']))
            good=bool(re.fullmatch(r'\s*(?:[Oo]ption\s*)?'+str(best['index'])+r'\s*\.?\s*',vote))
            assert best['steps']==len(t['StepLoad'])
            await session.log('Specification selection '+str(best['index'])+(' as ranked' if good else ' by feasibility guard')+' '+json.dumps(metrics))
            if await session.read_file(dest)!=blob:raise ValueError('transfer')
            return 'Issued draft technical sections and calculations in '+dest+'. Check all findings, phase allocation, manufacturer curves, contractor submittals and field tests with the engineer of record before use.'
    except Exception as e:
        await session.log('Specification proposal unsupported '+type(e).__name__+' '+str(e)[:110])


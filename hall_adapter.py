"""Read the seven participant drawings, test a freestanding IFC build, then replace only the task stub."""
import json,re,secrets,shlex
import taskbridge
from hall_design import candidates,script

async def propose(session,decide):
    text=' '.join(session.instruction.lower().split())
    names=['A-101','A-301','A-601','A-602','E-101','M-101','F-101']
    if not all(s in text for s in ['output/solution.py','ifcopenshell','sprinkler','busway','cable tray']+[s.lower() for s in names]):return
    try:
        # Resolve relative to the evaluator-provided task workdir, including a remounted filesystem.
        dest='output/solution.py'
        stub=await session.read_file(dest)
        if b'submission stub' not in stub.lower():return
        root=dest.rsplit('output/',1)[0]
        files={n:await session.read_file(root+'input/'+n+'.png') for n in names}
        options=candidates(files)
        evidence=[a for a,_ in options]
        vote=await decide(json.dumps(dict(objective='Require min_cover >= 0.90, tray_power_mm >= 300 and max_crah_mm <= 2500. Minimize total_mm among compliant alternatives.',options=evidence)))
        m=re.fullmatch(r'\s*(?:[Oo]ption\s*)?([0-2])\s*\.?\s*',vote)
        valid=[a for a in evidence if a['min_cover']>=.90 and a['tray_power_mm']>=300 and a['max_crah_mm']<=2500]
        best=min(a['total_mm'] for a in valid)
        keep=[a['index'] for a in valid if a['total_mm']==best]
        accepted=m and int(m[1]) in keep
        idx=int(m[1]) if accepted else keep[0]
        report,data=options[idx]
        await session.log('Hall selection '+str(idx)+(' as ranked' if accepted else ' by length guard')+' '+json.dumps(evidence))
        src=script(data)
        scratch='/tmp/fitout-'+secrets.token_hex(10)
        await session.write_file(scratch+'/solution.py',src)
        test="""from pathlib import Path
import solution as s,importlib.util
file=Path('model.ifc')
s.build(s.DATA,file)
if importlib.util.find_spec('_pytest'):
    s.verify(file)
else:
    import ifcopenshell.validate as val
    log=val.json_logger()
    val.validate(str(file),log)
    if log.statements:raise ValueError('schema validation')
    print('base schema only, EXPRESS must be checked on host')
f=s.ifc.open(str(file))
assert f.schema=='IFC4' and len(f.by_type('IfcElement'))==1+len(s.DATA['solids'])
"""
        cmd='cd '+shlex.quote(scratch)+' && '+shlex.join(['python3','-B','-c',test])
        check=await session.exec(cmd,timeout_sec=275)
        await session.log('Hall validation '+str(check['exit_code'])+' '+check['output'][-240:])
        if check['exit_code'] or check['timed_out']:raise ValueError('IFC readback')
        if await session.read_file(dest)!=stub:raise ValueError('Stub changed')
        await session.write_file(dest,src)
        if await session.read_file(dest)!=src:raise ValueError('Transfer')
        return ('Saved the self-contained IFC4 generator in '+dest+'. The layout uses the ceiling section and raised floor, '
            'with insulated chilled water and split containment. Minimum single-run coverage estimate '
            +str(report['min_cover'])+'. Entry centre offsets in mm '+json.dumps(report['entry_offsets_mm'])+
            '. The plotted ingress symbol is treated as an opening. Verify set-out against survey and confirm property names before issue.')
    except (ValueError,IndexError,TypeError,KeyError,AssertionError,taskbridge.TaskError,OSError) as e:
        await session.log('Hall proposal unsupported '+type(e).__name__+' '+str(e)[:100])


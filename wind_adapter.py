"""Use the wind workflow when the required deliverables and data sources match."""
import shlex,json,re,io,zipfile,secrets
from pathlib import Path
import taskbridge
TOOLS=('wind_data', 'ortho_step', 'wind_response', 'wind_choice', 'wind_tables', 'requirements_wind', 'wind_views', 'wind_pilot', 'membrane', 'wind_package')
async def propose(session,decide):
    words=session.instruction.lower()
    if not all(w in words for w in ('lateral_schedule.xlsx','diaphragm_plan.dxf','wind','output/submission.zip')):return
    roots=set(re.findall(r"(/filesystem/[A-Za-z0-9_-]+)/output/submission[.]zip",session.instruction))
    if len(roots)!=1:return
    root=roots.pop()
    if root+'/' not in session.instruction or not root.startswith(session.workdir.rstrip('/')+'/'):return
    scratch='/tmp/wind-'+secrets.token_hex(9)
    try:
        for name in TOOLS:
            filename=name+'.py'
            await session.write_file(scratch+'/'+filename,Path(__file__).with_name(filename).read_bytes())
        async def run(args):
            command='cd '+shlex.quote(root)+' && test -f task.md && OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 python3 -B '+scratch+'/wind_package.py '+args
            res=await session.exec(command,timeout_sec=540)
            out=res['output'].replace(scratch,'<scratch>')
            await session.log('wind '+args+' '+out[-600:])
            if res['exit_code'] or res['timed_out']:raise ValueError('wind analysis failed')
            return out
        output=await run('prepare')
        pool=json.loads(next(s[8:] for s in output.splitlines() if s.startswith('OPTIONS ')))
        answer=await decide(json.dumps(dict(objective='Minimize installed cost subject to feasibility. A ratio over one is inadmissible.',candidates=pool)))
        vote=re.fullmatch(r'\s*(?:[Oo]ption\s*)?([0-9])\s*[.]?\s*',answer)
        chosen=int(vote[1]) if vote else 0
        valid=chosen<len(pool) and pool[chosen]['penalty']<=pool[0]['penalty']
        if not valid:chosen=0
        await session.log('wind model vote '+(str(chosen) if vote and valid else 'fallback 0'))
        result=await run('export '+str(chosen))
        raw=await session.read_file(scratch+'/submission.zip')
        with zipfile.ZipFile(io.BytesIO(raw)) as z:
            if z.testzip() or sorted(z.namelist())!=['calculations.pdf','constraint_register.xlsx','design_basis.md','diaphragm_plan.dxf','lateral_schedule.xlsx']:
                raise ValueError('wind package mismatch')
        dest=root+'/output/submission.zip'
        await session.write_file(dest,raw)
        if await session.read_file(dest)!=raw:raise ValueError('package readback failed')
        return 'Wrote '+dest+' and verified its ZIP, two workbooks, calculations and drawing. '+result.strip().splitlines()[-1]
    except (ValueError,TypeError,IndexError,KeyError,StopIteration,zipfile.BadZipFile,taskbridge.TaskError) as exc:
        await session.log('wind contract unsupported: '+type(exc).__name__)

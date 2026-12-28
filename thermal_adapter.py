"""Enable a calculation only when the participant describes the supported deliverables."""
import json,re,shlex,secrets,zipfile,io
from pathlib import Path
import taskbridge
from archive_contract import issue,explicit_package
TOOLS='intake conditions tower investment select_tower trace_thermal schedule_thermal dispatch_controls thermal_package'.split()
async def propose(session,decide):
    text=session.instruction
    if not all(term in text.lower() for term in ('ct_schedule_','ct_calc_','waterbalance','condenser','output/submission.zip')):return
    dest=explicit_package(text)
    root=dest.rsplit('/output/',1)[0] if dest else ''
    w=session.workdir.rstrip('/')
    if not root or (root!=w and not root.startswith(w+'/')):return
    scratch='/tmp/cooling-'+secrets.token_hex(10)
    try:
        for name in TOOLS:
            file=name+'.py'
            await session.write_file(scratch+'/'+file,Path(__file__).with_name(file).read_bytes())
        async def run(arg):
            cmd='cd '+shlex.quote(root)+' && test -f task.md && OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 python3 -B '+scratch+'/thermal_package.py '+arg
            res=await session.exec(cmd,timeout_sec=500)
            out=res['output'].replace(scratch,'<scratch>')
            await session.log('Cooling '+arg+' '+out[-480:])
            if res['exit_code'] or res['timed_out']:raise ValueError('Unsupported site or data')
            return out
        opts=json.loads(next(x[8:] for x in (await run('prepare')).splitlines() if x.startswith('OPTIONS ')))
        vote=await decide(json.dumps(dict(objective='Minimize total life cycle cost, subject to a 0.2% project-independent planning reserve at each plant for numerical uncertainty.',candidates=opts)))
        m=re.fullmatch(r'\s*(?:[Oo]ption\s*)?([0-2])\s*\.?\s*',vote)
        valid=[i for i,x in enumerate(opts) if x['utility_reserve_pct']>=.2]
        if not valid:raise ValueError('Insufficient reserve')
        i=int(m[1]) if m and int(m[1]) in valid else min(valid,key=lambda j:opts[j]['cost_USD'])
        await session.log('Cooling plan '+str(i)+(' (admissible vote)' if m and int(m[1])==i else ' (reserve guard)'))
        summary=await run(str(i))
        raw=await session.read_file(scratch+'/submission.zip')
        if issue(dest,raw):raise ValueError('Archive damaged')
        with zipfile.ZipFile(io.BytesIO(raw)) as z:
            if 'design_basis.md' not in z.namelist() or 'constraint_register.csv' not in z.namelist():raise ValueError('Missing record')
        # After a write attempt the destination may exist even if the acknowledgement was lost.
        uncertain='Cooling archive delivery unconfirmed. Inspect the destination before any retry.'
        try:
            await session.write_file(dest,raw)
            if await session.read_file(dest)!=raw:return uncertain
        except taskbridge.Cancelled:
            raise
        except Exception:
            return uncertain
        detail=summary.strip().splitlines()
        return 'Saved and checked the plant study at '+dest+'. '+(detail[-1] if detail else '')
    except (ValueError,TypeError,IndexError,KeyError,StopIteration,zipfile.BadZipFile,taskbridge.TaskError,AssertionError) as exc:
        await session.log('Cooling workflow unavailable: '+type(exc).__name__)


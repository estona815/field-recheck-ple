"""Select a foundation programme from the verified project alternatives, then transfer exact bytes."""
import hashlib,json,re,secrets,shlex
from pathlib import Path
import taskbridge
from archive_contract import explicit_package,issue

async def propose(session,decide):
    text=session.instruction
    if not all(s in text.lower() for s in ['foundation_geometry.json','constraint_register.xlsx','foundation_schedule.xlsx','ground_improvement_plan.json','output/submission.zip']):return
    dest=explicit_package(text)
    root=dest.rsplit('/output/',1)[0] if dest else ''
    w=session.workdir.rstrip('/')
    if not root or (root!=w and not root.startswith(w+'/')):return
    scratch='/tmp/foundation-'+secrets.token_hex(10)
    try:
        for name in 'pad_rfi pad_input pad_solve pad_register pad_notes pad_issue pad_check'.split():
            file=name+'.py'
            await session.write_file(scratch+'/'+file,Path(__file__).with_name(file).read_bytes())
        async def run(tool):
            cmd='cd '+shlex.quote(root)+' && test -f task.md && OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 python3 -B '+shlex.join([scratch+'/'+tool+'.py',scratch])
            result=await session.exec(cmd,timeout_sec=350)
            if result['timed_out'] or result['exit_code']:
                await session.log('Foundation readback failed at '+tool)
                raise ValueError(tool)
            return json.loads(result['output'].strip().splitlines()[-1])
        choices=await run('pad_issue')
        proof=await run('pad_check')
        if not choices or len(choices)!=len(proof):raise ValueError('Inventory')
        for q,s in zip(choices,proof):
            if q.pop('digest')!=s['digest'] or q['total_usd']!=s['total_usd']:raise ValueError('Delivery check')
            q.update(max_inches=s['worst_settlement'],distortion_fraction=s['angular_utilization'],bearing_fraction=s['bearing_utilization'])
        vote=await decide(json.dumps(dict(objective='Minimize total USD including mobilization. Reject any movement in inches, angular utilization or bearing utilization over one.',options=choices)))
        m=re.fullmatch(r'\s*(?:[Oo]ption\s*)?([0-2])\s*\.?\s*',vote)
        eligible=[q for q in choices if max(q['max_inches'],q['distortion_fraction'],q['bearing_fraction'])<=1]
        least=min(x['total_usd'] for x in eligible)
        valid=[x['index'] for x in eligible if x['total_usd']==least]
        accepted=m and int(m[1]) in valid
        i=int(m[1]) if accepted else valid[0]
        await session.log('Foundation selection '+str(i)+(' as ranked' if accepted else ' by cost guard')+' '+json.dumps(choices))
        data=await session.read_file(scratch+'/study'+str(i)+'.zip')
        if hashlib.sha256(data).hexdigest()!=proof[i]['digest'] or issue(dest,data):raise ValueError('Hash mismatch')
        if (await session.read_result(dest)).get('ok'):return
        await session.write_file(dest,data)
        if await session.read_file(dest)!=data:raise ValueError('Transfer mismatch')
        return 'Saved the geometry, improvement plan, schedule, feasibility comparison, basis and register in '+dest+'. Reviewed '+str(proof[i]['units'])+' foundations. Simulated estimate USD '+str(least)+'. For engineering review only.'
    except (ValueError,TypeError,KeyError,IndexError,taskbridge.TaskError,AssertionError) as e:
        await session.log('Foundation plan unsupported. '+type(e).__name__)
        return ('Foundation package withheld. The input, governing decisions or archive '
                'could not be reconciled. Review the source log and the independent checks.')

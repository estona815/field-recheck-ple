"""Select a voltage allocation from the verified project alternatives, then transfer exact bytes."""
import hashlib,json,re,secrets,shlex
from pathlib import Path
import taskbridge
from archive_contract import explicit_package,issue

async def propose(session,decide):
    text=session.instruction
    if not all(s in text.lower() for s in ['wire_schedule.csv','constraint_register.xlsx','calc_book.xlsx','e-621_wire_schedule.dxf','output/submission.zip']):return
    dest=explicit_package(text)
    root=dest.rsplit('/output/',1)[0] if dest else ''
    w=session.workdir.rstrip('/')
    if not root or (root!=w and not root.startswith(w+'/')):return
    scratch='/tmp/voltage-'+secrets.token_hex(10)
    try:
        for name in 'wire_inputs wire_choices wire_solve wire_book wire_issue wire_check wire_accept'.split():
            file=name+'.py'
            await session.write_file(scratch+'/'+file,Path(__file__).with_name(file).read_bytes())
        async def run(tool):
            cmd='cd '+shlex.quote(root)+' && test -f task.md && OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 python3 -B '+shlex.join([scratch+'/'+tool+'.py',scratch])
            result=await session.exec(cmd,timeout_sec=350)
            if result['timed_out'] or result['exit_code']:
                await session.log('Wire readback failed at '+tool)
                raise ValueError(tool)
            return json.loads(result['output'].strip().splitlines()[-1])
        choices=await run('wire_issue')
        proof=await run('wire_accept')
        if not choices or len(choices)!=len(proof):raise ValueError('Inventory')
        for index,(q,s) in enumerate(zip(choices,proof)):
            if q['index']!=index:raise ValueError('Incorrect alternative index')
            if q.pop('digest')!=s['digest'] or q['installed_usd']!=s['installed_usd']:raise ValueError('Delivery check')
        vote=await decide(json.dumps(dict(objective='Choose the lowest installed price with positive drop headroom and no recorded violations. Extra margin does not have a price credit.',options=choices)))
        m=re.fullmatch(r'\s*(?:[Oo]ption\s*)?([0-2])\s*\.?\s*',vote)
        eligible=[q for q in choices if q['drop_reserve_pp']>0 and q['violations']==0]
        least=min(x['installed_usd'] for x in eligible)
        valid=[x['index'] for x in eligible if x['installed_usd']==least]
        accepted=m and int(m[1]) in valid
        i=int(m[1]) if accepted else valid[0]
        await session.log('Wire allocation '+str(i)+(' as ranked' if accepted else ' by cost guard')+' '+json.dumps(choices))
        data=await session.read_file(scratch+'/study'+str(i)+'.zip')
        if hashlib.sha256(data).hexdigest()!=proof[i]['digest'] or issue(dest,data):raise ValueError('Hash mismatch')
        if (await session.read_result(dest)).get('ok'):
            return 'A wire package already exists. I left it unchanged and did not verify its contents.'
        await session.write_file(dest,data)
        if await session.read_file(dest)!=data:
            return 'The saved wire package failed readback. Do not use it.'
        return 'Saved the wire schedule, E-621, calculation ledger, design basis and register in '+dest+'. Reviewed '+str(proof[i]['circuits'])+' paths. Simulated estimate USD '+str(least)+'. For engineering review only.'
    except (ValueError,TypeError,KeyError,IndexError,taskbridge.TaskError,AssertionError) as e:
        await session.log('Cable plan unsupported. '+type(e).__name__)
        return ('Wire study incomplete. The source inputs, alternative checks or file transfer '
                'could not be reconciled. No reliable delivery is confirmed.')

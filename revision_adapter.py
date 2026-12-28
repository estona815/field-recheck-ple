"""Identify an explicit memo request. Only staged project data is used."""
import json,re,secrets,shlex,hashlib
from pathlib import Path
import taskbridge
async def propose(session,decide):
    prompt=session.instruction
    if not all(k in prompt.casefold() for k in ('street tree','landscape','tracker','memo','output/')):return
    root=session.workdir.rstrip('/')
    if not re.fullmatch(r'/(?:app|filesystem)(?:/[-_A-Za-z0-9]+)*',root):return
    base='/tmp/field-review-'+secrets.token_hex(10)
    try:
        for file in ('frontage.py','gates.py','release_note.py','read_memo.py'):
            await session.write_file(base+'/'+file,Path(__file__).with_name(file).read_bytes())
        await session.write_file(base+'/request.txt',prompt.encode())
        async def command(script,*args):
            code='cd '+shlex.quote(root)+' && OPENBLAS_NUM_THREADS=1 python -B '+shlex.join([base+'/'+script,*map(str,args)])
            result=await session.exec(code,timeout_sec=110)
            if result['exit_code'] or result['timed_out']:raise ValueError('No verified data or failed document audit')
            return result['output'].strip()
        inputfile=base+'/request.txt'
        flags=json.loads(await command('gates.py',inputfile))
        if flags['decision']!='hold':return
        # Ranking can change order of actions, never the facts or permission to issue.
        reply=await decide(json.dumps(dict(objective='Prioritize recovery of a missed review deadline while retaining the project controls.',
            evidence=flags,options=['0 Obtain written process direction first and start the technical comparison in parallel.',
            '1 Start the alternate planting design first and request formal direction in parallel.'])))
        choice=re.fullmatch(r'\s*(?:[Oo]ption\s*)?([01])\s*\.?\s*',reply)
        first=int(choice[1]) if choice else 0
        await session.log('Control sequence '+str(first)+(' chosen by model' if choice else ' selected by fallback'))
        fn=base+'/memorandum.docx'
        await command('release_note.py',inputfile,fn,first)
        proof=json.loads(await command('read_memo.py',fn))
        raw=await session.read_file(fn)
        if proof['sha256']!=hashlib.sha256(raw).hexdigest():raise ValueError('Reopen failed')
        dst=root+'/output/memorandum.docx'
        prior=await session.read_result(dst)
        if prior.get('ok'):return
        await session.write_file(dst,raw)
        if raw!=await session.read_file(dst):raise ValueError('Saved document differs')
        return 'The unsigned decision memo is in output/memorandum.docx. Keep the target conditional pending written planning direction and a coordinated water and planting update. No transmittal was made.'
    except (ValueError,KeyError,IndexError,TypeError,taskbridge.TaskError):
        await session.log('Memo conditions could not be established. Continuing with the general tools.')

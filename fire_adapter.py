"""Validate a narrowly supported furnace case from live documents or abstain."""
import io,re,secrets,json,shlex
from pathlib import Path
import taskbridge
from archive_contract import issue
async def propose(session,decide):
    s=session.instruction.lower()
    if not all(t in s for t in ['e119','validation','companion','word','output/']):return
    w=session.workdir.rstrip('/')
    if not re.fullmatch('/(?:app|filesystem)(?:/[-_A-Za-z0-9]+)*',w):return
    temp='/tmp/comparison-'+secrets.token_hex(12)
    try:
        for f in ('exposure.py','decide.py','narrative.py','memo.py','independent.py','source_check.py'):
            await session.write_file(temp+'/'+f,Path(__file__).with_name(f).read_bytes())
        async def run(file):
            r=await session.exec('cd '+shlex.quote(w)+' && OPENBLAS_NUM_THREADS=1 python -B '+temp+'/'+file,timeout_sec=95)
            if r['exit_code'] or r['timed_out']:
                await session.log('Validation tool rejected the evidence. '+r['output'][-120:].replace(temp,'<work>'))
                raise ValueError('No supported analysis')
            return r['output'].strip()
        out=json.loads(await run('source_check.py'))
        answer=await decide(json.dumps({'objective':'Choose an admissible observation as reference. A signed laboratory measurement is binding until formally superseded. Never optimize for agreement.','candidates':out}))
        vote=re.fullmatch(r'\s*(?:[Oo]ption\s*)?([0-9])\s*[.]?\s*',answer)
        valid=next(i for i in out if i['allowed'])
        await session.log('Reference vote '+('agrees' if vote and int(vote[1])==valid['index'] else 'overruled by document status'))
        save=temp+'/comparison.docx'
        await run('memo.py '+save)
        proof=json.loads(await run('independent.py '+save))
        assert proof['count_crossings']==2
        raw=await session.read_file(save)
        if issue(save,raw):raise ValueError('Bad document')
        dest=w+'/output/validation.docx'
        await session.write_file(dest,raw)
        if raw!=await session.read_file(dest):raise ValueError('Document readback mismatch')
        return 'Saved a draft comparison in output/validation.docx. '+proof['finding']+' No rating change authorized.'
    except (ValueError,TypeError,IndexError,KeyError,taskbridge.TaskError,AssertionError):
        await session.log('Unsupported evidence set. Continue with standard tools.')

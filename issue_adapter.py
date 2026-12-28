"""Use the signed-off document formats for simulation only. Recheck the staged archive before transfer."""
import json,re,hashlib,secrets,shlex
from pathlib import Path
import taskbridge
from archive_contract import explicit_package
async def propose(session,decide):
    s=session.instruction
    if not all(k in s.lower() for k in ['continuation_sheet.md','disposition_register.csv','issue_plan.csv','revision_log.csv','constraint_register.xlsx','output/submission.zip']):return
    dest=explicit_package(s)
    root=dest.rsplit('/output/',1)[0] if dest else ''
    w=session.workdir.rstrip('/')
    incomplete='Hold document corrections pending identification, backcheck and issue review.'
    uncertain='Document package write attempted. Inspect the destination before any further action.'
    if not root or (root!=w and not root.startswith(w+'/')):return incomplete
    attempted=False
    temp='/tmp/ref-check-'+secrets.token_hex(12)
    try:
        for f in ['evidence','sheet_graph','issue_policy','control_table','response_prototype','dispatch_book','book_check','issue_checks']:
            content=Path(__file__).with_name(f+'.py').read_bytes()
            if await session.write_file(temp+'/'+f+'.py',content)!=len(content):return incomplete
        async def compute(tool,*args):
            cmd='cd '+shlex.quote(root)+' && OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 python -B '+shlex.join([temp+'/'+tool+'.py',*map(str,args)])
            r=await session.exec(cmd,timeout_sec=115)
            if r['exit_code'] or r['timed_out'] or r.get('truncated'):raise ValueError('Unable to verify issue plan')
            return json.loads(r['output'].strip())
        evidence=await compute('dispatch_book')
        query=dict(objective='Choose the first check to raise with the lead engineer. Both checks remain mandatory.',
            choices=['0 Close each identity and seal exception before release.','1 Confirm a re-issue window and protect the opening date first.'],review=evidence)
        answer=await decide(json.dumps(query))
        option=re.fullmatch(r'\s*(?:[Oo]ption\s*)?([01])\s*\.?\s*',answer)
        rank=int(option[1]) if option else 0
        await session.log('First check '+str(rank)+(' as ranked' if option else ' by fallback'))
        f=temp+'/proposed.zip'
        if await compute('dispatch_book',f,rank)!=evidence:raise ValueError('Rerun mismatch')
        check=await compute('book_check',f)
        data=await session.read_file(f)
        if hashlib.sha256(data).hexdigest()!=check['sha256']:raise ValueError('Transfer mismatch')
        state=await session.read_result(dest)
        if state.get('ok') or not re.search(r'not found|no such file|enoent|does not exist',str(state.get('error','')),re.I):return incomplete
        attempted=True
        if await session.write_file(dest,data)!=len(data):return uncertain
        if await session.read_file(dest)!=data:raise ValueError('Check delivery')
        return 'Proposed review documents are in '+dest+'. Resolve the listed checker and discipline exceptions and confirm the schedule with the contracting officer before release. The drawings have not been issued or signed.'
    except taskbridge.Cancelled:
        raise
    except Exception:
        return uncertain if attempted else incomplete

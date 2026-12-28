"""Match a method-package contract by explicit deliverables. Vote among replayed plans."""
import json,re,shlex,secrets,zipfile,io,hashlib
from pathlib import Path
import taskbridge
from archive_contract import issue,explicit_package
TOOLS='lift_data frame_geometry access_geometry lift_plan sequence_search lift_design lift_register lift_report lift_replay lift_package'.split()

def select(opts, vote=None):
    """Use prices only after replay and reserve checks. Equivalent-price plans can differ in timing."""
    from math import isfinite
    keys=('time_cost','last_release','finish','crane_hours_left','stock_left_sf')
    eligible=[]
    for i,r in enumerate(opts):
        if not all(type(r.get(k)) in (int,float) and isfinite(r[k]) and r[k]>=0 for k in keys):
            raise ValueError("Invalid schedule summary")
        if r['finish']>r['last_release']:
            raise ValueError("Inconsistent release")
        # lift_package.prepare has separately checked the 1% shoring floor before rounding.
        if r['crane_hours_left']>=.5 and r['stock_left_sf']>0:
            eligible.append(i)
    if not eligible:
        raise ValueError("Planning reserve unavailable")
    floor=min(opts[i]['time_cost'] for i in eligible)
    cheap=[i for i in eligible if opts[i]['time_cost']==floor]
    def order(i):
        r=opts[i]
        return (r['last_release'],r['finish'],-r['crane_hours_left'],-r['stock_left_sf'])
    # A tie vote cannot defeat a plan that is at least as good on every secondary measure.
    choices=[i for i in cheap if not any(order(i)!=order(k) and
             all(a<=b for a,b in zip(order(k),order(i))) for k in cheap)]
    if type(vote) is int and vote in choices:
        return vote
    return min(choices,key=order)

INCOMPLETE='Review required. Verify the frame scope, issued geometry and resource limits before proceeding.'
UNCERTAIN='Review required. Inspect the attempted output before any additional write.'
def recognizes(text):
    return all(v in text.lower() for v in ('construction_sequence.csv','temporary_works.json','twp-09','output/submission.zip'))

async def propose(session,decide):
    text=session.instruction
    if not recognizes(text):return
    attempted=False
    dest=explicit_package(text)
    root=dest.rsplit('/output/',1)[0] if dest else ''
    w=session.workdir.rstrip('/')
    if not root or (root!=w and not root.startswith(w+'/')):return
    scratch='/tmp/sequence-'+secrets.token_hex(10)
    try:
        for name in TOOLS:
            file=name+'.py'
            await session.write_file(scratch+'/'+file,Path(__file__).with_name(file).read_bytes())
        cmd='cd '+shlex.quote(root)+' && test -f task.md && python3 -B '+scratch+'/lift_package.py'
        res=await session.exec(cmd,timeout_sec=90)
        out=res['output'].replace(scratch,'<scratch>')
        if res['exit_code'] or res['timed_out']:raise ValueError('Unsupported sequence or data')
        lines=out.splitlines()
        opts=json.loads(next(x[8:] for x in lines if x.startswith('OPTIONS ')))
        hashes={int(x.split()[1]):x.split()[-1] for x in lines if x.startswith('VERIFIED ')}
        if not 1<=len(opts)<=3 or len(hashes)!=len(opts):raise ValueError('Incomplete review')
        async def store(i):
            raw=await session.read_file(scratch+f'/plan{i}.zip')
            if issue(dest,raw) or hashlib.sha256(raw).hexdigest()!=hashes[i]:raise ValueError('Archive changed')
            await session.write_file(dest,raw)
            if await session.read_file(dest)!=raw:raise ValueError('Readback failed')
        vote=await decide(json.dumps(dict(objective='Allow at least 0.5 crane hours in reserve. All options passed the shoring reserve check and have identical equipment quantities. Minimize time cost. For equal costs balance earlier release and finish against crane and stock margins.',options=opts)))
        match=re.fullmatch(r'\s*(?:[Oo]ption\s*)?([0-2])\s*\.?\s*',vote)
        pick=select(opts, int(match[1]) if match else None)
        attempted=True
        await store(pick)
        await session.log('Sequencing plan '+str(pick)+(' (admissible vote)' if match and int(match[1])==pick else ' (cost and reserve rule)'))
        return 'Saved a simulated method study to '+dest+'. The last activity finishes on day '+str(opts[pick]['finish'])+'. Hold pending qualified review.'
    except Exception as exc:
        await session.log('Sequence review required. '+type(exc).__name__)
        return UNCERTAIN if attempted else INCOMPLETE

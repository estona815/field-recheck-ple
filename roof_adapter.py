"""Use the deck workflow when the required deliverables and data sources match."""
import shlex,json,re,io,zipfile,secrets
from pathlib import Path
import taskbridge
TOOLS=('design_inputs','diaphragm','selection','zones','measure_roof','package_roof','roof_duty','opening_path')
UNCERTAIN='Roof package write attempted. Check its state before any further write.'
INCOMPLETE='Roof review incomplete. Inspect inputs, analysis and destination before issue.'

def check_generated(raw):
    """Verify the two packed Office files after transport, before writing to the task destination."""
    from xml.etree import ElementTree as ET
    def unique(z):
        names=z.namelist()
        if len(names)!=len(set(names)) or sum(f.file_size for f in z.infolist())>32*1024*1024 or z.testzip():
            raise ValueError('Damaged or ambiguous archive')
    with zipfile.ZipFile(io.BytesIO(raw)) as outer:
        unique(outer)
        if set(outer.namelist())!={'deck_design.xlsx','constraint_register.xlsx','design_basis.md','roof_deck_plan.dxf'}:
            raise ValueError('Unexpected delivery set')
        for title in ('deck_design.xlsx','constraint_register.xlsx'):
            with zipfile.ZipFile(io.BytesIO(outer.read(title))) as book:
                unique(book)
                props=ET.fromstring(book.read('docProps/core.xml'))
                creator=[e.text for e in props if e.tag=='{http://purl.org/dc/elements/1.1/}creator']
                editor=[e for e in props if e.tag.rsplit('}',1)[-1]=='lastModifiedBy' and (e.text or '').strip()]
                if creator!=['Field Recheck (automated calculation)'] or editor:
                    raise ValueError('Review workbook provenance')

async def empty_destination(session,name):
    result=await session.read_result(name)
    return result.get('ok') is False and bool(re.search(r'no such file|not found|enoent|does not exist',str(result.get('error','')),re.I))

async def propose(session,decide):
    words=session.instruction.lower()
    if not all(w in words for w in ('deck','diaphragm','sidelap','deck_design.xlsx','roof_deck_plan.dxf')):return
    roots=set(re.findall(r"(/filesystem/[A-Za-z0-9_-]+)/output/submission[.]zip(?![\w./-])",session.instruction))
    if len(roots)!=1:return INCOMPLETE
    root=roots.pop()
    work=session.workdir.rstrip('/')
    if root!=work and not root.startswith(work+'/'):return INCOMPLETE
    attempted=False
    scratch='/tmp/roof-'+secrets.token_hex(9)
    try:
        dest=root+'/output/submission.zip'
        if not await empty_destination(session,dest):return INCOMPLETE
        for name in TOOLS:
            filename=name+'.py'
            code=Path(__file__).with_name(filename).read_bytes()
            if await session.write_file(scratch+'/'+filename,code)!=len(code):return INCOMPLETE
        async def run(args):
            command='cd '+shlex.quote(root)+' && test -f task.md && test ! -e output/submission.zip && OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 python3 -B '+scratch+'/package_roof.py '+args
            res=await session.exec(command,timeout_sec=300)
            out=res['output'].replace(scratch,'<scratch>')
            await session.log('roof '+args+' '+out[-600:])
            if res['exit_code'] or res['timed_out'] or res.get('truncated'):raise ValueError('roof analysis failed')
            return out
        output=await run('prepare')
        pool=json.loads(next(s[8:] for s in output.splitlines() if s.startswith('OPTIONS ')))
        answer=await decide(json.dumps(dict(objective='Minimize installed cost subject to feasibility. A ratio over one is inadmissible.',candidates=pool)))
        vote=re.fullmatch(r'\s*(?:[Oo]ption\s*)?([0-9])\s*[.]?\s*',answer)
        chosen=int(vote[1]) if vote else 0
        valid=chosen<len(pool) and pool[chosen]['penalty']<=pool[0]['penalty']
        if not valid:chosen=0
        await session.log('roof model vote '+(str(chosen) if vote and valid else 'fallback 0'))
        result=await run('export '+str(chosen))
        raw=await session.read_file(scratch+'/submission.zip')
        check_generated(raw)
        if not await empty_destination(session,dest):return INCOMPLETE
        detail=result.strip().splitlines()
        if not detail:return INCOMPLETE
        attempted=True
        if await session.write_file(dest,raw)!=len(raw):return UNCERTAIN
        if await session.read_file(dest)!=raw:return UNCERTAIN
        return 'Wrote '+dest+' and checked workbook authorship, archive integrity and stored bytes. '+detail[-1]
    except taskbridge.Cancelled:
        raise
    except Exception:
        return UNCERTAIN if attempted else INCOMPLETE

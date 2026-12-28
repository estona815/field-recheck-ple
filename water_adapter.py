"""A private document-driven PCW scheduling experiment. Do not publish participant files."""
import tempfile,re,json,hashlib,os
from pathlib import Path
import taskbridge
from water_issue import determine,choices,make_zip,products
def validate_basis(root):
    from zipfile import ZipFile
    from xml.etree import ElementTree as ET
    def doc(p):
        with ZipFile(next(root.glob(p))) as z:
            return ' '.join(ET.fromstring(z.read('word/document.xml')).itertext())
    if not all(s in doc('specs/23_25_16*') for s in ('RETAIN_AND_TOP_UP','8.34','0.45','0.62','3.10')):raise ValueError('spec revision')
    if not all(s in doc('site/SW-01*') for s in ('62,000','30,000','$19.80','$820')):raise ValueError('supply')
    if not all(s in doc('site/SI-04*') for s in ('31,000','144 to 168')):raise ValueError('outages')
    if '$168' not in doc('correspondence/RFI-031*'):raise ValueError('haul')
    products(root)
    # These scans require a manual read. A change in evidence invalidates the visual transcription.
    for pat,digest in REVIEWED.items():
        f,=root.glob(pat)
        if hashlib.sha256(f.read_bytes()).hexdigest()!=digest:raise ValueError('review new scan')
async def propose(session,decide):
    t=session.instruction.lower()
    if not all(s in t for s in ('output/submission.zip','flush_plan.csv','chemistry_plan.csv','turnover_method','passivate','constraint_register.csv')):return
    dest='output/submission.zip'
    try:
        loc=await session.exec("if [ -f task.md ]; then printf '.\\n'; else find . -mindepth 2 -maxdepth 2 -type f -name task.md -exec dirname {} \\; ; fi")
        base=loc['output'].strip()
        if loc['exit_code'] or not re.fullmatch(r'\.(?:/[A-Za-z0-9_-]+)?',base):raise ValueError('project directory')
        prefix='' if base=='.' else base[2:]+'/'
        dest=prefix+dest
        a=await session.exec('cd '+base+' && test ! -e output/submission.zip && cat task.md >/dev/null && find drawings schedules vendor_data specs site commissioning correspondence standards -maxdepth 1 -type f -print')
        if a['exit_code'] or a.get('truncated'):raise ValueError('participant index')
        with tempfile.TemporaryDirectory(prefix='water-') as folder:
            root=Path(folder)
            for fn in sorted(a['output'].splitlines()):
                if not re.fullmatch(r'(drawings|schedules|vendor_data|specs|site|commissioning|correspondence|standards)/[A-Za-z0-9_.-]+\.(pdf|dxf|csv|xlsx|docx)',fn):raise ValueError('unsafe path')
                if 'SUPERSEDED' in fn or 'CANCELLED' in fn:continue
                if fn.startswith(('standards/','vendor_data/')) and not fn.startswith(('standards/UFC_3-230','vendor_data/VD-0')):continue
                b=await session.read_file(prefix+fn)
                target=root/fn
                target.parent.mkdir(exist_ok=True)
                with target.open('xb') as f:f.write(b)
            validate_basis(root)
            data,fleet=determine(root)
            opts,n,m=choices(root,data,fleet)
            evidence=[dict(index=i,cost_before_common_chemicals=round(v['check']['ex_chemicals_usd'],3),
                      minimum_head_reserve_ft=round(min(w['avail']-w['need'] for w in v['plan']['assignments'].values()),3),
                      finish_hours=v['check']['end_h']) for i,v in enumerate(opts)]
            vote=await decide(json.dumps(dict(objective='Require at least 10 ft minimum head reserve. Minimize total cost.',options=evidence)))
            valid=[x for x in evidence if x['minimum_head_reserve_ft']>=10]
            best=min(a['cost_before_common_chemicals'] for a in valid)
            keep=[a['index'] for a in valid if a['cost_before_common_chemicals']==best]
            v=re.fullmatch(r'\s*(?:[Oo]ption\s*)?([0-2])\s*\.?\s*',vote)
            good=v and int(v[1]) in keep
            idx=int(v[1]) if good else keep[0]
            await session.log('Water selection '+str(idx)+(' as ranked' if good else ' by feasibility guard')+' '+json.dumps(evidence))
            blob=make_zip(root,data,fleet,opts[idx])
        await session.write_file(dest,blob)
        if await session.read_file(dest)!=blob:raise ValueError('transfer')
        return ('Prepared the seven-file cooling water study in '+dest+'. '+str(m)+' of '+str(n)+' schedule variants passed the resource and buffer screen. '
          'Verify site storage and pump duty, chart deficiencies, release sampling and permit validity before relying on the design. '
          'No actual field test is claimed.')
    except (AssertionError,KeyError,ValueError,TypeError,IndexError,taskbridge.TaskError,OSError) as e:
        await session.log('Water proposal unsupported '+type(e).__name__+' '+str(e)[:108])

REVIEWED={
  "commissioning/TR-0412_Hydrostatic_Pressure_Chart.pdf": "11eaf71243417c9044453a251f3463909c14bd5f1720eb23e6f07571a6a0b390",
  "commissioning/TR-0413_Hydrostatic_Pressure_Chart.pdf": "b95717f8d3a8a6ed0f27e50a1cb14df3a1a6fd2e2a44c0b358e31394d9eb295e",
  "commissioning/TR-0415_Hydrostatic_Pressure_Chart.pdf": "ddb817ef67120c7f9770c06a93ef6891ae7abc53c4d7d27119dad2a899aa28aa",
  "commissioning/TR-0419_Hydrostatic_Pressure_Chart.pdf": "8ed6b9012577e9047d1e7ebf474ed0f06443445633ead80e650ce3420b4969ac",
  "site/SW-02_Municipal_Water_Analysis_Lab_Report.pdf": "195a96393990de86b9d3b30330151ccbce4c28165915f22889d2774ed7814a0e",
  "site/SW-03_Sanitary_Sewer_Discharge_Authorization.pdf": "d2c5897e20dbe7a07dbc6c92f954cdc8073fb8e222d0c6b1836a02b23c99651f",
  "site/SW-03_Sanitary_Sewer_Discharge_Authorization_RevB.pdf": "4bbea00c4e5f1bcb3131837d53c02d8752617a0c0418ca49f0308b9784c67c72"
}

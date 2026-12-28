"""Verify the issued file independently against project tables. Reject missing values and contradictory releases."""
from pathlib import Path
from fractions import Fraction
import io,re,sys,hashlib,json,zipfile
from docx import Document
from frontage import tabs,take,check,dt,fmt,timedelta,DATE
def verify(blob):
    with zipfile.ZipFile(io.BytesIO(blob)) as z:
        assert not z.testzip() and len(set(z.namelist()))==len(z.namelist())
        assert not any(b'TargetMode="External"' in z.read(member) for member in z.namelist() if member.endswith('.rels'))
    doc=Document(io.BytesIO(blob))
    assert len(doc.tables)==4
    contents=' '.join(p.text for p in doc.paragraphs)
    pages=[[[c.text.strip() for c in row.cells] for row in t.rows] for t in doc.tables]
    dates,trees,cost,duties=pages
    tm,post,agenda=[dt(dates[2][i]) for i in (0,2,1)]
    issue=dt(take(DATE,doc.sections[0].header.paragraphs[0].text)[0])
    assert dt(dates[1][1])<issue<dt(dates[1][0]) and agenda<post<tm
    assert tm-agenda==timedelta(days=21) and tm-post==timedelta(days=10)
    schedule=tabs('Correspondence/*Resubmittal_Tracker.xlsx')
    due=dt(take('('+DATE+') resubmittal target',' '.join(str(c) for r in schedule['Cover'].values for c in r))[1])
    assert tm>due and str((tm-due).days)+' days after' in dates[2][3]
    assert 'cannot commit' in contents and 'signature  __' in contents
    for label in ('Condition','Planning Commission','Enterprise TAB','park','L-1','L-2','L-3','L-4','Nonfunctional','County'):
        assert label.lower() in contents.lower()
    source=take(r'instrument (\d{8})-\d+',contents)[1]
    record=dt(source[4:6]+'/'+source[6:8]+'/'+source[:4])
    assert fmt(record.replace(year=record.year+2)) in contents
    assert fmt(record) in contents and 'working presentation deadline' in contents
    assert len(duties)==6
    for row in schedule['Outstanding Items'].values:
        if row[0] in (1,3,4,9):assert row[3] in [r[0] for r in duties]
    log,=[r for r in schedule['Comment Response Log'].values if r[2]=='L-4']
    spacing=int(take(r'per (\d+) lf',log[6])[1])
    wb=tabs('Design-Drafting/Landscape/*Turf_Planting*Tabulation*.xlsx')
    count=0;gain=0;width=0
    assert len(trees)==5
    for x,y in zip(trees[1:4],list(wb['Frontage & Trees'].values)[5:8]):
        n,old=y[2:4];target=(n+spacing-1)//spacing
        assert x==[y[1],f'{n:,}',str(old),str(target),f'+{target-old}']
        count+=old;gain+=target-old;width+=n
    assert trees[-1][1:]==[f'{width:,}',str(count),str(count+gain),'+'+str(gain)]
    assert width%spacing==0 and width//spacing==count+gain
    water=tabs('Reports-Studies/*Irrigation_Demand*.xlsx')
    alloc=list(water['Trees'].values)
    before=alloc[8][5];added=gain*alloc[5][4];after=added+before
    gallons=Fraction(after,325851)
    rates=Fraction(str(water['Spray Turf']['F6'].value))+Fraction(str(water['Drip Planting']['F11'].value))
    result=gallons+rates/43560
    assert f'{float(result):.4f}' in contents
    assert f'+{added:,} gal' in cost[1][2] and f'{after:,} gal' in cost[2][2]
    return dict(bytes=len(blob),sha256=hashlib.sha256(blob).hexdigest(),segments=3,tables=len(doc.tables),
         dates_ordered=True,presentation_gate=True,annual_volume_checked=True,signature_blank=True,external_links=False)
if __name__=='__main__':print(json.dumps(verify(Path(sys.argv[1]).read_bytes())))

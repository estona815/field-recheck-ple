"""Read a landscape review set in a supported drawing / office workbook family.
Extract counts from graphics schedules and independently verify the tracker before issuing a scenario.
"""
from pathlib import Path
from datetime import datetime,timedelta
from functools import lru_cache
from email.parser import BytesParser
from email.policy import default
from pypdf import PdfReader
from openpyxl import load_workbook
import json,re,math,sys
DATE=r'\d{2}/\d{2}/\d{4}'
def dt(s):return datetime.strptime(s,'%m/%d/%Y').date()
def fmt(day):return day.strftime('%m/%d/%Y')
def number(t):return int(t.replace(',',''))
def take(pat,s):
    m=re.search(pat,s,re.I)
    if not m:raise ValueError('Missing source evidence for '+pat)
    return m
def one(pattern):
    # No traversal of duplicate mounts or hidden files.
    files=[p for p in Path('.').glob(pattern) if p.is_file() and not p.is_symlink()]
    if len(files)!=1:raise ValueError('Expected one document for '+pattern)
    return files[0]
def tabs(pattern):return load_workbook(one(pattern),read_only=True,data_only=True)
@lru_cache(None)
def pdf(pattern):
    return [' '.join(x.extract_text().split()) for x in PdfReader(one(pattern)).pages]
def mail(pat):
    m=BytesParser(policy=default).parsebytes(one('Correspondence/'+pat).read_bytes())
    return ' '.join(m.get_body(preferencelist=('plain',)).get_content().split())
def check(cond,detail):
    if not cond:raise ValueError(detail)
def compute(parts,spacing,trees,turf,drip,rate,af,ft):
    """Use segment ceilings as a design check and show the aggregate requirement separately."""
    check(spacing>0 and all(n>0 and k>=0 for n,k in parts.values()),'Invalid frontage')
    check(all(v>0 for v in [af,ft,rate,turf[1],drip[1]]) and all(n>=0 for n in trees),'Bad unit or quantity')
    check(sum(v[1] for v in parts.values())==trees[0],'Frontage count conflict')
    segments={k:dict(length=n,old=v,needed=math.ceil(n/spacing),gap=max(0,math.ceil(n/spacing)-v)) for k,(n,v) in parts.items()}
    length=sum(v[0] for v in parts.values());floor=math.ceil(length/spacing)
    delta=sum(s['gap'] for s in segments.values())
    old=sum(trees);proposed=old+delta
    dripvolume=drip[0]*drip[1];turfvolume=turf[0]*turf[1]
    def total(count,grass):return count*rate/af+(grass+dripvolume)/ft
    return dict(segments=segments,length=length,spacing=spacing,minimum=floor,delta=delta,street=trees[0],entry=trees[1],interior=trees[2],
        old=old,new=proposed,rate=rate,old_gal=old*rate,gallons=proposed*rate,add_gal=delta*rate,add_af=delta*rate/af,
        tree_af=proposed*rate/af,af=af,ft=ft,turf_sf=turf[0],drip_sf=drip[0],turf_rate=turf[1],drip_rate=drip[1],
        old_af=total(old,turfvolume),new_af=total(proposed,turfvolume),dry_af=total(proposed,0),replace_af=total(proposed,turf[0]*drip[1]))
def physical():
    log=tabs('Correspondence/*Resubmittal_Tracker.xlsx')
    comments={str(r[2]):r for r in log['Comment Response Log'].values if len(r)>=7 and r[1]=='Landscape'}
    check(all(f'L-{i}' in comments for i in range(1,7)),'Unrecognized landscape comment IDs')
    owner,due,status,note=comments['L-4'][3:7]
    cover=' '.join(str(c) for row in log['Cover'].values for c in row)
    deadline=take(r'('+DATE+r') resubmittal target',cover)[1]
    actions={r[0]:r for r in log['Outstanding Items'].values if type(r[0])==int}
    for code,word in [(1,'presentation'),(3,'amenit'),(4,'compliance'),(9,'TAB')]:take(word,actions[code][1])
    letter=pdf('Correspondence/Agency/*1stReview*pdf')
    code=take(r'per twenty \((\d+)\) linear feet.*?([\d,]+) linear feet of frontage, (\d+) trees are required.*?(\d+) trees are shown',letter[1])
    spacing,length,required,shown=map(number,code.groups())
    take('revised annual irrigation demand',letter[1])
    take('A-3.*?materially changes',letter[3])
    check(all(str(n) in note.replace(',','') for n in (length,required,shown,spacing)),'Letter differs from tracker')
    sheets=pdf('Design-Drafting/Landscape/*Ph3_Landscape*.pdf')
    take('Streetscape Frontage Summary',sheets[6]);take('L-4.*?Entry Monument',sheets[12])
    frontage=[tuple(map(number,pair)) for pair in re.findall(r'([\d,]+) lf (\d+)',sheets[6])]
    data=tabs('Design-Drafting/Landscape/*Turf_Planting*Tabulation*.xlsx')
    row=list(data['Frontage & Trees'].values)
    parts={r[1]:(r[2],r[3]) for r in row[5:8]}
    check(len(parts)==3 and frontage[:3]==list(parts.values()) and frontage[3]==(length,shown),'Drawing/workbook mismatch')
    counts={r[0]:r[4] for r in row[14:19]}
    check(set(counts)=={'CHL','PAR','PBR','PIE','ULP'} and sum(counts.values())==row[20][4],'Tree schedule mismatch')
    irrigation=tabs('Reports-Studies/*Irrigation_Demand*.xlsx')
    tree=list(irrigation['Trees'].values)[5:8]
    trees=[r[3] for r in tree];rate=tree[0][4]
    check(all(v[4]==rate and v[3]*rate==v[5] for v in tree) and trees==[row[19][4],counts['PIE'],counts['ULP']],'Water count conflict')
    units=' '.join(str(c) for r in irrigation['Inputs & Rates'].values for c in r if c)
    af=number(take(r'gallons\).*?÷\s*([\d,]+)\s*=\s*acre',units)[1])
    ft=number(take(r'cubic feet\).*?÷\s*([\d,]+)\s*=\s*acre',units)[1])
    turf=list(irrigation['Spray Turf'].values)[5][3:5]
    drip=list(irrigation['Drip Planting'].values)
    check(len(set(r[4] for r in drip[5:10]))==1 and sum(r[3] for r in drip[5:10])==drip[10][3],'Drip area conflict')
    q=compute(parts,spacing,trees,turf,(drip[10][3],drip[5][4]),rate,af,ft)
    check(q['street']==shown and q['length']==length and q['minimum']==required and q['street']+q['delta']==required,'Recheck segment rounding')
    budget=tabs('Reports-Studies/*Ph3_Water_Budget.xlsx')
    display=budget['Totals']['B8'].value
    check(abs(display-q['old_af'])<.02 and display==irrigation['SUMMARY']['D10'].value,'Water totals conflict')
    area=list(data['Common Area Areas'].values)
    check(turf[0]==area[4][3] and f"{turf[0]:,} sf" in sheets[10].lower(),'Turf quantity conflict')
    take('designated play',str(area[4][5]))
    q.update(display=display,prior_turf=area[4][4],owner=owner,due=due,open=status,deadline=deadline,
        actions={str(n):actions[n][3] for n in [1,3,4,9]},species=counts)
    return q
if __name__=='__main__':print(json.dumps(physical()))

"""Normalize conflicting records in a foundation strategy data room."""
from pathlib import Path
from types import SimpleNamespace as NS
import re, csv
import fitz, ezdxf, xlrd, openpyxl
import numpy as np
import xml.etree.ElementTree as ET
from zipfile import ZipFile
from pad_rfi import resolve, rigid_ratio, require

def structural_rows(doc):
    # This interchange is a simple six-column table. Merged cells need review.
    with ZipFile(doc) as z:
        xml=ET.fromstring(z.read('word/document.xml'))
    tbl=xml.find('.//{*}body/{*}tbl')
    require(tbl is not None and tbl.find('.//{*}vMerge') is None and
            tbl.find('.//{*}gridSpan') is None, 'table geometry')
    for row in tbl.findall('{*}tr'):
        cells=[''.join(t.text or '' for t in c.iterfind('.//{*}t')).strip()
               for c in row.findall('{*}tc')]
        require(len(cells)==6 and all(cells), 'structural row')
        yield cells

def design_policy(county, frost):
    book=openpyxl.load_workbook(path('RFI_log'),read_only=True,data_only=False)
    try:
        require(len(book.worksheets)==1, 'RFI sheets')
        rows=list(book.worksheets[0].values)
    finally:
        book.close()
    with fitz.open(path('GEC13')) as manual:
        ns=rigid_ratio(pg.get_text() for pg in manual)
    return resolve(rows,county,frost,ns)

def path(n):
    f, = Path('project').glob('**/*'+n+'*')
    return f

def pdf(n):
    with fitz.open(path(n)) as d:
        return '\n'.join(p.get_text() for p in d)

def xl(n):
    return list(openpyxl.load_workbook(path(n),data_only=True).worksheets[0].values)

def read():
    county=pdf('amendment_letter')
    sta=re.search(r'USC\d+',county)[0]
    current,previous=re.findall(r'\d{4}-\d{4}',county)[:2]
    row=next(x for x in path(current+'_rtp').read_text().splitlines() if x.startswith(sta))
    afi=int(re.match(r'\d+', row.split()[-1])[0])
    old=xlrd.open_workbook(str(path(previous+'.xls'))).sheet_by_index(0)
    historical=next(int(r[-1]) for r in map(old.row_values,range(old.nrows)) if r[3]==int(sta[3:]))
    limits=re.findall(r'(\d+) in below',county)
    frost=int(limits[int(afi>int(re.search(r'exceeding (\d+) degree',county)[1]))])
    f=dict(afi_100yr_F_days=afi,afi_product_period=current,frost_depth_in=frost,
           superseded_product_period=previous,superseded_afi_100yr_F_days=historical)
    policy=design_policy(county,f)
    soil=pdf('Geotechnical_Data_Report')
    layers=[list(map(float,r.split()[1:])) for r in soil.splitlines() if re.match(r'^I{1,3}\s+\d',r)]
    assert len(layers)==3
    water=pdf('grading_and_groundwater')
    vendor=pdf('budget_proposal')
    prices={a:d for a,b,c,d in xl('bid_schedule')[1:] if a}
    mixes=sorted(int(k.split('-')[-1]) for k in prices if k.startswith('03-30-'))
    labs=xl('laboratory_test')[1:]
    table=list(structural_rows(path('Structural_Rev3')))
    loads={}
    for r in csv.DictReader(x for x in path('base_reactions').read_text(encoding='utf-8-sig').splitlines() if not x.lstrip('"').startswith('#')):
        key=(r['pad'],r['foundation_tag'])
        loads.setdefault(key,{})[r['load_case']]=tuple(float(r[k]) for k in ['P_kips','Hx_kips','My_kipft'])
    model=ezdxf.readfile(path('column_grid.dxf')).modelspace()
    notes=[e.dxf.text for e in model.query('TEXT[layer=="FDN-TAG"]')]
    pads={}
    for i,r in enumerate(table[1:]):
        pid,building,occ,freeze,wet,corrode=r
        fs={'Warehouse':2.5,'Apartments, Office':3.,'Light Industrial, Public':3.5}[occ]
        so=max(v[9] for v in labs if v[0]==pid and v[9] is not None)
        sc='S0' if so<.1 else 'S1' if so<.2 else 'S2' if so<=2 else 'S3'
        classes=[freeze,wet,corrode,sc]
        minima={'S0':(0,1),'S1':(4000,.5),'S2':(4500,.45),'F1':(3500,.55),
                'F3':(5000,.40),'W1':(4000,.50),'C1':(2500,1)}
        wc=min(minima[k][1] for k in classes)
        fc=next(m for m in mixes if m>=max(minima[k][0] for k in classes))
        names=dict(fs_bearing=fs,occupancy_class=occ,sulfate_pct=so,sulfate_exposure_class=sc,
                   exposure_classes=classes,fc_psi=fc,max_wcm=wc)
        wt=float(re.search(pid+r'\s+PZ-\d+\s+([\d.]+)',water)[1])
        kg=float(re.search(pid+r'\s+(\d+)\s+MT-',vendor)[1])
        holes=sorted([tuple(map(float,row.split()[2:])) for row in soil.splitlines() if row.startswith(pid+' ')])
        x,y,second=zip(*holes)
        units=[]
        for note in notes:
            if not note.startswith(pid+'-'):continue
            tag,_,where,kind=note[len(pid)+1:].split(maxsplit=3)
            X=float(where)
            wall='WALL' in kind
            c=float(re.search(r't=(\d+)' if wall else r'COL (\d+)x',kind)[1])
            length=float(re.search(r'L=([\d.]+)',kind)[1]) if wall else 0
            top=round(float(np.interp(X,x,y)),1)
            data=loads[pid,tag]
            units.append(NS(tag=tag,x=X,wall=wall,c=c,L=length,z1=top,z2=top+second[0],load=data,
                            service=data['SERVICE_D_PLUS_L'][0],strength=data['STRENGTH_1.2D_1.6L'][0]))
        assert len(units)==len([k for k in loads if k[0]==pid])
        pads[pid]=NS(id=pid,policy=policy,wt=wt,kg=kg,units=sorted(units,key=lambda u:u.x),info=names,fs=fs,fc=fc,
                     layers=[row[:3]+[row[3+i]] for row in layers],prices=prices,frost=frost,station=sta)
    return f,pads

if __name__=='__main__':
    frost,pads=read()
    print(frost)
    for k,p in pads.items():
        print(k,p.wt,p.kg,p.fc,[(u.x,u.z1,u.service) for u in p.units])

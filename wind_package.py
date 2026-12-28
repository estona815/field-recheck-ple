"""Produce a wind package only after reproducing the published verification example."""
from wind_views import *
from wind_pilot import evaluate
import sys
OUT=Path(__file__).resolve().parent
def write(path,data):
    if path.exists():assert path.read_bytes()==data
    else:
        with path.open('xb') as f:f.write(data)
def excel(w,rows):
    buf=io.BytesIO();w.save(buf)
    raw=buf.getvalue()
    w=openpyxl.load_workbook(io.BytesIO(raw),read_only=True,data_only=True)
    assert set(w.sheetnames)==set(rows)
    for ws in w:
        read=list(ws.values)[1:];expected=rows[ws.title]
        assert len(read)==len(expected)
        for actual,row in zip(read,expected):
            for a,b in zip(actual,row):
                if isinstance(b,str):assert a==b
                else:assert abs(a-b)<1.1e-6
    return raw
def verify_example():
    # Public implementation check from the governing participant document, not the building design.
    content=pdf('EOR-').split('quantity value')[-1].split('VE-1 quantities')[0]
    ref=re.findall(r'\b(\d+\.\d+)\s+(?:kips|plf|in)\b',content)
    obs=evaluate('even')
    assert len(ref)==6
    for key,text in zip(['applied','west','east','max_flow','max_chord','drift'],ref):
        assert round(obs[key],len(text.split('.')[-1]))==float(text)
    return obs
def main(action,choice=0):
    test=verify_example();s=collect();path=OUT/'candidates.json'
    if action=='prepare':
        result=search(s);pool=result['pool']
        assert all(max(p['ratios'].values())<=1 for p in pool)
        write(path,json.dumps(pool).encode())
        print('OPTIONS '+json.dumps([dict(index=i,penalty=r['penalty'],price_USD=round(r['total'],2),
            max_strength_or_drift=round(max(v for k,v in r['ratios'].items() if k not in ('cost','types')),5))
            for i,r in enumerate(pool)]))
        print('Checked',result['n'],'layouts.',result['feasible'],'passed local design limits.')
        return
    plan=json.loads(path.read_bytes())[choice]
    levels,conv=verify(s,plan)
    book,rows=schedule(s,plan,levels)
    reg,rr=register(s,plan)
    notes=basis(s,levels[1],conv)
    notes+='\n## VE-1 implementation check\n\n'
    notes+=f"Before analyzing the issued structure, the example returned {test['cells']} elements and {test['nodes']} nodes. "
    notes+=f"With strength-level input the west and east reactions were {test['west']:.2f} and {test['east']:.2f} kips, the peak unit shear {test['max_flow']:.1f} plf, the chord maximum {test['max_chord']:.2f} kips and the peak Y movement {test['drift']:.4f} in.\n"
    content={'lateral_schedule.xlsx':excel(book,rows),'constraint_register.xlsx':excel(reg,{'Register':rr}),
        'design_basis.md':notes.encode(),'diaphragm_plan.dxf':plot(s,plan,levels[1]),
        'calculations.pdf':calculation(s,plan,levels,conv,rows)}
    doc=ezdxf.read(io.StringIO(content['diaphragm_plan.dxf'].decode()))
    assert not doc.audit().errors
    assert {'S-DIAP-SHEAR','S-DIAP-ZONE','S-WALL-REAC','S-CHRD','S-COLL','S-GRID','S-ANNO-TEXT'}<={e.dxf.layer for e in doc.modelspace()}
    with fitz.open(stream=content['calculations.pdf'],filetype='pdf') as calc:
        assert len(calc)==4 and all(page.rect.width==612 and page.rect.height==792 and 'ASD' in page.get_text() for page in calc)
    a=io.BytesIO()
    with zipfile.ZipFile(a,'w') as z:
        for n,r in content.items():z.writestr(zipfile.ZipInfo(n),r,compress_type=zipfile.ZIP_DEFLATED)
    with zipfile.ZipFile(a) as z:
        assert z.testzip() is None and all(z.read(k)==v for k,v in content.items())
    write(OUT/'submission.zip',a.getvalue())
    print('Checked 12 cases,',len(rr),'register rows and three meshes. ASD cost USD %.2f. Review field cuts and support spacing.'%plan['total'])
if __name__=='__main__':main(sys.argv[1],int(sys.argv[2]) if len(sys.argv)>2 else 0)

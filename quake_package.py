"""One task-bridge invocation to prepare options and one to export an exact five-file archive."""
from quake_documents import *
def narrative(s,q,d):
    v=d['seismic_basis'];a=d['reported'];r=q['values']
    text=Path('templates/design_basis.md').read_text()
    lines={1:f"LRFD. SDC-02 Revision 2 assigns Risk Category {s['risk']} and Ie {s['ie']}. The current parcel report gives Site Class {s['site']}. The matching USGS 7-22 file gives SDS {s['sds']} and SD1 {s['sd1']}. Category {s['sdc']} governs. The single-level ELF force is Cs W = {r['cs']:.5f} times {r['W']:.2f} = {r['V']:.2f} kip. Cvx is one.",
    2:f"Intermediate precast bearing walls, R 4, Cd 4, Omega0 2.5. The bearing-wall row of UFC 3-301-01 Table 3-1 permits the {s['h']:.0f} ft structure within the 40 ft limit. For the untopped steel deck take the flexible reduction of footnote b to 2.0 on collectors. PR-07 still requires three response models.",
    3:f"Four reflective target centers fitted by least squares give a rigid registration RMS of {s['registration']['rms_ft']:.5f} ft. The survey identifies vertical openings and confirms the field changes. Prefer erected dimensions to nominal shop widths. The south and west wall lengths decrease by {s['discrepancies']['S']:g} and {s['discrepancies']['W']:g} ft. The L-2 ticket revision controls.\n\n"+'\n'.join(f"- {k} uses {z['resolved_value']} from {z['basis']}." for k,z in d['conflicts_resolved'].items()),
    4:"Use the DAP-2 envelope of simply supported, rigid and semirigid forces. Use the semirigid model for displacement. Integrate four points per cell. Envelope the section means in each zone. For accidental torsion rotate nodal inertial loads about their weighted centroid. For 100/30 cases use the companion direction at the same sign. S11 and S12 retain half the normal action on the fastened portion. Provide 12 kip temporary braces at 20 ft maximum. Keep them until the bay is fastened.",
    5:'\n'.join(f"- {k} loading gives {a['fpx_kips'][k]:.2f} kip at {a['wpx_plf'][k]:.1f} plf." for k in 'XY')+f"\n\nTraditional ASCE 7-22 sections 12.10.1 and 12.10.2 apply to steel deck. Maximum amplified translation {max(z['disp'] for z in r['cases'].values()):.3f} in. Selected patterns use the BDS strength reduction. Chord areas are estimated from nominal leg dimensions and weight. Screen gross yielding at 36 ksi for angles and 50 ksi for W sections. Check restraint and connections separately.",
    6:"Use the first moment of wall weight about the foundation divided by bearing elevation. Deduct opening moments for the mass model. Use gross tributary height at the anchors. The flexible amplification is capped at two. Provide continuous ties with 24 ft by 12 ft subdiaphragms.",
    7:'\n'.join(f"- {k} peaks at {max(val['walls'][k] for val in r['cases'].values()):.2f} kip under the {a['governing_family'][k]} model." for k in s['segments']),
    8:f"PROC-114 estimate USD {q['total']:,.2f} against USD {s['limit']:,.2f}.\n\n"+'\n'.join(f'- {k} USD {v:,.2f}' for k,v in q['costs'].items()),
    9:"Reject ordinary precast in this seismic category. Special detailing has a higher premium. Uniform high-strength attachment costs more than selective strengthening. This comparison assumes equal panel widths within each uninterrupted strip, grid-snapped bars and distributed reaction supports. The erection support system and connection details require separate verification. Benchmark calculation only."}
    output=[]
    for line in text.splitlines():
        if line.startswith('<'):continue
        output.append(line.replace('<LRFD or ASD>','LRFD'))
        if line.startswith('## '):output+=['',lines[int(line.split('.')[0][3:])]]
    return '\n'.join(output)
def drawing(s,q,d):
    doc=ezdxf.readfile('templates/diaphragm_plan.dxf')
    m=doc.modelspace()
    for e in list(m):
        if e.dxftype()=='TEXT' and e.dxf.text.startswith('<'):m.delete_entity(e)
    for layer,col in [('GRID',8),('DIAPHRAGM_SHEAR',4),('DECK_ZONE',3),('WALL_FORCE',2),('COLLECTOR',1),('CHORD',7)]:
        doc.layers.get(layer).color=col
    for j,(ax,title) in enumerate([('X','E-W'),('Y','N-S')]):
        cases=[c for c in q['values']['cases'].values() if c['dir']==ax]
        at=lambda v:(float(v[0]+j*(s['W']+108)),float(v[1]))
        def line(a,b,k):m.add_line(at(a),at(b),dxfattribs={'layer':k})
        def note(a,txt,k,h=1.7,rot=0):m.add_text(txt,height=h,dxfattribs={'layer':k,'rotation':rot}).set_placement(at(a))
        note((0,s['H']+32),'BUILDING B   /   '+title+' LOADING    +    LRFD   /   REV 0','TITLE',4.3)
        note((0,s['H']+23),f"Distributed diaphragm load   w_px = {d['reported']['wpx_plf'][ax]:.1f} plf    /    Envelope in kips and plf",'DIAPHRAGM_SHEAR',2.2)
        note((0,-30),'S-01     /     DEVELOPMENT CHECK     /     GRID FT     /     NOT FOR CONSTRUCTION','TITLE',2.)
        for t in np.arange(0,s['W']+1,30):line((t,-4),(t,s['H']+4),'GRID')
        for t in np.arange(0,s['H']+1,30):line((-4,t),(s['W']+4,t),'GRID')
        def rectangle(lo,hi,layer):
            a,b=lo;c,e=hi
            m.add_lwpolyline([at(t) for t in [(a,b),(c,b),(c,e),(a,e)]],close=True,dxfattribs={'layer':layer})
        for lo,hi in s['holes']:rectangle(lo,hi,'OPENING')
        for i,(k,(a,b)) in enumerate(s['zones'].items()):
            rectangle(a,b,'DECK_ZONE')
            x,y=a+[8.,21.]
            note((x,y),f"{k}    {d['deck_zones'][k]}",'DECK_ZONE',2.)
            note((x,y-5),f"{max(c['unit'][i] for c in cases):.1f} plf",'DIAPHRAGM_SHEAR')
        for k,(a,b) in s['lines'].items():
            axis=int(a[0]==b[0]);layer='CHORD' if k.startswith('CH-') else 'COLLECTOR'
            line(a,b,layer)
            n=np.mean([a,b],0);n[axis]-=min(10.,np.linalg.norm(np.subtract(a,b))/2)
            n[1-axis]+=2 if layer=='CHORD' else -3
            note(n,f"{k} {d['collector_lines'][k]} {q['member'][k]:.1f} kip",layer,1.26,90*axis)
        for side in s['segments']:
            a,b=s['lines']['CH-'+side];idx=int(a[0]==b[0])
            pt=np.mean([a,b],0);pt[1-idx]+=(-12 if side in 'SW' else 12)
            end=pt.copy();end[idx]+=16
            line(pt,end,'WALL_FORCE')
            for dx in (-1,1):
                q1=end.copy();q1[idx]-=2;q1[1-idx]+=dx
                line(q1,end,'WALL_FORCE')
            pt[idx]-=15;pt[1-idx]+=3
            note(pt,f"{side}  F_x  {max(c['walls'][side] for c in cases):.1f} kip",'WALL_FORCE',2.,90*idx)
    doc.header['$INSUNITS']=2
    stream=io.StringIO();doc.write(stream)
    raw=stream.getvalue()
    assert not ezdxf.read(io.StringIO(raw)).audit().errors
    return raw.encode()
def excel(w,rows):
    f=io.BytesIO();w.save(f);raw=f.getvalue()
    check=openpyxl.load_workbook(io.BytesIO(raw),data_only=True,read_only=True)
    assert set(check.sheetnames)==set(rows)
    for t in check:
        actual=list(t.values)[1:]
        assert len(actual)==len(rows[t.title]) and len(actual)>0
        for row,src in zip(actual,rows[t.title]):
            for x,y in zip(row,src):
                if isinstance(y,str):assert x==y
                else:assert abs(x-y)<1.1e-6
    return raw
def encode(x):return json.dumps(x,indent=2,allow_nan=False,default=lambda v:v.item()).encode()
def write(path,raw):
    with path.open('xb') as f:f.write(raw)
def main(action,choice=0):
    s=design();path=OUT/'choices.json'
    if action=='prepare':
        options=choices(s);pool=options[:3];write(path,encode(pool))
        print('OPTIONS '+json.dumps([dict(index=i,penalty=r['penalty'],price_USD=round(r['total'],2),max_ratio=round(r['max_ratio'],5)) for i,r in enumerate(pool)]))
        print('Screened',len(options),'plans. Survey points',s['registration']['count'])
        return
    picked=json.loads(path.read_bytes())[choice]
    plan=picked['plan'];q=work(s,plan)
    assert max(q['ratios'].values())<=1. and abs(picked['total']-q['total'])<.01
    d=record(s,plan,q)
    files={'design_record.json':encode(d),'constraint_register.xlsx':excel(*constraint(s,q,d)),
        'seismic_calculations.xlsx':excel(*calculations(s,plan,q,d)),
        'diaphragm_plan.dxf':drawing(s,q,d),'design_basis.md':narrative(s,q,d).encode()}
    assert b'null' not in files['design_record.json'] and b'<' not in files['design_basis.md']
    a=io.BytesIO()
    with zipfile.ZipFile(a,'w') as z:
        for k,v in files.items():z.writestr(zipfile.ZipInfo(k),v,compress_type=zipfile.ZIP_DEFLATED)
    with zipfile.ZipFile(a) as z:assert not z.testzip() and all(z.read(k)==v for k,v in files.items())
    write(OUT/'submission.zip',a.getvalue())
    print('Checked',len(s['cases']),'cases. LRFD estimate USD %.2f. Panel splits and steel restraint require review.'%q['total'])
if __name__=='__main__':main(sys.argv[1],int(sys.argv[2]) if len(sys.argv)>2 else 0)

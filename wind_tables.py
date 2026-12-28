"""Schedules for orthogonal wall assemblies, with references to read inputs."""
from wind_choice import *
from wind_data import pdf,single,workbook
import openpyxl,ezdxf
from openpyxl.styles import PatternFill,Font,Alignment
from openpyxl.utils import get_column_letter
import re,io,zipfile
def sheet(book,key,rows):
    ws=book[key]
    headers=[c.value for c in ws[1]]
    assert rows and all(len(r)==len(headers) for r in rows)
    for i in range(2,ws.max_row+1):
        for cell in ws[i]:cell.value=None
    for i,row in enumerate(rows,2):
        for j,value in enumerate(row,1):
            if isinstance(value,(float,np.floating)):
                assert math.isfinite(value)
                value=round(float(value),6)
            ws.cell(i,j,value)
    ws.sheet_view.showGridLines=False;ws.freeze_panes='B2'
    ws.auto_filter.ref=f'A1:{get_column_letter(len(headers))}{len(rows)+1}'
    for j,t in enumerate(headers,1):
        width=max(len(t)+3,16,max(len(str(row[j-1]))+2 for row in rows))
        ws.column_dimensions[get_column_letter(j)].width=min(65,width)
    for i in range(1,len(rows)+2):
        ws.row_dimensions[i].height=34 if key=='Register' else 23
        for cell in ws[i]:
            cell.font=Font(name='Arial',size=10,bold=i==1,color='FFFFFF' if i==1 else '1A3B4C')
            cell.fill=PatternFill('solid',fgColor='133B50' if i==1 else ('DEF1EE' if not i%2 else 'F4F8F9'))
            cell.alignment=Alignment(vertical='center',wrap_text=True)
def scenarios(s):
    return [('W%02d'%(j+1),j,base,scale) for j,(base,scale) in enumerate([(i,1.) for i in range(8)]+[(0,.75),(0,.75),(2,.75),(2,.75)])]
def schedule(s,plan,levels):
    r=levels[1];v=s['props'];book=openpyxl.load_workbook(next(Path('templates').glob('lateral*.xlsx')))
    info={k:[] for k in book.sheetnames}
    for i,(k,idx) in enumerate(zip(s['zones'],plan['deck'])):
        d=s['decks'][idx]
        info['DeckZones'].append([k,d['code'],r['G'][i],d['capacity'],r['area'][i],r['costdeck'][i]])
        info['Cost'].append(['Deck '+k,r['area'][i],d['price'],r['costdeck'][i]])
    for i,(k,idx) in enumerate(zip(s['lines'],plan['chords'])):
        b=s['bars'][idx]
        info['ChordSchedule'].append([k,b['code'],r['lengths'][i],r['costbar'][i]])
        info['Cost'].append(['Steel '+k,r['lengths'][i]*b['weight'],v['cost_bar'],r['costbar'][i]])
    for p in s['legs']:
        a=s['panels'][p['mark']];embed,tie,*_=r['purchase'][p['mark']]
        info['Piers'].append([p['id'],p['mark'],p['line'],p['lo'],p['hi'],p['length'],a['thick'],a['top'],p['k'],embed,'yes' if tie else 'no'])
    for i,(key,rate) in enumerate([('E1 embed',v['cost_e']),('T1 assembly',v['cost_t'])]):
        n=sum(q[i] for q in r['purchase'].values())
        info['Cost'].append([key,n,rate,n*rate])
    assert abs(sum(row[-1] for row in info['Cost'])-plan['total'])<.001
    for sc,j,b,factor in scenarios(s):
        for key,forces in r['reactions'].items():
            wall=[p for p in s['panels'].values() if p['line']==key]
            mean=np.average([1000*p['intensity'][b] for p in wall],weights=[p['hi']-p['lo'] for p in wall])
            info['ShearWalls'].append([sc,key,abs(.6*factor*mean),abs(forces[j])])
        for (key,t),val in r['stations'].items():info['Diaphragm'].append([sc,key,t,abs(val[j])])
        for i,key in enumerate(s['lines']):info['Chords'].append([sc,key,abs(r['forces'][i,j])])
        for i,key in enumerate('XY'):info['Drift'].append([sc,key,r['delta'][i,j]])
    for i,result in enumerate(levels,1):
        a=result['summary']
        info['Convergence'].append(['L'+str(i),a['step'],a['cells'],a['max_flow'],abs(a['reaction_W01'])])
    for k,rows in info.items():sheet(book,k,rows)
    return book,info
def changes(s,pattern='90*/PC-*.dxf'):
    old,=Path('project').glob(pattern)
    m=ezdxf.readfile(old).modelspace()
    offsets={e.dxf.text.split()[-1]:e.dxf.insert.y for e in m if e.dxftype()=='TEXT' and e.dxf.text.startswith('WALL LINE ')}
    original=[]
    for e in m:
        if e.dxf.layer!='P-OPEN':continue
        t=np.array(e.get_points('xy'));y=t[:,1].min()
        key=min((z for z in offsets if offsets[z]>=y),key=lambda z:offsets[z]-y)
        original.append((key,float(t[:,0].min()),float(t[:,0].max())))
    absent=[];moved=[]
    for key,p in s['panels'].items():
        for a,b in p['cuts']:
            candidates=[(l,r) for z,l,r in original if z==p['line'] and l<p['hi'] and r>p['lo']]
            if not candidates:absent.append(key)
            elif not np.allclose(candidates[0],[a,b]):moved.append(key)
    return ', '.join(absent),', '.join(moved)
def basis(s,r,conv):
    v=s['props'];old_missing,moved=changes(s);missing,current_move=changes(s,"10*/**/PC-*.dxf")
    lines=['# Building A2 | Roof diaphragm and perimeter wall design','',
      'Wind on allowable stress design (ASD) basis. Development calculation for independent checking.','',
      '| item | value | source |','|---|---|---|']
    for name,val,src in [
        ('Kzt',v['Kzt'],'TS-2026-02 section 4'),('Ke',round(math.exp(-.0000362*v['elev']),7),'ALTA-2025-77 BM-2 and S01 section 4.4'),
        ('q_h_psf',round(s['pressure'],6),'EOR-NDDC-A2-S01 section 4.2'),
        ('screen_wall_top_ft',max(p['top'] for p in s['panels'].values()),'SR-2026-118 section 5 and PLY'),
        ('asbuilt_opening_panel',missing,'NDDC-A2 IFC vs PC-S02 Rev 2, see Rev 1 conflict below'),
        ('asd_combination','0.6W','EOR-NDDC-A2-S01 section 3.3'),
        ('omega_d',v['omega'],'CDS-B36 Note 2'),('analysis_method','DIAPH-MT 1.0','EOR-NDDC-A2-S01 section 9'),
        ('mesh_level','L2','EOR-NDDC-A2-S01 section 9.7')]:lines.append(f'| {name} | {val} | {src} |')
    lines+=['','| line | governing scenario |','|---|---|']
    for k,forces in sorted(r['reactions'].items()):
        lines.append('| %s | W%02d |'%(k,abs(forces).argmax()+1))
    lines+=['','## Authority and discrepancies','',
      'Use the current AHJ letter, structural criteria revision 2 and terrain study. These replace the preliminary speed and unity topographic factor. The permit uses Risk Category III and ASCE 7-16. Use the site benchmark for density, with the finished floor as the local height datum. The other hall has different geometry and is excluded.',
      '',f'The as-built outline includes the generator yard recess and a mechanical well. The current IFC opening in {missing} is absent from the issued revision 2 shop elevation although the archived 2024 sheet depicts it. The as-built opening in {moved} differs in position from that 2024 sheet. This distinction resolves the conflicting drawing dates. Use projected vertical strips at all openings including elevated ones. The north screen was raised relative to the old panel schedule. The registered point cloud agrees with the model at the panel tops. Use that height for parapet load and gross weight, never for cantilever stiffness.',
      '',f"The joist schedule describes a nominal six-foot span despite joists spaced at five feet. For the ordinary area use the listed joist pitch for framing rigidity and the catalogue baseline stiffness. Only {v['special']} has the documented four-foot span reduction. Apply the short-span multiplier to stiffness alone. Nominal deck capacity is divided by the ASD safety factor.",
      '','## Calculation conventions','',
      'Analyze signed grid components and report magnitudes. Each wall pressure is integrated over the gross panel including its openings. The parapet transfers its force times centroid elevation divided by roof elevation. Tabulated line loads are wall-length means. Torsional nodal couples act separately. Opposite internal faces cancel.',
      '',f"Integrate bilinear cells at four Gauss points, attach independent wall legs at nearest nodes and recover shear at cell centers. The W01 west reaction changes by {100*conv:.4f}% between L2 and L3. Singular peak flows are reported separately. Chord rows use the largest absolute axial force. Repeated panel quantities on the pier schedule are procured once per panel.",
      '',f"Total installed cost USD {r['summary']['total']:,.2f}. Review axis signs, actual deck support spacing and connection detailing before any field use."]
    return '\n'.join(lines)+'\n'

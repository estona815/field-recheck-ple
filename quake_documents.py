"""Generate a checked LRFD development package from issued engineering records."""
from quake_choice import *
import io,sys,zipfile
from openpyxl.styles import PatternFill,Font,Alignment
from openpyxl.utils import get_column_letter
OUT=Path(__file__).resolve().parent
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
        ws.row_dimensions[i].height=34 if key=='CONSTRAINT REGISTER' else 23
        for cell in ws[i]:
            cell.font=Font(name='Arial',size=10,bold=i==1,color='FFFFFF' if i==1 else '1A3B4C')
            cell.fill=PatternFill('solid',fgColor='133B50' if i==1 else ('DEF1EE' if not i%2 else 'F4F8F9'))
            cell.alignment=Alignment(vertical='center',wrap_text=True)
def calculations(s,plan,q,doc):
    r=q['values'];a=doc['reported'];v=doc['seismic_basis']
    wb=openpyxl.load_workbook('templates/seismic_calculations.xlsx')
    table={k:[] for k in wb.sheetnames}
    table['WEIGHTS']=[['Roof','Net tributary area',sum(r['areas'])*s['roof']/1000],
       ['Phase 1 equipment','M-601 operating',sum(x['w'] for x in s['units'] if int(x['phase'])==1)]]
    for k,w in s['tributary'].items():table['WEIGHTS'].append(['Wall '+k,'First moment net of wall openings',w])
    assert np.isclose(sum(row[-1] for row in table['WEIGHTS']),r['W'])
    table['WEIGHTS'].append(['W','One level total',r['W']])
    for k,u in v.items():
        table['BASE_SHEAR'].append([k,u,'SDC-02 and USGS 7-22' if k in ('sds','sd1','risk_category','site_class','ie','sdc') else 'UFC Table 3-1 and ASCE 7-22 section 12.8'])
    table['BASE_SHEAR'].extend([['Cvx',1.,'One elevated level'],['Fx (kip)',r['V'],'ELF vertical distribution']])
    for k,z in zip('XY',[s['H'],s['W']]):
        table['DIAPHRAGM_FORCES'].append([k,a['wpx_kips'][k],r['coefficient'],a['fpx_kips'][k],z,a['wpx_plf'][k],'LRFD, traditional method'])
    for name,val in r['cases'].items():
        table['WALL_FORCES'].append([name,val['dir'],*[val['walls'][k] for k in 'SNWE'],val['ax']])
    for key in 'SNWE':
        amp=a['ka']['X' if key in 'WE' else 'Y'];force=a['wall_anchor_force_plf'][key]
        table['PARAPET_ANCHORAGE'].append([key,amp,force,a['parapet_transfer_plf'][key],'WA1',6.,force*6/1000,9.4*.75])
    caps=catalogue()[2]
    for k,code in plan['members'].items():
        table['CHORD_FORCES'].append([k,code,q['member'][k],'yes' if k.startswith('DR-') else 'no',caps[code]])
    for key,rows in table.items():sheet(wb,key,rows)
    return wb,table
def constraint(s,q,d):
    v=d['seismic_basis'];a=d['reported'];rows=[]
    rules={
    'SDC-02':[
      ('1','Governing code','2024 IBC and ASCE 7-22'),('2','Risk category',s['risk']),('2','Importance',s['ie']),
      ('3','Measured site class',s['site']),('3','Seismic design category',s['sdc']),('4','Bearing walls','8 in solid precast'),
      ('4','Reduced collector amplification',v['omega0_collector']),('5','Traditional diaphragm design','12.10.1 and 12.10.2'),
      ('5','Continuous chords','Perimeter and both openings'),('5','Minimum opening for drag strut','12 ft'),
      ('6','Wall anchorage','Flexible amplification and continuous ties'),('7','Amplified roof movement','4.0 in'),
      ('8','Accidental eccentricity','+/- 5 percent'),('8','Orthogonal combination','100/30'),('8','Load cases','S01 through S12'),
      ('9','Format','LRFD'),('10','Envelope','PR-07 and DAP-2'),('11','Budget','PROC-114')],
    'ASCE/SEI 7-22':[
      ('11.5.1','Importance',s['ie']),('Table 1.5-2','Category III',s['ie']),('11.6','Governing category',s['sdc']),
      ('12.3.1.1','Flexible classification','Untopped metal deck on concrete walls'),
      ('Table 12.2-1','Intermediate bearing walls','R 4, Cd 4'),
      ('12.8.1.1','Response coefficient',round(v['cs'],6)),('12.8.2.1','Period in seconds',round(v['T_sec'],5)),
      ('12.8.4.2','Accidental torsion','5 percent'),('12.8.4.3','Amplification limit',3),('12.8.6','Drift amplification','Cd / Ie'),
      ('12.10.1','Diaphragm design','Traditional'),('12.10.2','Collector amplification',v['omega0_collector']),
      ('12.11.2.1','Wall amplification ka',a['ka']['X']),('12.11.2.2.1','Subdiaphragm','24 ft span by 12 ft depth'),
      ('12.12.2','Deflection criterion','Precast stability')],
    'UFC 3-301-01':[('Table 3-1','Intermediate precast','40 ft height limit in D'),
      ('Table 3-1 footnote b','Flexible reduction','2.5 less 0.5'),('Figure 3-1','Span','Between opposing lines')],
    'FEMA P-2192-V1':[('7.6.1 Step 1','Parapet lever action',round(v['wall_trib_height_ft'],5))],
    'DAP-2':[('3','Wall springs','Cracked I = 0.50 Ig'),('4','Axial stiffness','1740 kip/in'),('4','Mesh pitch','10 ft'),
      ('5','Applied inertia','Parallel walls excluded'),('6.1','Zone shear','Maximum section mean'),
      ('6.2','Service response','Semirigid stiffness'),('6.3','Forces','Three-model envelope'),('6.4','Orthogonal cases','Same mass and sign')],
    'BDS-2026':[('Table 4','Deck strength factor','0.60')],
    'RPC':[('Section 7','Anchor spacing','6 ft'),('Section 7','Anchor resistance factor','0.75')],
    'ERC-07':[('2','Brace capacity','12 kip'),('2','Brace spacing limit','20 ft'),('3','Temporary multiplier','0.5'),('4','Fastening cut','X = 180 ft')],
    'PROC-114':[('RATES','Lateral cost cap USD',s['limit'])],
    'M-601':[('RTU SCHEDULE','Phase 1 equipment','45 kip')],
    'CDDC-SV-2026-041':[('3','Control points','4'),('4','Erected wall survey','Use measured openings')]}
    for doc,details in rules.items():
        for sec,name,value in details:
            k='S N W E' if any(t in name.lower() for t in ('wall','anchor','brace','opening','survey','bearing','precast','parapet')) else 'diaphragm'
            rows.append([name,doc,sec,str(value),k,'hard'])
    wb=openpyxl.load_workbook('templates/constraint_register.xlsx')
    sheet(wb,wb.active.title,rows);return wb,{wb.active.title:rows}

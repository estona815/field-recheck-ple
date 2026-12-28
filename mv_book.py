"""Generate the template workbook and a compact decision memo. Reproducible ZIP metadata."""
from io import BytesIO
from zipfile import ZipFile,ZipInfo,ZIP_DEFLATED
from datetime import datetime
from collections import Counter
import re,openpyxl
from openpyxl.styles import Font,PatternFill,Alignment
from openpyxl.utils import get_column_letter
from feeder_check import current
def pack(files):
    out=BytesIO()
    with ZipFile(out,'w') as z:
        for n,b in sorted(files.items()):
            z.writestr(ZipInfo(n,(2000,1,1,0,0,0)),b,compress_type=ZIP_DEFLATED)
    return out.getvalue()
def book(root,t):
    w=openpyxl.load_workbook(current(root,'templates/*xlsx'))
    m={r['parameter']:'Markups!$B$'+str(i) for i,r in enumerate(t['Markups'],2)}
    assert set(w.sheetnames)==set(t)
    def paint(c,shade):c.fill=PatternFill('solid',fgColor=shade)
    for s in w:
        title=s.title;cols=list(next(s.values))
        for row in t[title]:s.append([row.get(n) for n in cols])
        s.freeze_panes='C2';s.auto_filter.ref=s.dimensions
        s.sheet_view.showGridLines=False
        s.sheet_properties.pageSetUpPr.fitToPage=True
        s.page_setup.orientation='landscape';s.page_setup.fitToWidth=1;s.page_setup.fitToHeight=0
        s.print_title_rows='1:1'
        for col,name in enumerate(cols,1):
            width=min(65,max(14,len(name)+4,max((len(str(x.get(name))) for x in t[title]),default=8)+2))
            s.column_dimensions[get_column_letter(col)].width=width
            for j in range(1,s.max_row+1):
                c=s.cell(j,col)
                long=isinstance(c.value,str) and len(c.value)>width-2
                if j==1:
                    c.font=Font(name='Calibri',size=11,bold=True,color='FFFFFF')
                    paint(c,'11324D');s.row_dimensions[j].height=26
                else:
                    if title=='Alternatives' and s.cell(j,22).value=='Y':paint(c,'DDF3E7')
                    elif j%2==0:paint(c,'F0F6FA')
                    if long:s.row_dimensions[j].height=max(s.row_dimensions[j].height or 16,15*(2+len(c.value)//int(width)))
                    if isinstance(c.value,float) or 'usd' in name:
                        c.number_format='#,##0.0000' if title in ('LaborRates','Markups') else '#,##0.00'
                    if (title=='Markups' and col==2) or (title=='LaborRates' and col in (4,5,6)):
                        c.font=Font(name='Calibri',size=11,color='004DBC')
                c.alignment=Alignment(wrap_text=long,vertical='center')
    for j in range(2,len(t['LaborRates'])+2):
        w['LaborRates'][f'G{j}']=f'=D{j}*(1+F{j}/100)+E{j}'
    for j in range(2,len(t['Alternatives'])+2):
        for letter,expr in zip('KLMNOPQRSTU',[
            'SUM(G@:J@)','K@*'+m['jooh_pct']+'/100','(K@+L@)*'+m['hooh_pct']+'/100',
            'SUM(K@:M@)*'+m['profit_pct']+'/100','SUM(K@:N@)*'+m['bond_rate_pct']+'/100',
            'SUM(K@:O@)*('+m['escalation_factor']+'-1)','SUM(K@:P@)','Q@*'+m['contingency_pct']+'/100',
            '(Q@+R@)*'+m['sioh_pct']+'/100','SUM(Q@:S@)','T@/E@']):
            w['Alternatives'][letter+str(j)]='='+expr.replace('@',str(j))
    w.properties.created=datetime(2000,1,1);w.properties.creator='Study team'
    w.properties.lastModifiedBy='Study team'
    out=BytesIO();w.save(out)
    with ZipFile(out) as z:data={f:z.read(f) for f in z.namelist()}
    data['docProps/core.xml']=re.sub(rb'\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ',b'2000-01-01T00:00:00Z',data['docProps/core.xml'])
    return pack(data)
def report(t,designs,info):
    total=sum(d['total_project_cost_usd'] for d in t['Items'])
    out=['# Pacific Crest | 13.8 kV conveyance study', '',
        'FA4610-26-R-0031 · Amendment 0002 · 10% design · 15 September 2026',
        '',f'**Recommended program cost USD {total:,.2f}** including contingency and SIOH. Each circuit uses the lowest installed cost among the screened, priced alignments. The cost per foot divides by route station length, independent of parallel sets.',
        '', 'The comparison includes prohibited concepts under RFP 1.4. They are excluded from selection, including any undersized or jam-prone raceway. Table rates are blended labor and equipment per labor hour. The workbook carries unrounded costs.',
        '', '## Basis and qualifications', '',
        'C-101 Rev 4 and E-101 Rev 2 establish the route in feet. Resolve utility depth from SUE, protected trees from the arborist, and wet layers from boring logs. Verify utilities, groundwater and support details before construction. Shield deep cuts, pump below local groundwater and transition EB-20 to Schedule 40 at emergence. Maintain a 4/0 bare copper ground and string empty ducts. Provide 3,000 psi concrete and rack cable along the long walls of precast structures.',
        '', 'Use three single-conductor shielded aluminum cables per set and the full fault at the next tabulated clearing interval. For burial select the next resistivity and depth bin, apply ambient correction and take the lowest rating. Check pulls both ways from 100 lb using the three-conductor correction and outgoing bend pressure with the approved 600 lb/ft ceiling. Pull lengths are polyline feet. Price terminations, risers and rack allowances separately. Allow field sweep tangent space. In the building support rigid conduit at 10 ft intervals, firestop rated penetrations and brace at 40/80 ft.',
        '', 'The labor basis is CA20260022 Mod 5 with burdens on base wages. Apply a 30-day profit month, 15-month bond term, one effective bond rate on the recommended program, quoted waste, August PPI for indexed goods and midpoint escalation. Omit separate area adjustment. Assume an 8 ft manhole cut, 0.5 ft rock base and 7.5 ft structure depth.', '']
    for r in info['rows']:
        i=r['item'];plans=[d for (x,k),d in designs.items() if x==i];d,=[d for d in plans if d['alt']['recommended']=='Y']
        a=d['alt'];v=d['item'];c=Counter()
        for s in d['segments']:c[s['method']]+=s['length_ft']
        out+=['## '+i+' · '+r['a']+' to '+r['b']+' · '+a['type'],'',
            f"**{a['length_ft']:,.1f} ft** · "+', '.join(f'{k} {x:,.1f} ft' for k,x in c.items())+'. '+a['governing_clause'],
            '',f"Use {v['sets']} × {v['cable_size']} at {v['ampacity_per_set_a']:.2f} A/set for {v['design_current_a']:g} A pickup. "
            f"Check {r['fault_ka']:g} kA at {r['time_checked']:g} s per set."
            +(' ACSR '+v['overhead_conductor']+' between riser poles.' if v.get('overhead_conductor') else ''),
            '', '|Type|Permitted|Hours|Labor $/h|Equipment $/h|Materials $|Subcontract $|Total $|$/ft|',
            '|---|---|---:|---:|---:|---:|---:|---:|---:|']
        for p in plans:
            z=p['alt'];h=z['labor_mh']
            out.append(f"|{z['type']}|{z['admissible']}|{h:,.2f}|{z['labor_usd']/h:.2f}|{z['equipment_usd']/h:.2f}|{z['material_usd']:,.2f}|{z['subcontract_usd']:,.2f}|{z['total_project_cost_usd']:,.2f}|{z['cost_per_lf_usd']:,.2f}|")
        out+=['','|Pull direction|ft|Eye lb|Max lb/ft|Minimum D/d|Fill %|','|---|---:|---:|---:|---:|---:|']
        for p in d['pulls']:
            out.append('|{from_id} → {to_id}|{length_ft:.2f}|{max_tension_lb:.2f}|{max_sidewall_lb_per_ft:.2f}|{jam_ratio:.3f}|{fill_pct:.2f}|'.format(**p))
        out+=['']
        if d['flags']:out.append('Resolve before release — '+', '.join(d['flags']))
    out+=['## Cost inputs','','|Classification|Loaded $/h|','|---|---:|']
    for x in t['LaborRates']:out.append('|{}|{:.4f}|'.format(x['class'],x['loaded_rate_usd']))
    out+=['','|Equipment|Source|$/h|','|---|---|---:|']
    for x in t['EquipmentRates']:out.append('|{equipment_id}|{source}|{hourly_rate_usd:.2f}|'.format(**x))
    out+=['','|Takeoff code|Unit|Labor hours/unit|Direct $/unit|','|---|---|---:|---:|']
    rates=set()
    for a in t['Takeoff']:
        rates.add('|{}|{}|{:.4f}|{:.4f}|'.format(a['code'],a['unit'],a['labor_mh']/a['quantity'],sum(a[k] for k in ['labor_usd','equipment_usd','material_usd','subcontract_usd'])/a['quantity']))
    out+=sorted(rates)+['','Subcontract unit rates include minimums and pit charges allocated over the priced crossings.','','## Document exceptions','']
    for z in t['Findings']:out.append('- {document}, {location} — {defect} {correction}'.format(**z))
    return '\n'.join(out)+'\n'
def make(root,estimate):
    t,d,i=estimate
    return pack({'conveyance_study.xlsx':book(root,t),'conveyance_study_report.md':report(t,d,i).encode()})

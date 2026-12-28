"""Publish a simulated, review-only wire study to a new temporary path."""
import io,zipfile,sys,csv,json,hashlib,math,re
from pathlib import Path
from wire_inputs import read,notes
from wire_solve import menu,plans,stats
from wire_book import book,register
import ezdxf,openpyxl
from openpyxl.styles import PatternFill,Font,Alignment
from openpyxl.utils import get_column_letter
HEAD='circuit description from to install_class length_ft sets size material egc_size raceway_trade_in duct_ids design_current_a corrected_ampacity_a vd_load_a vd_pct cumulative_vd_pct ambient_c ccc governing_constraint ocpd_a system_voltage_v phases power_factor r_ohm_per_kft x_ohm_per_kft drop_v'.split()
def schedule(d,p):
    rows=[HEAD]
    for k,r in d.lines.items():
        a=p.lines[k]
        cause=['bus ampacity, VD at main rating' if r.service else 'thermal and lug cap']
        if a.base.size!=a.c.size:cause.append('path drop or common stock')
        if r.bank:cause.append('shared heating')
        if r.tray:cause.append('sun and grouping')
        rows.append([k,r.desc,r.src,r.dst,r.inst,r.length,a.n,a.c.size,a.c.mat,a.g.size,a.trade or '',
            ' '.join(a.ducts),r.demand,a.amp,r.vd,a.pct,p.chain[k],r.ambient,r.ccc,' + '.join(cause),r.oc,r.volt,r.ph,r.pf,a.c.r,a.x,a.volts])
    return [[round(x,7) if isinstance(x,float) else x for x in row] for row in rows]
def drawing(rows):
    doc=ezdxf.new('R2010')
    doc.units=4
    m=doc.modelspace()
    for name,color in [('E-TEXT',7),('E-GRID',8),('E-HEAD',4)]:
        doc.layers.add(name,color=color)
    def put(s,x,y,height=2.35,layer='E-TEXT'):
        m.add_text(str(s),dxfattribs={'height':height,'layer':layer,'width':.79}).set_placement((x,y))
    fields='CIRCUIT SERVICE FROM TO INSTALL FT SETS PHASE MAT EGC RMC-IN DUCTS DESIGN-A ALLOW-A/SET VD-A VD-% PATH-% AMB-C CCC CONTROL OCPD-A VOLTS PH PF R X DROP-V'.split()
    matrix=[fields]
    for rec in rows[1:]:
        x=[str(round(v,4)) if isinstance(v,float) else str(v) for v in rec]
        x[4]='RMC' if 'Raceway' in x[4] else 'CT-R1' if 'tray' in x[4] else x[4].split()[-1]
        matrix.append(x)
    widths=[max(18.,max(map(len,col))*2.3+5) for col in zip(*matrix)]
    W=sum(widths)
    def line(a,b):m.add_line(a,b,dxfattribs={'layer':'E-GRID'})
    for i,row in enumerate(matrix):
        assert len(row)==len(widths)
        x=0
        y=(len(matrix)-i)*8+34
        for text,w in zip(row,widths):
            if text:put(text,x+2,y,layer='E-TEXT' if i else 'E-HEAD')
            if not i:line((x,40),(x,y+6))
            x+=w
        line((0,y+6),(W,y+6))
    line((0,40),(W,40));line((W,40),(W,len(matrix)*8+40))
    ref=re.search(r'PROJECT ([-A-Z0-9]+)',notes('E-601'))[1]
    put(ref+'     /     E-621     LOW VOLTAGE WIRE SCHEDULE',1,len(matrix)*8+54,6,'E-HEAD')
    put('SIMULATION   /   REVIEW ONLY   /   NOT FOR CONSTRUCTION',W-210,len(matrix)*8+54,4,'E-HEAD')
    put('RMC = interior rigid steel conduit. CT-R1 = roof tray. DB = duct bank. CCC = current-carrying conductors per set. EGC = copper equipment ground.',2,28)
    put('VD = voltage drop. PATH includes upstream losses from the service transformer. R and X in ohms per 1000 ft. OCPD = device rating. PF = power factor.',2,20)
    put('PHASE and EGC in AWG unless marked kcmil. Phase XHHW-2 with 90 C corrections and terminal caps. Ground THHN/THWN-2. Verify routing changes before installation.',2,12)
    buf=io.StringIO();doc.write(buf)
    return buf.getvalue().encode()
def workbook(tables):
    w=openpyxl.Workbook()
    for i,(title,rows) in enumerate(tables.items()):
        s=w.create_sheet() if i else w.active
        s.title=title
        for row in rows:s.append(row)
        colmax=[]
        for j,col in enumerate(zip(*rows),1):
            width=min(48,max(14,max(len(str(x)) for x in col)+4))
            colmax.append(width)
            s.column_dimensions[get_column_letter(j)].width=width
        for n,row in enumerate(s.rows,1):
            s.row_dimensions[n].height=max(25,17*max(math.ceil(len(str(c.value))/(width*.8)) for width,c in zip(colmax,row)))
            for cell in row:
                cell.font=Font(name='Calibri',size=11,bold=n==1 or row[0].value=='Total',color='FFFFFF' if n==1 else '13314A')
                cell.fill=PatternFill(fill_type='solid',fgColor='006C69' if n==1 else 'EDF5F5' if n%2==0 else 'FFFFFF')
                cell.alignment=Alignment(vertical='center',wrap_text=True)
                if isinstance(cell.value,float):cell.number_format='#,##0.0000'
        s.freeze_panes='B2';s.auto_filter.ref=s.dimensions;s.sheet_view.showGridLines=False
    dest=io.BytesIO();w.save(dest);return dest.getvalue()
def narrative(d,p,data):
    svc=next(v for v in p.lines.values() if v.r.service)
    fire=next(v for v in p.lines.values() if v.r.fire)
    key=min(p.spare,key=p.spare.get)
    cost=data['cost'];size=sorted({v.c.size for v in p.lines.values() if v.c.area>=100000})
    summary=stats(p)
    start=p.chain[fire.r.id]+(fire.r.locked/fire.r.vd-1)*fire.pct
    n=sum(not r.feeder and not r.fire for r in d.lines.values())
    chains=''.join(f"| {k} | {' > '.join(p.paths[k])} | {p.chain[k]:.4f} | {p.spare[k]:.4f} |\n" for k in d.lines)
    bind=''.join(f"| {k} | {name} | {value:.4f} |\n" for k,a in sorted(p.lines.items()) for name,value in zip(a.ducts,a.heats))
    from wire_choices import minimum_ground
    check=[]
    for k in d.lines:
        a=p.lines[k]
        seed=d.stock.catalog['CU',minimum_ground(a.r)]
        requested=seed.area*a.c.area/a.base.area
        check.append(f"| {k} | {a.c.mat} | {a.base.size} | {a.c.size} | {seed.size} | {math.ceil(requested):,} | {a.g.size} |")
    evidence='\n'.join(check)
    msg=f"""# Feeder allocation and cable study

Simulated design for technical review only. No field authorization is implied.

## Which cumulative limit governs?

The path to {key} has the smallest remaining voltage margin at {p.spare[key]:.4f} percentage points. Voltage drop starts at the T-1 secondary lugs under WRPU ownership terms. At each voltage level the local percentage joins the previous percentages. The LV transformer does not reset upstream losses. The primary calculation adds the loss allowance to nominal demand. The secondary uses rated output. All {n} ordinary branch or branch-equivalent paths inherit the loss already spent upstream. Receptacles use the device demand fraction. Lighting and dedicated equipment use their loads. Fire pump running and starting drops were {p.chain[fire.r.id]:.3f}% and {start:.3f}% with upstream loss included.

| Circuit | Upstream path | Drop % | Margin in points |
|---|---|---:|---:|
{chains}
## Service and shared heat

Use the {svc.r.demand} A bus for service ampacity. The {svc.r.oc} A main device sets the voltage calculation current under the allowed device interpretation. The design puts {svc.n} service sets in {len(d.banks[svc.r.bank].points)} available ducts of {svc.r.bank}. Allocating more space to one load may put its neighbours closer to loaded conductors. I tested assignments together and selected the one with the best worst-case thermal margin for each set combination. Ground image distances use the labelled depths. Connected current per set determines heat from adjacent ducts. The {d.env.native} K m/W native soil does not surround the encasement. The backfill at {d.env.soil} K m/W does, so both mutual and earth terms use that value.

| Circuit | Duct | Heat rise K |
|---|---|---:|
{bind}
Use the measured polyline lengths, the riser schedule and both termination allowances. A two-wire branch carries two loaded conductors. There is no loaded neutral. At the roof the common tray has {sum(a.r.ccc*a.n for a in p.lines.values() if a.r.tray)} loaded conductors. All grounds count toward the {summary['tray_in']:.3f} inch occupied width. Apply solar gain and adjust before testing the uncorrected termination ceiling.

## Ground conductor checks per set

EDS-26 §5.7 uses the thermal minimum as the phase reference. I held the phase material, parallel count, termination limits and heating of the installed arrangement fixed. I screened for current capacity before any voltage-drop screen. The reference is a comparison size and does not add a purchased phase size. The service uses the main device rating for this check.

I multiplied the device-based copper area by selected phase area divided by reference phase area, then rounded up to an available copper size. Minimum areas below are rounded up to whole circular mils for display. A reference need not pass the route voltage limit.

| Circuit | Phase metal | Ampacity reference | Selected phase | Ground base | Minimum cmil | Selected Cu ground |
|---|---|---|---|---|---:|---|
{evidence}

## Procurement

The selected sizes above #1 are {', '.join(size)}. Shared stock can make a larger size cheaper across the whole order. Only eligible sizes use aluminium. All grounding conductors are copper. Use equal lengths and terminations for matched parallel runs. The order spans {summary['footage']:,} conductor feet. The campus price adjustment applies to both material and installation labour on eligible wire only. Installed material is USD {cost['material_usd']:,.2f} and labour is USD {cost['labor_usd']:,.2f}, for USD {p.cost:,.2f}. This is a catalogue search within the implemented assumptions. No claim of field compliance or global optimality is made.
"""
    return chr(96)*3+'json\n'+json.dumps(data,indent=2)+'\n'+chr(96)*3+'\n\n'+msg
def package(d,p,dest):
    tables,info=book(d,p)
    rows=schedule(d,p)
    fp=io.StringIO()
    csv.writer(fp).writerows(rows)
    parts={'wire_schedule.csv':fp.getvalue().encode(),'E-621_wire_schedule.dxf':drawing(rows),'calc_book.xlsx':workbook(tables),
        'design_basis.md':narrative(d,p,info).encode(),'constraint_register.xlsx':workbook(register(d,p))}
    with zipfile.ZipFile(dest,'x',zipfile.ZIP_DEFLATED) as z:
        for name,payload in parts.items():z.writestr(name,payload)
    return hashlib.sha256(Path(dest).read_bytes()).hexdigest()
if __name__=='__main__':
    d=read();m=menu(d);opts=plans(d,m)
    out=[]
    for i,p in enumerate(opts):
        dest=Path(sys.argv[1])/('study%d.zip'%i)
        out.append(dict(index=i,**stats(p),digest=package(d,p,dest)))
    print(json.dumps(out))


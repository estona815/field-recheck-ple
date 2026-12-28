"""Write synchronized Revit interchange, workbooks and decision record."""
import io,sys,json,hashlib,zipfile
from pad_input import path,read,openpyxl,Path
from pad_solve import solve,programs
from pad_register import register
from pad_notes import narrative
from openpyxl.utils import get_column_letter
from openpyxl.styles import Font,PatternFill,Alignment

def encode(obj):
    return json.dumps(obj,indent=2,allow_nan=False,ensure_ascii=False)

def book(source,rows):
    # Retain the machine interface. Keep internal instructions in the source only.
    template=openpyxl.load_workbook(path(source),read_only=True)
    ref=template.worksheets[0]
    header=[cell.value for cell in ref[1]]
    wb=openpyxl.Workbook()
    ws=wb.active
    ws.title=ref.title
    ws.append(header)
    template.close()
    for i,item in enumerate(rows,2):
        for j,value in enumerate(([item[n] for n in header] if isinstance(item,dict) else item),1):
            ws.cell(i,j).value=value
    for j,key in enumerate(header,1):
        wide=key in ('document','requirement','resolution','value')
        ws.column_dimensions[get_column_letter(j)].width=46 if wide else max(len(key)+3,14)
        for i in range(1,len(rows)+2):
            c=ws.cell(i,j)
            c.font=Font(name='Calibri',size=11,bold=i==1,color='FFFFFF' if i==1 else '143746')
            c.alignment=Alignment(wrap_text=True,vertical='center')
            c.fill=PatternFill('solid',fgColor='144C58' if i==1 else 'E8F2F3' if i%2==0 else 'FFFFFF')
            if c.data_type=='n' and isinstance(c.value,float):c.number_format='0.0#####'
            ws.row_dimensions[i].height=49 if 'register' in source else 27
    ws.auto_filter.ref=ws.dimensions
    ws.freeze_panes='C2'
    out=io.BytesIO()
    wb.save(out)
    return out.getvalue()

def foundation(c):
    g=c.g
    return dict(foundation_type='IMPROVED_SPREAD' if c.pier else 'SPREAD',B_in=int(12*g.B),L_in=int(12*g.L),
                thickness_in=g.rc.h,bearing_depth_in=int(c.D*12),bearing_stratum='I'*(c.layer+1),
                reinforcement_ratio=g.rc.rho,bar_size=g.rc.n,bar_spacing_in=g.rc.sp,
                q_net_ksf=g.net,q_allow_net_ksf=c.qa,settlement_in=c.s,
                pier_count=c.pier,pier_diameter_in=30 if c.pier else 0,pier_depth_ft=c.h,
                area_replacement_ratio=c.ra,top_of_pier_stress_psf=c.stress,
                governing_constraint=c.control[1],**c.wall)

def build(f,pads,alts,rows,choice):
    policy=next(iter(pads.values())).policy
    cost,bits,rigs=choice
    chosen={k:alts[k][b] for k,b in zip(pads,bits)}
    improved=[k for k,x in chosen.items() if x.improved]
    common=dict(rigs_mobilised=rigs,mobilisation_cost_usd=40000*rigs,pads_improved=improved)
    ground=dict(stress_concentration_ratio_ns=policy.ns,pier_diameter_in=30,**common,
        rig_assignments={f'RIG-{j+1}':improved[j*2:j*2+2] for j in range(rigs)},
        modulus_tests={k:1 for k in improved},pads={})
    geo=dict(project=dict(campus_total_cost_usd=round(cost,2),frost_depth_in=f['frost_depth_in'],afi_100yr_F_days=f['afi_100yr_F_days']),pads={})
    plan=dict(frost=f,pads={},campus=dict(**common,total_cost_usd=round(cost,2)),
              rejected_criteria=['UFC 3-220-10N (2005) cancelled','UFC 3-220-01N (2005) cancelled','Structural Rev 1 superseded','GDR Addendum 1 superseded','Adjacent parcel inapplicable',f"{f['superseded_product_period']} AFI superseded",'GEC 6 bridge movement guidance','EM 1110-2-2104 Table 3-1 hydraulic factors','Presumptive bearing pressure','Deep foundations'])
    sched=[]
    mx=['# Foundation feasibility and quantities','Pad totals include pumping and testing. Direct costs exclude these allowances and rig charges. Net pressures in ksf. Settlements in inches. β is shown as a fraction of the allowable.']
    for k,x in chosen.items():
        p=pads[k]
        tag='IMPROVED_SPREAD' if x.improved else 'SPREAD'
        shallow,rap=alts[k]
        plan['pads'][k]=dict(governing_constraint=x.control,foundation_decision=tag,
            spread_only_cost_usd=round(shallow.cost,2),improved_cost_usd=round(rap.cost,2))
        if x.improved:
            ground['pads'][k]=dict(stiffness_modulus_pci=p.kg,treatment_depth_ft=max(c.h for c in x.line),
                                     total_pier_lf=sum(c.h*c.pier for c in x.line))
        info=dict(**p.info,bearing_depth_in=int(12*x.D),improved=x.improved,governing_constraint=x.control,
                      dewatering_days=x.days,foundations={})
        geo['pads'][k]=info
        mx+=['',f'## {k}',f'SPREAD USD {shallow.cost:,.2f} at {shallow.D} ft vs IMPROVED_SPREAD USD {rap.cost:,.2f} at {rap.D} ft. Select {tag} in the campus programme. {x.days} pumping days. Controlling check {x.control}.',
             '', '|Tag|P kip|Pu kip|I base ft|q|Meyerhof|Hansen|Terzaghi|Adopted|Settlement|500β|Control|Spread USD|Improved USD|',
             '|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|---:|---:|']
        for c,a,b in zip(x.line,shallow.line,rap.line):
            u=c.unit
            val=foundation(c)
            info['foundations'][u.tag]=val
            sched.append(dict(pad=k,foundation_tag=u.tag,fc_psi=p.fc,max_wcm=p.info['max_wcm'],**val))
            mx.append(f'|{u.tag}|{u.service:g}|{u.strength:g}|{u.z1}|{c.g.net:.3f}|{c.vals[0]:.3f}|{c.vals[1]:.3f}|{c.vals[2]:.3f}|{c.qa:.3f}|{c.s:.4f}|{c.beta:.3f}|{c.control[1]}|{a.cost:.2f}|{b.cost:.2f}|')
        for c in x.line:
            if c.wall:
                mx+=['',f"{c.unit.tag} sliding FS {c.wall['sliding_fs']:.3f}, eccentricity {c.wall['eccentricity_in']:.3f} in versus middle-third bound {c.g.B*2:.2f} in, uplift FS {c.wall['uplift_fs']:.3f}."]
        mx+=['','|Tag|One-way ratio|Punching ratio|Mat count|Pier LF|Ra|Top psf|','|---|---:|---:|---:|---:|---:|---:|']
        for c in x.line:
            mx.append(f'|{c.unit.tag}|{c.g.rc.v:.3f}|{c.g.rc.punch:.3f}|{c.g.rc.split}|{c.pier*c.h}|{c.ra:.4f}|{c.stress:.0f}|')
    fence=chr(96)*3
    basis=fence+'json\n'+encode(plan)+'\n'+fence+'\n\n'+narrative(f,plan,pads,alts,rows)+'\n'
    return {'foundation_geometry.json':encode(geo),'ground_improvement_plan.json':encode(ground),
        'foundation_schedule.xlsx':book('schedule_TEMPLATE',sched),'constraint_register.xlsx':book('register_template',register(f,pads)),
        'design_basis.md':basis,'foundation_feasibility_matrix.md':'\n'.join(mx)+'\n'}

def issue(d,f,pads,alts):
    rows=programs(alts)
    opts=[rows[1],next(r for r in rows if not any(r[1])),rows[0]]
    opts.sort(key=lambda r:r[1])
    result=[]
    for i,row in enumerate(opts):
        out=d/f'study{i}.zip'
        files=build(f,pads,alts,rows,row)
        with zipfile.ZipFile(out,'x',zipfile.ZIP_DEFLATED) as z:
            for name,data in files.items():z.writestr(name,data)
        result.append(dict(index=i,total_usd=round(row[0],2),rigs=row[2],improved=sum(row[1]),digest=hashlib.sha256(out.read_bytes()).hexdigest()))
    print(json.dumps(result))

if __name__=='__main__':
    f,pads=read()
    issue(Path(sys.argv[1]),f,pads,{k:list(solve(p)) for k,p in pads.items()})

from select_tower import *
from openpyxl.styles import Font,PatternFill,Alignment
from openpyxl.utils import get_column_letter
from ezdxf import units,zoom

def scalar(v):
    if isinstance(v,str):return v
    n=float(np.asarray(v).item())
    assert math.isfinite(n)
    return int(n) if n.is_integer() else n

def tables(v,w):
    r,p=v.r,v.p
    s,t,y=r.s,r.design,r.fail
    keys=doc('DC-02')
    vals=[[w.wet,p.design,t.heat,t.flow,t.delta,t.t-w.wet,t.t,t.t+t.delta,t.ratio,t.on,w.fail,y.cap,w.cold],
         np.stack([np.ravel(col) for col in [w.w,w.d,w.h,s.tons,s.n,s.on,s.flow,s.air,s.duty,s.delta,s.t,s.t+s.delta,
                   s.kw,s.fan,s.pumps,s.total,r.ann[-1]]]).T,
         ['saturated-exit',*[a@w.h*.06 for a in r.ann],r.peak[-1]*1440,r.z,r.limit,r.psi],
         [*[a@w.h for a in (s.kw,s.fan,s.pumps,s.total)],r.load,p.spare],
         [*r.price,v.base,v.base-r.price[-1]]]
    excel=openpyxl.Workbook()
    for j,rows in enumerate(vals):
        name=keys[185+2*j]
        cols=keys[186+2*j].split(' - ')[0].split(', ')
        tab=excel.active if not j else excel.create_sheet()
        tab.title=name
        tab.sheet_view.showGridLines=False
        tab.sheet_properties.pageSetUpPr.fitToPage=True
        tab.page_setup.fitToWidth=1
        tab.page_setup.fitToHeight=0 if j==1 else 1
        tab.page_setup.orientation='landscape' if j==1 else 'portrait'
        tab.sheet_properties.tabColor='007D74' if j==1 else '213E56'
        if j==1:
            assert rows.shape==(len(w.h),len(cols))
            tab.append(cols)
            for row in rows:tab.append([scalar(a) for a in row])
            tab.freeze_panes='D2';tab.print_title_rows='1:1';tab.auto_filter.ref=tab.dimensions
        else:
            for a,u in zip(cols,rows,strict=True):tab.append([a,scalar(u)])
        for i,row in enumerate(tab.rows):
            tab.row_dimensions[i+1].height=21 if j!=1 else 17
            for h,cel in enumerate(row):
                accent=(j==1 and i==0) or (j!=1 and h==0)
                cel.fill=PatternFill('solid',fgColor=('16415C' if i%2==0 else '20536A') if accent else ('E6F4F2' if i%2==0 else 'F7FAFC'))
                cel.font=Font(name='Calibri',size=10,bold=accent,color='FFFFFF' if accent else '14384F')
                if cel.data_type=='n':cel.number_format='#,##0.0000'
                cel.alignment=Alignment(horizontal='left' if accent else 'right',indent=1)
        for h in range(1,tab.max_column+1):
            tab.column_dimensions[get_column_letter(h)].width=max(16,len(cols[h-1])+6) if j==1 else (38 if h==1 else 26)
        tab.oddHeader.center.text=v.p.name+'  |  '+name
        tab.oddFooter.right.text='Rev 1     &P / &N'
    out=io.BytesIO();excel.save(out)
    return out.getvalue()

def drawing(v,w):
    d=ezdxf.new('R2010',units=units.FT)
    plan,sch,title,notes='M-CTWR-PLAN','M-CTWR-SCHD','G-TBLK','M-ANNO'
    for l,col in [(plan,5),(sch,7),(title,3),(notes,4)]:d.layers.add(l,color=col)
    m=d.modelspace()
    def label(x,y,h,l,t):
        m.add_text(t,dxfattribs={'layer':l,'height':h,'insert':(x,y)})
    def box(rect,l):
        x,y,r,t=rect
        m.add_lwpolyline([(x,y),(r,y),(r,t),(x,t)],close=True,dxfattribs={'layer':l})
    left,bot,right,top=v.pos.zone
    box(v.pos.zone,notes)
    label(left,top+2,1.1,notes,'01   EQUIPMENT ZONE    /    M-401 REV C    /    PLAN IN FEET')
    label(left,bot-3,.94,notes,'Maintain inlet aisles and 4 ft under each basin. Provide isolation and equalization.')
    c,r=v.c,v.r
    values=[c.name,v.per,c.hp,c.eff,c.pole,c.encl,'DE-2',r.drift,'SS-304',c.weight,c.db]
    plant=[v.k,v.q*v.p.n,w.wet,v.scheduled,r.design.delta,v.scheduled-w.wet,v.f,v.o,r.z,4,
           'SATURATED-EXIT','YES' if w.cold<=32 else 'NO','YES','YES']
    def fields(tag,x,y,ix,values):
        for j,(key,val) in enumerate(zip(doc('DC-02')[ix].split(', '),values,strict=True)):
            raw=scalar(val)
            txt=raw if isinstance(raw,str) else format(raw,'.10g')
            label(x,y-j*1.65,.77,sch,f'{tag} {key} {txt}')
    for i,rect in enumerate(v.pos.boxes):
        tag=f'CT-{i+1}';box(rect,plan)
        x,y,x2,y2=rect
        label((x+x2)/2-2,(y+y2)/2,1.17,notes,tag)
        fields(tag,right+6+i%2*25,top-2-22*(i//2),174,values)
    fields('PLANT',left,bot-9,176,plant)
    label(left,bot-6,1.15,notes,'02   PLANT CONTROL AND DESIGN POINT')
    label(right+6,top+2,1.15,notes,'03   INDIVIDUAL CELL SCHEDULE')
    label(left+39,bot-9,1.15,notes,'04   OPERATING NOTES')
    for i,t in enumerate(['Dedicated condenser pumps follow active chillers.','Use the least number of chillers able to carry actual load.',
            'Maintain distribution minimum by isolating cells as required.','Modulate VFDs together. Use bypass to prevent overcooling.',
            'Meter makeup separately and control purge by conductivity.','Use F-VF film fill. Verify CTI certification before procurement.',
            'Confirm fan nameplate and all service clearances before release.']):
        label(left+39,bot-12-i*2.35,.92,notes,t)
    box((left-3,bot-44,right+55,bot-35),title)
    label(left,bot-40,1.85,title,f'{v.p.name}   /   HEAT REJECTION    |    CT SCHEDULE & SUPPORTS')
    label(right+21,bot-40,1.35,title,'REVISION 1   |   DESIGN')
    zoom.extents(m,factor=1.07)
    out=io.StringIO();d.write(out)
    return out.getvalue().encode()

def selection(p,cs,w,chem,b,cf,record,which):
    price,margin,name,k,q,f,o=record[which]
    c=one(x for x in cs if x.name==name)
    pos=place(p,c,k)
    r=batch(p,c,k,q,f,o,w,chem,b,cf,True)
    assert r.valid.item() and r.slack.item()>=0 and abs(price-r.price[-1].item())<.1
    supply=r.design.t.item()
    scheduled=math.ceil(supply*10+.05)/10
    per=p.n*q/k
    margins={'water allocation':1-r.make.item()/p.alloc,'electrical capacity':1-r.load.item()/p.spare,
             'roof area':pos.roof,'structural capacity':pos.struct,
             'condenser flow limit':min(q/p.low-1,1-q/p.high,per/c.lo-1,1-per/c.hi),
             'tower capability':(scheduled-supply)/(scheduled-w.wet)}
    governed=min(margins,key=margins.get)
    assert margins[governed]>=0
    return Row(p=p,c=c,k=k,q=q,f=f,o=o,per=per,r=r,pos=pos,base=record['base'],count=record['count'],
               feasible=record['feasible'],scheduled=scheduled,governed=governed,margins=margins)

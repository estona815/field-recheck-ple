"""Create flowing, literally numbered Word sections and an auditable workbook for the simulation."""
import re,io,zipfile,datetime,math
import openpyxl
from openpyxl.styles import Font,PatternFill,Alignment
from openpyxl.utils import get_column_letter
from xml.sax.saxutils import escape
from spec_edit import compile_sections
import spec_feeders,spec_emergency,spec_light
def pack(members):
    stream=io.BytesIO()
    with zipfile.ZipFile(stream,'w') as z:
        for name,raw in sorted(members.items()):
            z.writestr(zipfile.ZipInfo(name,(2000,1,1,0,0,0)),raw,compress_type=zipfile.ZIP_DEFLATED)
    return stream.getvalue()
def document(paras):
    # A literal, editable representation of SOW 3.3 and UFS 1-300-02. No automatic list counters.
    ns='http://schemas.openxmlformats.org/'
    head='<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
    types=head+f'<Types xmlns="{ns}package/2006/content-types"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Default Extension="xml" ContentType="application/xml"/><Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/><Override PartName="/word/footer1.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.footer+xml"/></Types>'
    rel=lambda typ,dest:head+f'<Relationships xmlns="{ns}package/2006/relationships"><Relationship Id="rId1" Type="{ns}officeDocument/2006/relationships/{typ}" Target="{dest}"/></Relationships>'
    wn=ns+'wordprocessingml/2006/main'
    ft=head+f'<w:ftr xmlns:w="{wn}"><w:p><w:pPr><w:jc w:val="right"/></w:pPr><w:r><w:rPr><w:sz w:val="18"/></w:rPr><w:t xml:space="preserve">{paras[0][1]}    /    </w:t></w:r><w:fldSimple w:instr="PAGE"/></w:p></w:ftr>'
    out=[head+f'<w:document xmlns:w="{wn}" xmlns:r="{ns}officeDocument/2006/relationships"><w:body>']
    for kind,s in paras:
        assert not re.search(r'[\[\]]|_{2,}',s)
        emphasis=kind in ('head','part','title','label')
        center=kind in ('head','end')
        size={'head':25,'part':24,'title':22}.get(kind,21)
        edges=''.join(['<w:keepNext/>' if emphasis else '','<w:widowControl/>','<w:jc w:val="center"/>' if center else '',
                '<w:ind w:left="420"/>' if kind=='line' else '',f'<w:spacing w:before="{160 if emphasis else 20}" w:after="85" w:line="254" w:lineRule="auto"/>'])
        attr='<w:rFonts w:ascii="Arial" w:hAnsi="Arial"/>'+('<w:b/><w:color w:val="183D54"/>' if emphasis else '')+f'<w:sz w:val="{size}"/>'
        out.append(f'<w:p><w:pPr>{edges}</w:pPr><w:r><w:rPr>{attr}</w:rPr><w:t xml:space="preserve">{escape(s)}</w:t></w:r></w:p>')
    out.append('<w:sectPr><w:footerReference w:type="default" r:id="rId1"/><w:pgSz w:w="12240" w:h="15840"/><w:pgMar w:top="1260" w:right="1440" w:bottom="1260" w:left="1440" w:header="540" w:footer="640" w:gutter="0"/></w:sectPr></w:body></w:document>')
    return pack({'[Content_Types].xml':types,'_rels/.rels':rel('officeDocument','word/document.xml'),'word/document.xml':''.join(out),'word/_rels/document.xml.rels':rel('footer','footer1.xml'),'word/footer1.xml':ft})
def workbook(t):
    w=openpyxl.Workbook();w.properties.creator='Design study';w.properties.created=datetime.datetime(2000,1,1)
    for j,n in enumerate(('Sections','Feeders','ShortCircuit','Photometric','StepLoad','Register','Findings')):
        sh=w.create_sheet(n) if j else w.active;sh.title=n
        rows=t[n]
        cols={'Register':'req_id document clause requirement value applies_to'.split(),'Findings':'finding_id document location defect correction'.split()}.get(n,list(rows[0]))
        cols+=sorted(set().union(*(set(v) for v in rows))-set(cols))
        sh.append(cols)
        for r in rows:
            vs=[r.get(c) for c in cols]
            sh.append([str(v) if isinstance(v,(tuple,dict,list)) else v for v in vs])
        sh.freeze_panes='B2';sh.auto_filter.ref=sh.dimensions;sh.sheet_view.showGridLines=False
        sh.page_setup.orientation='landscape';sh.page_setup.fitToWidth=1;sh.page_setup.fitToHeight=0
        sh.sheet_properties.pageSetUpPr.fitToPage=True;sh.print_title_rows='1:1'
        for col,k in enumerate(cols,1):
            wd=max(14,min(67,max([len(k)+4]+[len(str(v.get(k,'')))+3 for v in rows])))
            sh.column_dimensions[get_column_letter(col)].width=wd
            for i in range(1,sh.max_row+1):
                c=sh.cell(i,col)
                if i==1:
                    c.font=Font(bold=True,color='FFFFFF',name='Calibri',size=11)
                    c.fill=PatternFill('solid',fgColor='183D54');sh.row_dimensions[1].height=27
                elif i%2==0:c.fill=PatternFill('solid',fgColor='EBF4F5')
                c.alignment=Alignment(vertical='center',wrap_text=True)
                if isinstance(c.value,float):c.number_format='0.0000'
                if i>1 and isinstance(c.value,str):
                    sh.row_dimensions[i].height=max(sh.row_dimensions[i].height or 20,min(390,17*math.ceil(len(c.value)/(.8*wd))+6))
        if n=='Photometric':
            sh['G1'].number_format='General'
    output=io.BytesIO();w.save(output)
    with zipfile.ZipFile(output) as z:files={s:z.read(s) for s in z.namelist()}
    files['docProps/core.xml']=re.sub(rb'\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ',b'2000-01-01T00:00:00Z',files['docProps/core.xml'])
    return pack(files)
def calculate(root):
    pages,t=compile_sections(root,[m.build(root) for m in (spec_feeders,spec_light,spec_emergency)])
    out={'specs/'+k.replace(' ','_')+'.docx':document(v) for k,v in pages.items()}
    out['design_basis.xlsx']=workbook(t)
    return pack(out),t

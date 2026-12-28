"""Generate a private draft from the live calculation and checked source language."""
from exposure import *
from docx.shared import Pt, Inches, RGBColor
from docx.oxml.ns import qn
from zipfile import ZipFile
def make(root,dest):
    q=analyze(root)
    doc=Document()
    sec=doc.sections[0]
    sec.page_width=Inches(8.5);sec.page_height=Inches(11)
    sec.left_margin=sec.right_margin=sec.top_margin=sec.bottom_margin=Inches(1)
    for key,size in [('Normal',12),('Heading 1',15),('Title',18),('Subtitle',11)]:
        style=doc.styles[key]
        font=style.font
        font.name='Times New Roman';font.size=Pt(size);font.bold=key in ('Heading 1','Title')
        font.color.rgb=RGBColor(0,0,0)
        r=style.element.get_or_add_rPr()
        for k in ('asciiTheme','hAnsiTheme','eastAsiaTheme','cstheme'):
            r.rFonts.attrib.pop(qn('w:'+k),None)
        for tag in ('spacing','kern'):
            for child in r.findall(qn('w:'+tag)):r.remove(child)
        f=style.paragraph_format
        f.line_spacing=1.10;f.space_before=Pt(10 if key=='Heading 1' else 0);f.space_after=Pt(6)
        f.widow_control=True
        for border in list(style.element.iter(qn('w:pBdr'))):border.getparent().remove(border)
    def body(s,style='Normal',bold=False):
        p=doc.add_paragraph(style=style)
        run=p.add_run(s)
        if bold:run.bold=True
        return p
    def h(s):return body(s,'Heading 1')
    from narrative import compose
    compose(q,body,h)
    with dest.open('xb') as f:doc.save(f)
    with ZipFile(dest) as z:assert not z.testzip()
    assert [p.text for p in doc.paragraphs]==[p.text for p in Document(dest).paragraphs]
if __name__=='__main__':make(Path.cwd(),Path(sys.argv[1]))

"""Material assumptions for this private, document-specific branch. Stop on contradictory records."""
from exposure import *
from PIL import Image
def collect(root):
    q=analyze(root)
    folder=only((root/'Projects').glob('*/Validation/*companion*csv')).parent.parent
    lab=list((folder/'Validation').glob('*.pdf'))
    assert len(lab)==2
    for f in lab:
        s=readpdf(f)
        assert q['test'] in s and all(t in s.lower() for t in ['truss','galvanized','siliceous'])
    csvsource=only((folder/'Validation').glob('*revised*.csv'))
    assert 'post-test' in csvsource.read_text().lower()
    with Image.open(only((folder/'Geometry').glob('*assembly*section*.png'))) as img:
        img.verify()
    c=Document(only((root/'Firm/QA/Reviews').glob('*checklist.docx')))
    rows=only(t for t in c.tables if len(t.columns)==4 and any('u_val' in r.cells[1].text for r in t.rows))
    closed={int(r.cells[0].text) for r in rows.rows[1:] if '[X]' in r.cells[2].text}
    assert len(rows.rows)>1
    assert any('u_val' in r.cells[1].text for r in rows.rows[1:])
    choices=[dict(index=0,minutes=q['alt'],source='third party amendment only',allowed=False),
             dict(index=1,minutes=q['measured'],source='signed lab reference',allowed=True)]
    return choices
if __name__=='__main__':print(json.dumps(collect(Path.cwd())))

"""Extract headings from explicitly issued local standards. No disclosure of paragraphs outside the review environment."""
from sheet_graph import *
from functools import lru_cache
keys={'fc':'fc_*','er':'er_1165*','rec':'erdc*','back':'er_415*','cad':'aec_cad_standard_r6_2*','gfx':'aec_graphics*'}
def path(k):return one(k,(P/'standards').glob(keys[k]))
@lru_cache(maxsize=2)
def pages(k):
    with pymupdf.open(path(k)) as doc:return [' '.join(p.get_text().split()) for p in doc]
if __name__=='__main__':
    import sys
    for query in sys.argv[1:]:
        k,s=query.split(':',1)
        for i,page in enumerate(pages(k)):
            m=re.search(s,page,re.I)
            if m:print(k,i+1,page[max(m.start()-42,0):m.end()+62])

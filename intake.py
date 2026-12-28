"""Read the controlling design record from participant documents, without external lookups."""
from pathlib import Path
import re,zipfile,xml.etree.ElementTree as et,csv,math,json,sys,io
from functools import lru_cache
import fitz,openpyxl,ezdxf,numpy as np
def one(seq):
    a,=list(seq)
    return a
@lru_cache(None)
def find(tag):
    return one(Path('.').glob(tag+'*') if '/' in tag else Path('.').glob('*/'+tag+'*'))
@lru_cache(None)
def doc(tag):
    with zipfile.ZipFile(find(tag)) as f:
        t=et.fromstring(f.read('word/document.xml'))
        return [''.join(x.text or '' for x in par.findall('.//{*}t')).strip() for par in t.findall('.//{*}p')]
@lru_cache(None)
def pdf(tag):
    with fitz.open(find(tag)) as w:return [' '.join(g.get_text().split()) for g in w]
@lru_cache(None)
def book(tag):
    return openpyxl.load_workbook(find(tag),read_only=True,data_only=True)
def table(tag,sheet=0):
    w=book(tag)
    return [tuple(row) for row in (w.worksheets[sheet] if isinstance(sheet,int) else w[sheet]).values if any(x is not None for x in row)]
def capture(p,t,cast=float):
    m=re.search(p,t,re.I)
    if not m:raise ValueError(p)
    return cast(m[1].replace(',','') if cast==float else m[1])
def nums(t):return [float(x.replace(',','')) for x in re.findall(r'\d+(?:,\d{3})*(?:\.\d+)?',t)]

"""Reconcile the identifiers and technical references of a Division 26 input packet."""
from dataclasses import dataclass
from pathlib import Path
import re
from xml.etree import ElementTree as ET
from zipfile import ZipFile
import pymupdf

def single(xs,field):
    values=list(xs)
    if len(values)!=1:
        raise ValueError("Missing or ambiguous "+field)
    return values[0]

def capture(pattern,text,field):
    return single(re.findall(pattern,text),field)

def regular(root,glob):
    f=single(Path(root).glob(glob),glob.split('/')[0])
    if f.resolve()!=f.absolute() or not f.is_file():
        raise ValueError('Unexpected reference file')
    return f

def word(path):
    with ZipFile(path)as z:
        xml=ET.fromstring(z.read('word/document.xml'))
    return [' '.join(''.join(v.text or ''for v in row.iterfind('.//{*}t')).split())
            for row in xml.iterfind('.//{*}p')]

@dataclass(frozen=True)
class References:
    contract:str
    building:str
    rev:str
    equipment:str
    active:str
    retired:str
    kva:str
    @property
    def opr(self):return 'OPR Building '+self.building+' Rev '+self.rev
    @property
    def sow(self):return 'SOW '+self.contract
    @property
    def drawing(self):return Path(self.equipment).stem.replace('_Rev',' Rev ')

def identify(names,scope,owner,directive):
    sow,opr,change,model,latest,former=names
    identifier=r'(?<![A-Z0-9])[A-Z0-9]{5,8}-\d{2}-[A-Z]-\d{4}(?![A-Z0-9])'
    code=capture(identifier,sow,'SOW reference')
    b,rev=capture(r'OPR_Building_(\d+)_Rev([A-Z])\.docx$',opr,'owner reference')
    mid=capture(r'^BLDG(\d+)-E_Rev[A-Z]\.ifc$',model,'electrical model')
    if set(re.findall(identifier,scope))!={code} or mid!=b:
        raise ValueError('Contract and model identity')
    if not all(set(re.findall(r'\bBuilding (\d+)\b',s))=={b} for s in [scope,owner,directive]):
        raise ValueError('Building mismatch')
    if not re.search(r'Building '+b+r', Revision '+rev+r'\b',owner):
        raise ValueError('Owner issue')
    active,old=[capture(r'^(UP-\d+)_.*_Rev(\d+)\.pdf$',n,'letter reference')for n in (latest,former)]
    if not(active[0]==old[0]=='UP-'+b and int(active[1])>int(old[1])):
        raise ValueError('Service revision')
    current,previous=(' Rev '.join(v)for v in (active,old))
    if current not in scope or current not in directive or previous not in directive or 'superseded' not in directive:
        raise ValueError('Directive mismatch')
    kva=capture(r'transformer to ([\d.]+) kVA',directive,'change rating')
    return References(code,b,rev,model,current,previous,kva)

def references(root):
    a,b,c,d,e,f=[regular(root,k)for k in (
        '00_contract/SOW*.docx','01_owner/OPR*RevB.docx','00_contract/DD-03*docx',
        '50_bim/*-E_Rev*.ifc','40_studies/UP-*Rev2.pdf','40_studies/UP-*Rev1.pdf')]
    return identify([x.name for x in (a,b,c,d,e,f)],*(' '.join(word(x)) for x in (a,b,c)))

def annunciator(owner):
    return capture(r'\bremote annunciator at the ([a-zA-Z -]+), Room (\d+)\b',owner,'annunciator location')

def reference_intro(section,flatten):
    text=[' '.join(flatten(x).split())for x in section.iter('TXT')]
    return single((s for s in text if s.startswith('The publications listed') and s.endswith('only.')),'reference preamble')

def terms(root):
    sow=word(regular(root,'00_contract/SOW*.docx'))
    owner=word(regular(root,'01_owner/OPR*RevB.docx'))
    with pymupdf.open(regular(root,'01_owner/IES*Rev4.pdf')) as pages:
        standard=' '.join(' '.join(page.get_text().split())for page in pages)
    system=single((x for x in sow if x.startswith('3.5 ')),'study scope')
    studies=capture(r'performs the ([\w ,/-]+ studies) on ',system,'study types')
    buses=capture(r'bus \(([A-Z0-9, -]+)\)',system,'bus coverage').split(', ')
    if len(buses)<2 or len(buses)!=len(set(buses)) or not all(re.fullmatch(r'[A-Z][A-Z0-9-]*',v)for v in buses):
        raise ValueError('Study buses')
    duty=capture(r'(energy-reducing [a-z -]+ indicator) as ',' '.join(owner),'main duty')
    raceway=capture(r'in slabs, with ([A-Za-z -]+ risers);',standard,'transition')
    system_gnd=capture(r'outside the foundation, bonded to the ([\w -]+);',standard,'bonding')
    concealed,height=capture(r'Raceways: ([A-Z]+ [a-z ]+); RMC exposed below (\d+) ft',standard,'conduit transitions')
    grade=capture(r'\bFuel: ([\w -]+ No\. \d+ diesel); biodiesel blends are not permitted\.',standard,'fuel restrictions')
    tags,importance,other=capture(r'distribution \(([A-Z0-9, -]+)\) and emergency (?:system )?raceways\. [A-Za-z ]+ Ip = ([\d.]+) for [a-z ]+ and (\d\.\d) for',standard,'importance factors')
    testing=capture(r'testing by an ([\w -]+ ATS)\.',' '.join(owner),'testing provider')
    containment=capture(r'full load minimum in a ([\w -]+ tank with [\w -]+);',standard,'containment')
    filing=capture(r'Contractor submits the ([\w -]+ certificate to the [\w -]+ office)\.',standard,'permit record')
    return dict(grade=grade,concealed=concealed,height=height,studies=studies,buses=', '.join(buses[:-1])+' and '+buses[-1],duty=duty,
        raceway=raceway,bond=system_gnd,tags=tags,importance=importance,other=other,
        testing=testing[0].upper()+testing[1:],tank=containment,filing=filing)

def headings(root):
    sow=word(regular(root,'00_contract/SOW*.docx'))
    clause=single((v for v in sow if v.startswith('3.9 ')),'cross references')
    pairs=re.findall(r'(26 \d\d \d\d) (.+?)(?:;|\. Those)',clause.split('submittal:')[-1])
    if len(pairs)!=len(dict(pairs)):raise ValueError('Duplicate cross reference')
    return dict(pairs)

def cite(headings,code):
    label=headings[code]
    if not re.fullmatch(r'[A-Z][A-Z /-]+',label):raise ValueError('Unrecognized section heading')
    return 'Section '+code+' '+label

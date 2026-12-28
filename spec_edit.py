"""Project manual editor. Operate on current participant SpecsIntact trees at inference time."""
from pathlib import Path
from xml.etree import ElementTree as ET
from collections import defaultdict
from zipfile import ZipFile
import re,pymupdf,openpyxl
import spec_references as ref
def one(root,p):
    f,=root.glob(p)
    if f.is_symlink() or not f.is_file():raise ValueError('single regular file required')
    return f
def textdoc(root,p):
    with ZipFile(one(root,p)) as z:
        return [''.join(v.text or '' for v in x.iter() if v.tag.endswith('}t')).strip()
                for x in ET.fromstring(z.read('word/document.xml')).iter() if x.tag.endswith('}p')]
def clean(v):return ' '.join(v.split())
def brief(root):
    refs=ref.references(root)
    sow=textdoc(root,'00_contract/SOW*.docx')
    opr=textdoc(root,'01_owner/OPR*RevB.docx')
    with pymupdf.open(one(root,'01_owner/IES*Rev4.pdf')) as pdf:ies=clean(' '.join(x.get_text() for x in pdf))
    assert 'Army design-bid-build' in ' '.join(sow) and 'English (inch-pound)' in ' '.join(sow)
    scope=next(x for x in sow if x.startswith('3.9 '))
    included=dict(re.findall(r'(26 \d\d \d\d) (.+?)(?:;|\. The following|$)',scope.split('. The following')[0]))
    assert len(included)==6
    cross=dict(re.findall(r'(26 \d\d \d\d) (.+?)(?:;|\. Those)',scope.split('submittal:')[-1]))
    other=sow[sow.index('section')+2:]
    manual={**dict(zip(other[::2],other[1::2])),**cross,**included}
    sections={};register=[];findings=[]
    for k,v in included.items():
        f=one(root,'20_guide_specifications/UFGS*SpecsIntact/'+k+'.SEC')
        sec=ET.parse(f).getroot()
        assert clean(sec.findtext('SCN'))=='SECTION '+k
        title=clean(sec.findtext('STL'))
        manual[k]=title
        sections[k]=sec
        if title!=v:findings.append(dict(document=f'{refs.sow}',location='3.9 '+k,defect='Short title '+v+' differs from furnished heading '+title+'.',correction='Use the UFGS title and keep task order scope.'))
    def add(doc,clause,what,value,applies):
        register.append(dict(document=doc,clause=clause,requirement=what,value=value,applies_to=applies))
    allsec=', '.join(included)
    for v in sow:
        if re.match(r'(?:1\.[245]|2\.[12]|3\.[1-9]) ',v):
            num,body=v.split(' ',1)
            add(f'{refs.sow}',num,body.split('. ')[0],body[:800],allsec)
    for n in re.finditer(r'(?<!\S)(\d+\.\d+) (.*?)(?= \d+\.\d+ [A-Z]|$)',ies):
        clause,body=n.groups()
        if clause[0] not in ('1','4','5','6','7','8','9') or len(clause)>3:continue
        add('IES-26 Rev 4',clause,'Apply the current installation criteria',body,allsec)
    for v in opr:
        if re.match(r'[456]\.\d+ ',v):
            n,body=v.split(' ',1)
            add(refs.opr,n,body.split(':')[0][:80],body,allsec)
    add('UFS 1-300-02 (2025)','Part 2, Section format','Use project sections and numbered paragraphs','Three parts, inch-pound units, tagged submittals',allsec)
    add(f'{refs.sow}','3.6 Table 2','Assign reviewer office for G submittals','AE design and analyses, DO major equipment shop and factory, RO remaining',allsec)
    add('DD-03','1','Use current service secondary basis',f'{refs.active}, {refs.kva} kVA','26 05 73, 26 20 00, 26 24 13')
    add('IES-26 Rev 4','12.2','Bond the lightning system and service electrodes','Copper ring 30 inches below grade, 3 ft outside walls, 3/4 inch x 10 ft rods','26 20 00')
    assert all(x in ies for x in ['Modbus TCP','15-minute','10 ohms','XHHW-2','SKM PowerTools','1.5','NETA Level III'])
    assert '5 years' in ' '.join(opr) and '3500 K' in ' '.join(opr)
    return sections,manual,register,findings

OMIT={'MET','NTE','NPR','AST','HDR','FTR','MTA','MTR','BRK','WBK','DTA','TAB'}
def accept(n):
    if n.tag in OMIT:return False
    if n.tag=='TAI':return 'ARMY' in n.get('OPT','').upper()
    return True
def flat(n):
    if not accept(n):return ''
    s=n.text or ''
    for v in n:s+=(' ' if v.tag=='BRK' else flat(v))+(v.tail or '')
    return s
def undesired(s):
    if re.search(r'\b(?:hospital|medical facilit\w*|health ?care|NFPA 99|airfield|shipboard|nuclear|offshore|submetering|wireless|aviation|hydraulic starters?|air driven motors?|gas engine|automatic paralleling|parallel operation|paralleling controls|secondary fuel|multiple generator sets|Digital Meters|remote LED drivers?|lighting control panels?|communications over a network|remote panel|remote communications|revenue metering|luminaire samples?|metal halide|light.emitting plasma|CATV|solar power|solar photovoltaic|housing unit|cold weather kit|load bank receptacle)\b',s,re.I):return True
    return re.search(r'\b(?:BUSWAY|POWER CABLE TRAYS?|CABLE TRAYS?|MOTOR CONTROL CENTERS?|LIGHTING CONTROL PANELBOARDS?|RESIDENTIAL LOAD CENTER|HOUSING UNITS?|HAZARDOUS (?:\(CLASSIFIED\) )?LOCATIONS?|400 HZ|270 V DC|MEDIUM.VOLTAGE|PHOTOVOLTAIC|PARALLELING SWITCHGEAR|FIRE PUMP|PHOTOMETRIC (?:PLANS?|CALCULATIONS?)|ASBESTOS|NAVY|NAVFAC|AIR FORCE|MARINE CORPS|RENOVATION|DEMOLITION|SAL[T] SPRAY|ARMORED CABLE|METAL.CLAD CABLE|NONMETALLIC SHEATHED|RIGID ALUMINUM CONDUIT|DIRECT BURIAL|SURFACE NONMETALLIC|ALUMINUM (?:WIRES?|CONDUCTORS?|BUS)|FLUORESCENT|HIGH INTENSITY DISCHARGE|INCANDESCENT|RELAY PANELS?|LIGHTING CONTROL NETWORK|NETWORKED LIGHTING|WIRELESS LIGHTING|NATURAL GAS|GASEOUS FUEL|PROPANE|COGENERATION|BIODIESEL|PRIME POWER|AIR COOLED ENGINES?|4000 K|LOAD FLOW STUDY|LEED|FIBERGLASS CONDUIT|RESIDENTIAL|DWELLING UNITS?)\b',s,re.I)
def resolve(s,manual):
    s=clean(s)
    if not s or undesired(s):return ''
    s=s.replace('does not exceed the minimum luminaire efficacy','meets or exceeds the minimum luminaire efficacy')
    s=re.sub(r'\[([^\[\]]*?)(?:[\s/]*\[?_{2,}\]?)\]',lambda m:m[1] if m[1].strip() in ('copper','Copper') else '',s)
    # Select the applicable affirmative choice. Drop bracketed optional features without a basis.
    while '[' in s and ']' in s:
        old=s
        def choose(m):
            parts=re.findall(r'\[([^\[\]]*)\]',m[0])
            if len(parts)>1:
                return next((p for p in parts if re.search(r'\bcopper\b|\b480Y|^60 Hz|^3.phase|diesel fuel|open transition',p,re.I) and '_' not in p),parts[0])
            p=parts[0]
            if re.search(r'___|select one|as selected|optionally',p,re.I):return ''
            return p if re.search(r'\b(?:Army|copper|seismic|NFPA|480|277|208|120|60 Hz|diesel|LED|UL)\b',p,re.I) else ''
        s=re.sub(r'(?:\[[^\[\]]*\])+',choose,s)
        if old==s:break
    s=clean(s)
    if not s or re.search(r'[\[\]]|_{2,}|NOTE:|EDITING|SPECIFIER|Select one|insert here|^\W+$| (?:inches|kVA|years|days|hours|volts) (?=and and)|\b(?:of|at|to|for|in|than|or) (?:years|days|hours|amperes|kVA|kW|volts|percent|inches|feet)\b',s,re.I):return ''
    for key in re.findall(r'\b(?:SECTION|Section) (\d\d \d\d \d\d(?:\.\d\d(?: \d\d)?)?)',s):
        if key not in manual:return ''
    return re.sub(r'\s+([,.:])',r'\1',s.replace(' ,',',').replace('()','').replace(',,',','))
def reviewer(k,desc):
    if re.search('seismic|short.circuit|fault current|coordination study|arc.flash|photometric|luminaire drawings|lighting control|calculation|power system stud|model files',desc,re.I):return 'AE'
    if re.search('factory test|switchboard|engine.generator set|automatic transfer switch|production test',desc,re.I):return 'DO'
    if k in ['26 32 15','26 36 23','26 24 13'] and 'drawing' in desc.lower():return 'DO'
    return 'RO'
def children(n):
    for c in n:
        if not accept(c):continue
        if c.tag=='TAI':yield from children(c)
        else:yield c
def articles(n,k,manual):
    title=resolve(flat(n.find('TTL')).replace('[s]','s'),manual) if n.find('TTL') is not None else ''
    if not title or undesired(title) or re.search(r'\b(?:training|extended warranty|warranty|photometric plan|photometric calculations|seismic requirements|spare parts for|lighting samples|alternative fuels)\b',title,re.I):return None
    if title=='REFERENCES':return None
    if k=='26 20 00' and re.fullmatch('motors|motor controllers|manual motor starters.*|motor short-circuit.*|telecommunications system|wireways|marking strips.*',title,re.I):return None
    if k=='26 24 13' and title.upper() in ('METERING','METERS AND INSTRUMENT TRANSFORMERS','METERS'):return None
    if k=='26 32 15' and re.search('fuel transfer pump|fuel oil meter|electric motors|pyrometer|engine.generator parameter schedule|motor controllers|air starting|automatic synchroniz|portable generator',title,re.I):return None
    content=[];sub=[];desc=None
    def item(c,marker=''):
        if c.tag=='ITM':
            name=clean(flat(c)).split(';')[0].strip()
            if undesired(name) or not name or 'sample' in name.lower():return
            if k=='26 20 00' and re.search('wireways|motor controllers|motor starters|marking strips|meter bases',name,re.I):return
            if re.search('___',name):return
            name=resolve(name,manual)
            if name:
                if 'G' in flat(c).split(';')[-1].split(',')[0].strip().split():name+='; G, '+reviewer(k,name)
                content.append(('line',name))
            return
        s=resolve(flat(c),manual)
        if not s:return
        if re.search(r'\b(?:mm|cm|kPa|litres?|liters?|kg|degrees? C|kph|meters? per)\b|\b(?:space heaters|heaters in each switchboard|aluminum winding|photometric report|branch circuit monitoring|liquid.filled transformers|fire pump|generator sets in parallel|closed transition operation|fuel oil day tank|day tank|remote radiator|load bank connection cabinet)\b',s,re.I):return
        if re.search(r'(?i)(?:\b(?:supply|provide|shall be|must be|not exceed|minimum|at least|for a period of)\s*[.,]|\s\.|\b(or|and)\s*[,.]|\s:\s*$)',s):return
        if re.search(r'\b(?:warranty|years of experience|training for|training period|color temperature|measured ground resistance|generator rating of|as determined by the Contractor|photometric plan|standby power rating of|ground resistance of|vertical bus rating|generator parameter schedule|over a network|remote monitoring|maintain parallel|optional feature|optional equipment|contractor.?s option|form 16S)\b',s,re.I):return
        if c.tag=='LST':
            if s.startswith('SD-'):content.append(('label',s))
        elif len(s)>2:content.append(('text',marker+s))
    for c in children(n):
        if c.tag=='SPT':
            v=articles(c,k,manual)
            if v:sub.append(v)
        elif c.tag in ('LST','TXT','ITM'):item(c)
        elif c.tag in ('OLG','ULG'):
            j=0
            for z in children(c):
                if z.tag not in ('OLI','ULI'):continue
                before=len(content)
                item(z,chr(97+j)+'. ' if j<26 else str(j+1)+'. ')
                if len(content)>before:j+=1
    content=[v for i,v in enumerate(content) if v[0]!='label' or (i+1<len(content) and content[i+1][0]=='line')]
    return (title,content,sub) if content or sub else None
def ref_list(sec,body):
    out=[];seen=set()
    for refs in sec.iter('REF'):
        rid=None;org=None
        for c in children(refs):
            if c.tag=='ORG':org=clean(flat(c))
            if c.tag=='RID':rid=clean(flat(c))
            if c.tag=='RTL' and rid and rid in body and rid not in seen:
                if org:out.append(('label',org));org=None
                out.append(('text',rid+'   '+clean(flat(c))));seen.add(rid)
    return 'REFERENCES',[('text',ref.reference_intro(sec,flat))]+out,[]
def edit(sec,k,manual,project):
    parts=[]
    for p in sec.findall('PRT'):
        arts=[]
        for v in children(p):
            if v.tag=='SPT':
                r=articles(v,k,manual)
                if r:arts.append(r)
        parts.append(arts)
    assert len(parts)==3
    parts[0].insert(0,('PROJECT REQUIREMENTS',[('text',t) for t in project],[]))
    parts[0].insert(0,ref_list(sec,str(parts)))
    rows=[('head','SECTION '+k),('head',manual[k]),('head',clean(sec.findtext('DTE')))]
    def emit(node,num):
        title,lines,sub=node
        rows.append(('title',num+' '+(title.upper() if num.count('.')==1 else title)))
        rows.extend(lines)
        for j,x in enumerate(sub,1):emit(x,num+'.'+str(j))
    for i,l in enumerate(parts,1):
        rows.append(('part','PART '+str(i)+'   '+['GENERAL','PRODUCTS','EXECUTION'][i-1]))
        if not l:rows.append(('text','Not used.'))
        for j,v in enumerate(l,1):emit(v,str(i)+'.'+str(j))
    rows.append(('end','-- End of Section --'))
    return rows

def selected_clauses(root,register):
    refs=ref.references(root)
    basis=ref.terms(root)
    headings=ref.headings(root)
    import ezdxf
    d=ezdxf.readfile(one(root,'30*/E-601*RevC.dxf'))
    notes=' '.join(x.dxf.text for x in d.modelspace() if x.dxftype()=='TEXT')
    tx=re.findall(r'(T-\w+): ([\d.]+) kVA DRY-TYPE 480D-208Y/120V',notes)
    standard=clean(' '.join(ET.parse(one(root,'10*/federal/10CFR431*xml')).getroot().itertext()))
    table=standard.split('Table 3 to Paragraph ( a )(3)')[-1].split('Note:')[0]
    columns=re.findall(r'(\d+(?:\.\d+)?)\s+(9\d\.\d\d)\b',table)
    three={float(k):v for k,v in columns[1::2]}
    assert len(tx)==4 and all(float(k) in three for _,k in tx)
    values=', '.join(f'{label} {k} kVA at {three[float(k)]} percent' for label,k in tx)
    register.extend([dict(document=d,clause=c,requirement=r,value=v,applies_to='26 20 00') for d,c,r,v in [
        ('10 CFR 431.196','(a)(3) Table 3, OPR Rev B 5.3','Meet 2029 three-phase minimum efficiencies at 35% load',values),
        ('UFC 3-520-01 Change 1','3-1.1','Continuous capacity, insulation and sound','115 percent normal, 130 percent T-C1, 3 dB below NEMA ST 20 at T-C1'),
        ('E-601 Rev C','T-C1','Serve communications equipment','K-13, three phase')]])
    return {
     '26 05 73':[
       f'Perform {basis["studies"]} on the as-built system. The registered professional engineer responsible for the studies must have five years of power system study experience and seal each study. Submit the native SKM PowerTools model, reports, electronic-trip breaker settings and arc flash labels to the Designer of Record for review.',
       f'Use {refs.active} at the utility transformer secondary. Evaluate normal and generator operation for {basis["buses"]}. Demonstrate selective coordination and verify field settings against the approved model.'],
     '26 20 00':[
       'Use copper throughout. Provide XHHW-2 feeders and THHN/THWN-2 branch circuit conductors. For 480Y/277 V use brown, orange and yellow with gray neutral. For 208Y/120 V use black, red and blue with white neutral. Provide black lettering on white for normal power and white lettering on red for emergency or standby circuits.',
       f'Use {basis["concealed"]}, RMC exposed below {basis["height"]} feet in mechanical and electrical rooms and RMC outdoors. Use Schedule 40 PVC underground or in slabs with {basis["raceway"]}. Limit final flexible connections to vibrating equipment to 6 feet of liquidtight flexible metal conduit. Exclude MC, AC, ENT, LFNC and surface nonmetallic raceways.',
       'Install each parallel feeder set in a separate raceway. For more than two conductors limit fill to 40 percent. Limit voltage drop to 3 percent for a feeder or service run, 3 percent for a branch circuit and 5 percent total. Provide panelboards with copper bus, door-in-door hinged trim and bolt-on circuit breakers.',
       'Provide three-phase dry-type transformers at 480 V delta to 208Y/120 V. At 35 percent of nameplate load meet the April 23, 2029 minimum efficiencies in 10 CFR 431.196(a)(3) for all units regardless of production date. Provide '+values+'.',
       'Provide a 428-degree F insulation system at a maximum ambient of 104 degrees F. Limit winding rise to 207 Fahrenheit degrees with 115 percent continuous capacity for T-1A, T-2A and T-E1. For T-C1 provide K-13, limit rise to 144 Fahrenheit degrees, provide 130 percent continuous capacity and reduce sound at least 3 dB below NEMA ST 20 levels.',
       'Provide external surge protective devices adjacent to MSB and LC1 with leads no longer than 3 feet, surge counters and Form C dry contacts. Provide a five-year warranty on surge protective devices.',
       f'Provide a buried copper ground ring 30 inches deep and 3 feet beyond the foundation bonded to the {basis["bond"]} and lightning protection. Use copper-clad steel rods 3/4 inch by 10 feet. Verify resistance at most 10 ohms by fall-of-potential test.',
       f'Coordinate with {ref.cite(headings, "26 41 00")}. Provide copper down conductors and roof terminals, a bonded ground ring and a UL Master Label certificate.'],
     '26 24 13':[
       f'Provide a service-rated 480Y/277 V, 3-phase, 4-wire switchboard MSB with a 2000 A bus, 1600 A electronic-trip main, ground-fault protection, selective coordination and {basis["duty"]}. Provide a five-year warranty on the external surge protective device. Limit leads to 3 feet and furnish a counter and Form C dry contacts.',
       'Provide one Form 9S transformer-rated three-phase, four-wire socket meter with test switch, ANSI C12.20 class 0.2. Send 15-minute interval data by Modbus TCP to the installation MDMS. Limit remote communication to that connection. Omit detailed ASHRAE 90.1 energy monitoring.',
       'Provide 4 hours of switchboard training. Apply black lettering on white for normal power.'],
     '26 51 00':['Provide a ten-year warranty on LED luminaires and four hours of lighting controls training. Use 3500 K catalogue luminaires. Provide a minimum driver and source efficacy meeting or exceeding the luminaire schedule.'],
    }
def compile_sections(root,studies):
    sections,manual,reg,find=brief(root)
    basis=ref.terms(root)
    clauses=selected_clauses(root,reg);pages={}
    table={'Sections':[],'Register':reg,'Findings':find}
    for d in studies:
        for k,lines in d['clauses'].items():clauses.setdefault(k,[]).extend(lines)
        for k,v in d.items():
            if k!='clauses':table.setdefault(k,[]).extend(v)
    for k,v in sections.items():
        project=clauses[k]
        if k!='26 05 73':
            project.extend([f'Submit operation and maintenance data under {ref.cite(manual, "01 78 23")} and Army facility data under {ref.cite(manual, "01 78 24.00 10")}.',
            f'Delegate seismic restraint design to a registered professional engineer for review by the Designer of Record under {ref.cite(manual, "26 05 48")}. Use Ip = {basis["importance"]} for GEN-1, {basis["tags"]} and emergency raceways, and Ip = {basis["other"]} for other electrical components.'])
        if k in ('26 20 00','26 24 13','26 32 15','26 36 23'):
            project.append(f'Coordinate acceptance testing with {ref.cite(manual, "26 08 00")}. Use an independent NETA-accredited testing organization with a NETA Level III lead technician under NETA ATS. Include MSB, 480 V panelboards, dry-type transformers, insulation resistance on feeders of 100 A or more, grounding electrodes, surge protection and main ground-fault protection. Witness generator and transfer tests.')
        pages[k]=edit(v,k,manual,list(dict.fromkeys(project)))
        table['Sections'].append(dict(number=k,title=manual[k],basis='Task order SOW 3.9. '+project[0]))
    for name,field in [('Register','req_id'),('Findings','finding_id')]:
        for j,v in enumerate(table[name],1):v[field]=name[0]+str(j).zfill(3)
    return pages,table


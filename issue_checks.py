"""Participant-side controls for planning only. No professional approval or external communication."""
from sheet_graph import P,one,rows,require,pymupdf,xml,co,re
from evidence import pages
from datetime import date,datetime,timedelta
from math import ceil
import openpyxl

def closed_ids(records):
    result=set()
    for row in records:
        if row['RESULT'].strip().upper()!='CLOSED':continue
        note=row['NOTE'].strip()
        ids=lambda t:set(re.findall(r'(?<![\w-])EOR-\d+-\d+(?![\w-])',t,re.I))
        if not re.search(r'\bnot reopened\b',note,re.I):continue
        refs=ids(note)
        require(refs and refs==ids(row['CHECKLIST_ITEM']) and re.search(r'\belevated\b',note,re.I),'Ambiguous closure record')
        result.update(v.upper() for v in refs)
    return result

def history(package,d):
    checklist=rows('review/review_checklist_'+package+'.csv')
    old=closed_ids(checklist)
    require(old<=set(d['comments']),'Missing review history')
    pending=one('Confirm backcheck status',(r for r in checklist if r['RESULT']=='OPEN' and 'backcheck' in r['NOTE'].lower()))
    cutoff=date.fromisoformat(pending['DATE'])
    audit={}
    for e in xml.parse(P/'review'/('eor_markup_log_'+package+'.xml')).getroot():
        audit[e.get('id')]=e.get('markup_ref')
    require(len(set(audit.values()))==len(audit) and set(audit)==set(d['comments']),'Markup keys')
    retired={}
    for f in (P/'drawings/superseded').glob('*_'+package+'_*.pdf'):
        with pymupdf.open(f) as pdf:
            for page in pdf:
                for ann in page.annots():
                    key=ann.info['id']
                    if key in audit.values():
                        require(key not in retired,'Multiple older sources')
                        retired[key]=ann.info['title']
    roster=rows('review/reviewer_roster.csv')
    require(len(roster)==len(set(q['NAME'] for q in roster)),'Ambiguous reviewer identity')
    d['closed']=sorted(old)
    for cid,item in d['comments'].items():
        mark=item['mark'];ref=audit[cid]
        if not mark:
            require(retired.get(ref)==item['author'],'Missing current or identified earlier print')
        elif mark['date']:
            issued=datetime.strptime(mark['date'],'%Y%m%d').date()
            require(issued==date.fromisoformat(item['submitted']) and issued<=cutoff,'Check submission time against the review record')
    return old

def policy(c,memo):
    schedule=rows('contract/solicitation_schedule.csv')
    byid={v['PACKAGE']:v for v in schedule}
    require(len(byid)==len(schedule)==2 and len(set(r['SOLICITATION_NO'] for r in schedule))==2,'Resolve procurement identity')
    advertised=one('advertised',(v for v in schedule if v['ADVERTISED_DATE']))
    future=one('pending',(v for v in schedule if not v['ADVERTISED_DATE']))
    for r in schedule:
        require(r['SOLICITATION_NO']+' ('+r['PACKAGE'] in memo,'Solicitation mismatch')
    date_mark=lambda s:datetime.strptime(s,'%d %B %Y').date()
    co_date=date_mark(one('signed date',re.findall(r'Date:\s*(\d+ \w+ \d{4})',memo)))
    actual=date_mark(one('advertisement',re.findall(r'\badvertised (\d+ \w+ \d{4})',memo)))
    require(actual.isoformat()==advertised['ADVERTISED_DATE'] and actual<=co_date<c['start'],'Publication chronology')
    require('no change has been issued' in memo and 'first change number' in memo,'Pending change number')
    earlier=date.fromisoformat(future['ADVERTISEMENT_SCHEDULED'])
    require(co_date<c['adv']<date.fromisoformat(future['BID_OPENING']),'Review officer dates')
    require(c['start']<min(date.fromisoformat(r['BID_OPENING'])for r in schedule),'Past opening')
    qlog=openpyxl.load_workbook(P/'correspondence/ppi_rfi_log.xlsx',read_only=True,data_only=True).active
    require(list(qlog.values)[0][-1]=='AMENDMENT REQUIRED' and all(row[-1]=='NO' for row in list(qlog.values)[1:]),'Assess new change obligations')
    rate=openpyxl.load_workbook(P/'correspondence/production_rate_schedule.xlsx',read_only=True,data_only=True).active
    labels={r[0]:r[1] for r in list(rate.values)[4:] if r[0]}
    require(labels['Sheet re-issue']=='per sheet re-issued' and labels['Added sheet']=='per sheet added to the set','Classify plot charges')
    require('per revised sheet' in labels['Revision delta and cloud'] and 'per square inch' in labels['Markup incorporation'],'Pricing basis')
    require('three or more drawing blocks'in labels['Revision block overflow - spill'],'Confirm spill threshold')
    gfx=pages('gfx')
    require('Option 1' in gfx[85] and 'Option 2' in gfx[85] and 'MMM YYYY' in gfx[85],'Issue history')
    capacity_word=one('block rows',re.findall(r'provides (\w+) rows for identifying revisions',gfx[85]))
    count='zero one two three four five six seven eight nine ten'.split().index(capacity_word)
    fc=pages('fc')
    require('same brief' in fc[175] and 'number is not appropriate' in fc[175],'Review issue text')
    require('18-4 COST ESTIMATE' in fc[174] and '12-3.3.4' in fc[116],'Owner requirements')
    require('(3) The final BCOES review' in pages('back')[7],'Final review basis')
    require('0.35 mm' in gfx[83] and '3/32 in.' in gfx[84],'Plot settings')
    require('00 01 15' in fc[175] and 'DRAWING INDEX' in fc[175],'Continuation index')
    require('Z-ANNO-REVC'in fc[123] and 'Z-ANNO-REVS' in fc[123].replace(' ',''),'Owner layer record')
    require('G-ANNO-REVC'in pages('cad')[49] and 'G-ANNO-REVS' in pages('cad')[49],'General layer record')
    require('Markups' in pages('rec')[11] and 'clarification' in pages('rec')[11],'Markup colour convention')
    require('5.8.2.' in pages('er')[36] and '5.8.7.3.' in pages('er')[38],'Backcheck policy')
    return dict(c,published=advertised['PACKAGE'],pending=future['PACKAGE'],memo_date=co_date,prior_date=earlier,capacity=count,
                layers=[one('layer',set(re.findall('Z-ANNO-'+suffix,fc[123].replace(' ',''))))for suffix in ('REVC','REVS')])

def plot_bill(total,added,area,c):
    require(total>=added>=0 and area>=0,'Check release counts')
    return round((total-added)*c['replot']+area*c['extent'],2)

def record_basis(c,d,b):
    m=b['info'];num=len(b['reissued']);added=len(d['new'])
    n=num-added
    lines=[f"Plot accounting uses {n} replacements at USD {c['replot']:,} plus {added} new plots at USD {c['extra']:,}. Both classes consume capacity. The new plots have a separate price. The marked area charge covers {b['area']:.4f} square inches at USD {c['extent']:,} per square inch.",
        f"The last working date is {date.fromisoformat(b['finish'])-timedelta(days=1)}. The review handoff is {b['finish']}. Adding the reserved check period gives {b['ready']}, against {b['cutoff']}.", '']
    errors=m['title_block_defects']
    lines+=['### Checks before authorization','']
    labels={'CHK_EQUALS_DES':'Assign an independent checker instead of the designer.',
            'CHK_EQUALS_DRW':'Separate the drafting and checking roles.',
            'SEAL_DISCIPLINE_MISMATCH':'Route to the professional responsible for the plotted discipline. Recheck the seal field.'}
    for e in errors:lines.append('- '+e['sheet']+' / '+labels[e['defect']])
    for s in sorted(d['new'].values()):lines.append('- '+s+' / New plot. Obtain its title block, independent check and authorized signature before issue.')
    for cid,v in d['comments'].items():
        if v.get('cross_review') and not v['void']:
            lines.append('- '+cid+' / Obtain a technical reply from the '+v['discipline'].lower()+' lead. The annotation author remains the backcheck contact.')
    lines+=['','A plotted seal field is a routing check only. Preserve earlier escalations. The reviewer must backcheck the proposal before closure. Coordinate a qualified substitute if unavailable. Refer unresolved disagreements to the review lead.','']
    return lines

def doc_list(brief,c,b,d,changed,new,tag):
    brief.extend(['DOCUMENT 00 01 15 LIST OF DRAWINGS','','1.2 Contract Drawings',''])
    for label,which in [('ADD',new),('DELETE AND REPLACE',changed-new)]:
        brief.extend([label+' / proposed effective date '+b['finish'],'','|Drawing|Revision|NAVFAC drawing|Title|','|---|---|---|---|'])
        for s in d['order']:
            if s in which:
                it=d['index'][s]
                brief.append(f"|{s}|{tag}|{it['NAVFAC_DWG_NO']}|{it['SHEET_NAME']}|")
        brief.append('')


def volume_guide(c,d,b,package,plan,log):
    """Locate proposed pages and overflow items before any release decision."""
    delivery=[r for r in plan if r[0]==package]
    slots={r[1]:r[5] for r in log if r[0]==package}
    numbers=sorted({r[1] for r in delivery})
    total=sum(float(r[5]) for r in delivery)
    minimum=max(ceil(round(total,6)/c['cap']),
                (len(delivery)+c['maxcount']-1)//c['maxcount'])
    out=['### Proposed volume check','',
         f"FC §§12-3.5.1 and 12-3.5.2.1. With {total:.1f} MB of plots and limits of {c['cap']} MB and {c['maxcount']} sheets per file, the capacity bound is {minimum} files before grouping disciplines."]
    if b['info']['change_number'] and len(numbers)>1:
        out.append('FC §12-3.5.6 calls for one drawing attachment. The size limit requires multiple volumes here. Confirm the split and proposed suffixes with the contracting officer before release.')
    out+=['','|Proposed file|Sheets|Plot MB|Spare MB|Disciplines|','|---|---:|---:|---:|---|']
    for number in numbers:
        batch=[r for r in delivery if r[1]==number]
        volume=sum(float(r[5]) for r in batch)
        require(volume<=c['cap']+1e-6 and len(batch)<=c['maxcount'],'Review bundle capacity')
        out.append(f"|{batch[0][2]}|{len(batch)}|{volume:.1f}|{c['cap']-volume:.1f}|{', '.join(sorted({r[4] for r in batch}))}|")
    hold=co.defaultdict(list)
    for r in b['info']['title_block_defects']:
        hold[r['sheet']].append(r['defect'])
    new=set(d['new'].values())
    for key in new:hold[key].append('Check new title and authorization')
    out+=['','### Plots requiring attention','',
          'Page numbers count from one in each proposed volume. Review the marked items before release. Other plots still require normal backcheck.',
          '','|Sheet|Volume|Page|Revision row|Review action|','|---|---:|---:|---|---|']
    for _,number,_,sheet,_,_,page in delivery:
        if sheet not in hold and sheet not in b['full']:continue
        why=list(hold[sheet])
        if sheet in b['full'] and b['info']['change_number']:
            why.append('Verify clearance above the block' if b['info']['overflow_option']==2 else 'Verify history before replacing the oldest mark')
        if why:out.append(f"|{sheet}|{number}|{page}|{slots[sheet] or 'No entry'}|{', '.join(why)}|")
    return out+['']


def design_documents():
    """Only contract sections physically present and applicable to the designer review."""
    files={k:P/'contract'/k for k in ('ecfr_48cfr52_236_25.xml','ecfr_48cfr36.xml')}
    sections={}
    for name,f in files.items():
        require(f.is_file() and not f.is_symlink(),'Designer record')
        for node in xml.parse(f).iter('DIV8'):
            if node.get('N') not in ('52.236-25','36.609-4'):continue
            key=node.get('N')
            require(node.get('TYPE')=='SECTION' and key not in sections,'Ambiguous authority')
            sections[key]=(name,' '.join(' '.join(node.itertext()).split()))
    require(set(sections)=={'52.236-25','36.609-4'},'Missing designer clause')
    require(all(s in sections['52.236-25'][1] for s in ('particular professional field','review and approve')) and
            '52.236-25' in sections['36.609-4'][1],'Review designer condition')
    return {k:v[0] for k,v in sections.items()}

def routing(d,cid,choice):
    """Each modified discipline needs its own technical lead. A comment alone confers no approval."""
    item=d['comments'][cid]
    if item['void']:return 'Hold / '+('preserve escalation' if cid in d['closed'] else 'resolve record defect')
    lead=item['discipline'].lower()
    if cid in choice:return lead+' / confirm retained design and backcheck response'
    fields={r['REGISTRATION_FIELD'] for r in rows('review/reviewer_roster.csv') if
            r['REGISTRATION_NO'] and r['REGISTRATION_FIELD'] and r['REGISTRATION_STATE']}
    plots={item['mark']['sheet'],*item['others']}
    if cid in d['new']:plots.add(d['new'][cid])
    fields={one('Review discipline',(name.lower() for name in fields if name.startswith(p[0]))) for p in plots}
    require(lead in fields,'Primary discipline absent')
    return ', '.join(sorted(fields))+' / independent review before issue'

def review_matrix(d,b):
    lines=['### Review routing','',
           'Use the disposition register for the view, proposed response and affected sheet numbers. A review comment can flag a coordination problem across trades. It does not confer design authority. Verify current registration in each affected field and secure approval before release. No credentials are certified here.','',
           '|Comment|Decision|Route|','|---|---|---|']
    for key,item in d['comments'].items():
        code='VOID' if item['void'] else 'NON_CONCUR' if key in b['declined'] else 'CONCUR'
        lines.append('|'+key+'|'+code+'|'+routing(d,key,b['declined'])+'|')
    return lines+['']

"""Re-read the seven packed records. Use forward reachability instead of the writer's reverse traversal."""
import zipfile,io,sys,hashlib
from issue_policy import *
names=['disposition_register','sheet_index','revision_log','issue_plan']
items=set(n+'.csv' for n in names)|{'design_basis.md','continuation_sheet.md','constraint_register.xlsx'}
def lines(k,body):
    records=csv.DictReader(io.StringIO(body[k+'.csv'].decode()))
    require(records.fieldnames==json.loads((P/'templates'/(k+'.schema.json')).read_bytes())['columns'],'Header mismatch')
    return list(records)
def keyed(records,key):
    out={r[key]:r for r in records}
    require(len(out)==len(records),'Repeated row')
    return out
def check_links(c,row,d,indexed,rev,deliver,m,declines,brief):
    """Check source-derived issue dates, every plot reference and the contracting record."""
    from copy import deepcopy
    n=row['PACKAGE']
    active=bool(row['ADVERTISED_DATE'])
    amend=m['issue_state']=='AMENDMENT'
    require(amend or (not active and m['issue_state']=='PRE_ADVERTISEMENT_REISSUE'),'Issue state')
    change=str(c['prior']+1 if active else 1).zfill(4) if amend else ''
    mark=str(int(change)) if amend else ''
    require(change==m['change_number'],'Change sequence')
    expanded=status(n,deepcopy(d))
    new=set(add_sheets(expanded,c).values())
    refs=expanded['index']
    require(list(indexed)==order(expanded) and new<=deliver.keys(),'Index coverage and ordering')
    require(set(m['revision_layers'])==(set(c['layers']) if amend else set()),'Markup layers')
    require(sorted((x['sheet'],x['defect']) for x in m['title_block_defects'])==
            sorted((x['sheet'],x['defect']) for x in defects(d,sorted(deliver))),'Unresolved title checks')
    count=len(deliver)
    volumes={int(v['BUNDLE_ID']) for v in deliver.values()}
    require(volumes==set(range(1,len(volumes)+1)),'Non-sequential volumes')
    days=(count+c['speed']-1)//c['speed']+len(volumes)*c['overhead']+declines*c['review']
    finish=c['start']+timedelta(days=days)
    if not active and amend:finish=max(finish,c['adv'])
    window=c['back'] if amend else c['lead']
    limit=date.fromisoformat(row['BID_OPENING']) if amend else c['adv']
    require((days,window,max(0,(finish+timedelta(days=window)-limit).days))==
            (m['production_days'],m['backcheck_window_days'],m['delay_days']),'Issue chronology')
    full=[k for k in deliver if k in d['docs'] and d['docs'][k]['old_marks']>=c['capacity']]
    choice=m['overflow_option']
    require((choice in (1,2)) if amend and full else choice=='NONE','Overflow state')
    costs={1:len(full)*c['oldest'],2:sum(len(d['docs'][v]['views'])>=3 for v in full)*c['spill'],'NONE':0}
    require(m['ledger']['overflow_option_usd']==costs[choice] and
            m['ledger']['revision_marks_usd']==(count*c['mark'] if amend else 0),'Revision bill')
    for key,rec in indexed.items():
        ref=refs[key]
        current=mark if amend and key in deliver else ref['CURRENT_REVISION']
        require(rec['SHEET_NAME']==ref['SHEET_NAME'] and rec['CURRENT_REVISION']==current,'Source title or current revision')
        if key not in deliver:continue
        out=deliver[key]
        require(out['DISCIPLINE_DESIGNATOR']==ref['DISCIPLINE_DESIGNATOR'],'Discipline assignment')
        suffix=('_%02d'%int(out['BUNDLE_ID'])) if len(volumes)>1 else ''
        base=c['job']+('Amend'+change if amend else '')+'dwg'
        require(out['BUNDLE_FILE']==base+suffix+'.pdf','Bundle file identity')
        entry=rev[key]
        require(entry['MARK']==mark and entry['OVERFLOW_OPTION']==str(choice),'Per-sheet revision policy')
        if amend:
            slot=(d['docs'][key]['old_marks'] if key in d['docs'] else 0)+1
            if key in full and choice==1:slot=1
            require(entry['ROW_POSITION']==str(slot),'Position in existing revision history')
            require(entry['DATE']==finish.strftime('%b %Y').upper(),'Revision month differs from handoff')
            require(entry['DESCRIPTION']=='DESIGN REVIEW CORRECTIONS' and change not in entry['DESCRIPTION'],'Revision purpose')
        else:
            require(not entry['ROW_POSITION'] and not entry['DATE'] and
                    'NO REVISION ENTRY' in entry['DESCRIPTION'],'No entry before advertisement')
    blocks=re.split(r'(?m)^## ',brief)[1:]
    block=one('Missing or duplicate package section',(v for v in blocks if v.partition('\n')[0].split(' | ')[0]==n))
    header,_,body=block.partition('\n')
    if not amend:
        require(header==n and 'before advertisement' in body and 'No solicitation change' in body and
                '00 01 15' not in body and not re.search(r'(?m)^[-|]',body),'Unexpected continuation')
        return
    require(header==n+' | Amendment '+change and (c['job']+'Amend'+change+'.pdf') in body,'Amendment reference')
    main,sep,inventory=body.partition('DOCUMENT 00 01 15 LIST OF DRAWINGS')
    require(sep and '1.2 Contract Drawings' in inventory and 'DOCUMENT 00 01 15' not in inventory,'Contract list absent or repeated')
    idx=one('Missing index sheet',(k for k,v in refs.items()if v['SHEET_NAME']=='DRAWING INDEX'))
    require('('+idx+')' in main and refs[idx]['NAVFAC_DWG_NO'] in main,'Index cross-reference')
    expected=[k for k in indexed if k in new]+[k for k in indexed if k in deliver and k not in new]
    seen=[];group=None
    for line in main.splitlines():
        if line in ('ADD','REPLACE'):group=line
        elif line.startswith('- '):
            match=re.fullmatch(r'- (\S+) \[([^\]]+)\] (.+) - (ADDED|REPLACED) SHEET',line)
            require(match is not None and match[1] in refs,'Unidentified drawing reference')
            key,owner,title,action=match.groups()
            require((group,action)==(('ADD','ADDED') if key in new else ('REPLACE','REPLACED')) and
                    (owner,title)==(refs[key]['NAVFAC_DWG_NO'],refs[key]['SHEET_NAME']),'Wrong drawing reference')
            seen.append(key)
    require(seen==expected,'Continuation membership or order')
    seen=[];group=None;groups=[]
    for line in inventory.splitlines():
        if ' / proposed effective date ' in line:
            group,_,when=line.partition(' / proposed effective date ')
            require(when==finish.isoformat(),'Contract listing effective date')
            groups.append(group)
        if not line.startswith('|') or line.startswith(('|Drawing|','|---')):continue
        parts=line.strip('|').split('|')
        require(len(parts)==4 and parts[0] in refs,'Malformed drawing inventory')
        key,stamp,owner,title=parts
        require(group==('ADD' if key in new else 'DELETE AND REPLACE') and stamp==mark and
                owner==refs[key]['NAVFAC_DWG_NO'] and title==refs[key]['SHEET_NAME'],'Contract list mismatch')
        seen.append(key)
    require(seen==expected and groups==['ADD','DELETE AND REPLACE'],'Contract listing coverage')


def verify(raw):
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        require(len(raw)<=25_000_000 and z.testzip() is None and len(z.namelist())==7 and set(z.namelist())==items,'Wrong archive')
        body={k:z.read(k) for k in items}
    csvs=[lines(k,body) for k in names]
    text=body['design_basis.md'].decode()
    f=chr(96)*3
    obj=json.loads(one('metadata',re.findall(f+'json(.*?)'+f,text,re.S)))
    regs=list(openpyxl.load_workbook(io.BytesIO(body['constraint_register.xlsx']),read_only=True).active.values)
    require(regs[0]==next(openpyxl.load_workbook(P/'templates/constraint_register_template.xlsx',read_only=True).active.values),'Register header')
    require(len(regs)>1 and len(regs)<=401 and len({r[0] for r in regs})==len(regs),'Invalid register length')
    from issue_checks import design_documents,routing
    from evidence import keys as standard_keys
    contract_files=design_documents()
    standards={path(k).name for k in standard_keys}
    require(all((r[1] in standards or r[1]==contract_files.get(r[2])) and r[1] and r[2] and r[3] and r[7] for r in regs[1:]),'Register provenance')
    for key,file in contract_files.items():
        matched=one('Contract section',(r for r in regs if r[1]==file and r[2]==key))
        if key=='52.236-25':
            require(set(matched[7].split(';'))=={r['COMMENT_ID'] for r in csvs[0] if r['VALIDITY']=='VALID'},'Technical review scope')
    c=contract();summary=[];all_comments=set()
    contracts=rows('contract/solicitation_schedule.csv')
    expected={r['PACKAGE'] for r in contracts}
    require(set(obj['packages'])==expected and all({r['PACKAGE'] for r in v}==expected for v in csvs),'Unexpected package')
    brief=body['continuation_sheet.md'].decode()
    require(len(re.findall(r'(?m)^## ',brief))==len(contracts),'Continuation package count')
    for row in contracts:
        n=row['PACKAGE'];d=observe(n);m=obj['packages'][n]
        comments,idx,logs,plans=([r for r in rs if r['PACKAGE']==n] for rs in csvs)
        indexed,rev,deliver=(keyed(r,'SHEET_NUMBER') for r in (idx,logs,plans))
        require(set(rev)==set(deliver)=={k for k,r in indexed.items() if r['IN_THIS_ISSUE']=='YES'},'Inconsistent issue')
        require(set(d['index'])<=set(indexed) and [int(r['INDEX_ORDER']) for r in idx]==list(range(1,len(idx)+1)),'Bad sheet list')
        require(set(keyed(comments,'COMMENT_ID'))==set(d['comments']),'Comments missing')
        all_comments.update(d['comments'])
        void_map={v['comment_id']:v['reason'] for v in obj['void_markups']}
        require(len(void_map)==len(obj['void_markups']) and void_map=={r['COMMENT_ID']:r['VOID_REASON']for r in csvs[0] if r['VALIDITY']=='VOID'},'Void record mismatch')
        require(all(r['ISSUE_ACTION']==('ADD' if k not in d['index'] else 'REPLACE' if k in deliver else 'UNCHANGED')for k,r in indexed.items()),'Plot billing class')
        routed=status(n,observe(n))
        routed['new']=add_sheets(routed,c)
        declines_set={r['COMMENT_ID'] for r in comments if r['RESPONSE']=='NON_CONCUR'}
        for rec in comments:
            cid=rec['COMMENT_ID'];source=routed['comments'][cid]
            decision='VOID' if source['void'] else 'NON_CONCUR' if cid in declines_set else 'CONCUR'
            require(rec['VALIDITY']==('VOID' if source['void'] else 'VALID') and rec['VOID_REASON']==source['void'],'Review validity')
            require(rec['RESPONSE']==('NOT_APPLICABLE' if source['void'] else decision),'Review decision')
            require(not source['unverified_transfer'] or cid in declines_set,'Unsupported transfer')
            require(cid not in declines_set or source['optional'],'Mandatory change cannot be declined')
            require(text.count('|'+cid+'|')==1 and '|'+cid+'|'+decision+'|'+routing(routed,cid,declines_set)+'|' in text,'Route differs from disposition')
        forward={k+'/'+node:set(vs) for k,v in d['docs'].items() for node,vs in v['views'].items()}
        via=co.defaultdict(set)
        for src in forward:
            for dst in closure(forward,[src]):via[dst].add(src.split('/')[0])
        area=0;declines=0;used=set();hits=0
        for r in comments:
            v=d['comments'][r['COMMENT_ID']];mk=v['mark']
            require(r['AUTHOR']==v['author'] and r['SIGNIFICANCE']==v['significance'],'Review record')
            if r['VALIDITY']=='VOID':
                require(bool(r['VOID_REASON']) and r['COMMENT_ID'] in {q['comment_id'] for q in obj['void_markups']},'Missing void basis')
                require(not r['SHEETS_CHANGED'] and not r['SHEETS_IMPACTED'],'Voided change')
                continue
            require(mk and mk['date'] and r['PRIMARY_SHEET']==mk['sheet'] and r['PRIMARY_VIEW']==mk['view'],'Drawing association')
            if r['RESPONSE']=='NON_CONCUR':
                require(not r['SHEETS_CHANGED'] and r['CLOSURE']=='NON_CONCUR_DOCUMENTED','Decline')
                declines+=1
                continue
            changed=set(filter(None,r['SHEETS_CHANGED'].split(';')))
            impacts=set(filter(None,r['SHEETS_IMPACTED'].split(';')))
            require(mk['sheet'] in changed and r['CHANGE_KIND']==mk['kind'],'Missing primary')
            expected=via[mk['sheet']+'/'+mk['view']]-changed
            require(expected==impacts,'Callout mismatch')
            hits+=len(impacts);used|=changed|impacts;area+=mk['area']
        require(set(deliver)==used|{k for k,v in d['index'].items() if v['SHEET_NAME']=='DRAWING INDEX'},'Unexpected reissue')
        bins=co.defaultdict(list);disc=co.defaultdict(set)
        for k,r in deliver.items():
            bins[r['BUNDLE_ID']].append(r)
            disc[r['DISCIPLINE_DESIGNATOR']].add(r['BUNDLE_ID'])
            expected=float(d['index'][k]['PLOT_PDF_MB']) if k in d['index'] else c['size']
            require(abs(float(r['PLOT_PDF_MB'])-expected)<.0001,'Plot size')
            if m['change_number']:
                require(int(rev[k]['MARK'])==int(m['change_number']) and re.fullmatch('[A-Z]{3} [0-9]{4}',rev[k]['DATE']),'Revision date')
            else:require(not rev[k]['MARK'] and not rev[k]['DATE'],'Current design cannot show amendment')
        for g in bins.values():
            require(sum(float(r['PLOT_PDF_MB']) for r in g)<=c['cap']+.00001 and len(g)<=c['maxcount'],'Exceeded PDF cap')
            require(sorted(int(r['BUNDLE_SEQ']) for r in g)==list(range(1,len(g)+1)),'Sequence error')
        require(len(bins)==m['n_bundles'] and all(len(s)==1 for s in disc.values()),'Split discipline')
        bill=m['ledger'];count=len(rev);delay=m['delay_days']
        require(abs(bill['sheets_usd']-area*c['extent']-len(set(rev)&set(d['index']))*c['replot'])<.011,'Wrong area charge')
        require(bill['added_sheets_usd']==len(set(indexed)-set(d['index']))*c['extra'],'Addition price')
        require(bill['bundles_usd']==c['setup']*len(bins) and bill['non_concurrence_usd']==declines*c['decline'],'Handling')
        require(bill['delay_usd']==c['linear']*delay+c['quad']*delay**2 and abs(sum(bill.values())-2*bill['total_usd'])<.005,'Ledger')
        require(math.ceil(count/c['speed'])+len(bins)*c['overhead']+declines*c['review']==m['production_days'],'Duration')
        check_links(c,row,d,indexed,rev,deliver,m,declines,brief)
        summary.append(dict(package=n,sheets=len(d['docs']),views=d['views'],edges=d['edges'],comments=len(comments),
            impacted_per_comment=hits,delivered=len(plans),bundles=len(bins),production_days=m['production_days'],cost=bill['total_usd']))
    require(len(csvs[0])==len(all_comments) and sum(x['delivered'] for x in summary)==len(csvs[3]),'Stray issue')
    return dict(packages=summary,requirements=len(regs)-1,sha256=hashlib.sha256(raw).hexdigest(),issued=False)
if __name__=='__main__':print(json.dumps(verify(Path(sys.argv[1]).read_bytes())))

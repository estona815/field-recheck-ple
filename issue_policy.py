"""Project-specific interpretation of the issued review policy and commercial model, not instructions to issue work."""
from sheet_graph import *
from issue_checks import history,policy,plot_bill
from datetime import date,datetime,timedelta
import openpyxl,docx,math,itertools
from evidence import pages,path

def grab(pattern,s):return one(pattern,re.findall(pattern,s,re.I))
def contract():
    doc=docx.Document(P/'correspondence/co_memo_change_numbers_and_issue.docx')
    memo=' '.join(p.text for p in doc.paragraphs)
    require('ER 1165-2-217' in memo and 'SR-21-6' in memo,'Confirm adoption')
    rates=openpyxl.load_workbook(P/'correspondence/production_rate_schedule.xlsx',data_only=True)
    data={k:v for k,_,v,*_ in list(rates['PRODUCTION RATES'].values)[4:]}
    def val(name):return one(name,(v for k,v in data.items() if k.startswith(name)))
    start=date.fromisoformat(val('Production start'))
    require(start.isoformat() in memo,'Start discrepancy')
    linear,quad=[int(v.replace(',','')) for v in re.findall(r'\$([0-9,]+) per calendar day',memo)]
    adv=datetime.strptime(grab(r'is scheduled to advertise on (\d+ \w+ \d{4})',memo),'%d %B %Y').date()
    prev='zero one two three four five six seven eight nine'.split().index(grab(r'(\w+) changes have already been issued',memo).lower())
    job=grab(r'WORK ORDER (\d+) -',memo)
    fc=pages('fc')
    cap,n=map(int,grab(r'of (\d+)Mb .*?maximum of (\d+) sheets',fc[120]))
    require('12-3.3.4' in fc[116] and 'Z-ANNO-REVC' in fc[123] and 'Z-ANNO-REVS' in fc[123].replace(' ',''),'Revisit CAD requirements')
    require('eight rows' in pages('gfx')[85] and 'across the entire drawing set' in pages('gfx')[86],'Block changed')
    advlead=int(grab(r'backcheck review should be started (\d+) calendar',pages('back')[8]))
    checklead=int(grab(r'about (\d+) calendar days allowed for back checking',pages('back')[7]))
    return policy(dict(start=start,linear=linear,quad=quad,job=job,cap=cap,maxcount=n,adv=adv,prior=prev,
        lead=advlead,back=checklead,setup=val('Re-issue bundle'),replot=val('Sheet re-issue'),
        extent=val('Markup incorporation'),extra=data['Added sheet'],
        mark=val('Revision delta'),oldest=val('Revision block overflow - replace'),spill=val('Revision block overflow - spill'),
        size=val('Added sheet plot'),decline=val('Non-concurrence documentation'),speed=val('Production throughput'),
        overhead=val('Bundle processing'),review=val('Non-concurrence processing')),memo)
def status(package,d):
    roster={r['NAME']:r for r in rows('review/reviewer_roster.csv')}
    archive=history(package,d)
    require(len(roster)==len(rows('review/reviewer_roster.csv')),'Roster ambiguity')
    for cid,r in d['comments'].items():
        a=r['mark'];why=''
        if cid in archive:why='Already closed and elevated at an earlier review. No reopening is recorded.'
        elif r['author'] not in roster:why='Author absent from the review roster. Obtain verified authority before incorporating.'
        elif not a:why='No linked annotation in the current issue. An earlier print cannot direct this issue.'
        elif not a['date']:why='Missing annotation timestamp. A log entry cannot establish the issue date of the markup.'
        elif a['author']!=r['author']:why='Review log and plot authors do not match.'
        elif not all(r[k] for k in ('review_concern','basis_for_concern','significance','probable_action')):why='Incomplete four-part review record.'
        pref=False
        if not why:
            role=roster[r['author']]
            fields={t['REGISTRATION_FIELD'] for t in roster.values() if t['REGISTRATION_FIELD']}
            discipline=one('technical lead',(v for v in fields if v.startswith(a['sheet'][0])))
            r.update(discipline=discipline,cross_review=role['REGISTRATION_FIELD']!=discipline)
            pref=(a['kind']=='CLARIFICATION' and r['probable_action'].lower().startswith('consider ')
                  and r['significance'] in ('LOW','MEDIUM') and
                  re.search(r'preference|professional opinion',r['basis_for_concern'],re.I) is not None)
        # A borrowed support dimension is not evidence for a different load path.
        borrowed=bool(pref and re.search(r'\bprior project',r['basis_for_concern'],re.I) and
                      re.search(r'\b(spacing|size|capacity|thickness)\b',r['probable_action'],re.I))
        r.update(void=why,optional=bool(pref and not why),unverified_transfer=borrowed)
        if not why:
            rgb=a['color']
            expected=['DELETION','ADDITION','CLARIFICATION'][rgb.index(max(rgb))]
            require(a['kind']==expected,'Colour conflicts with annotation')
    return d
def add_sheets(d,c):
    addition={}
    for cid,r in d['comments'].items():
        if r['void']:continue
        s=r['probable_action']
        if 'additional' not in s.lower():continue
        typ,view,title=grab(r'additional (\w+) (details|elevations|large-scale view) sheet carrying the (.+?) and call',s)
        klass={'details':5,'elevations':2,'large-scale view':4}[view]
        prefix=typ[0].upper()+'-'+str(klass)
        seq=max([0]+[int(k[-2:]) for k in d['index'] if k.startswith(prefix) and k[-2:].isdigit()])
        require(seq<99,'Sheet number range exhausted')
        code=prefix+str(seq+1).zfill(2)
        require(code not in d['index'],'Duplicate')
        d['index'][code]=dict(SHEET_NAME=title.upper(),DISCIPLINE_DESIGNATOR=prefix[:2],SHEET_TYPE_DESIGNATOR=str(klass),
            CURRENT_REVISION='',PLOT_PDF_MB=c['size'],NAVFAC_DWG_NO=c['job']+'-'+code.replace('-',''))
        addition[cid]=code
    return addition
def order(d):
    def sort(k):
        info=d['index'][k]
        special=bool(re.search(r'GENERAL NOTES|ABBREVIATIONS|LEGEND',info['SHEET_NAME']))
        return ('GHVBLCSADIQFPHMEWTRXZ'.index(k[0]),0 if special else 1,k[:2],k[2:])
    return sorted(d['index'],key=sort)
def packs(d,chosen,c):
    groups=co.defaultdict(list)
    for sheet in d['order']:
        if sheet in chosen:groups[d['index'][sheet]['DISCIPLINE_DESIGNATOR']].append(sheet)
    sets=sorted(groups.values(),key=lambda v:-sum(float(d['index'][s]['PLOT_PDF_MB']) for s in v))
    def weight(seq):return round(sum(float(d['index'][s]['PLOT_PDF_MB']) for s in seq),5)
    def pack(i,out):
        if i==len(sets):
            yield [sorted(x,key=d['order'].index) for x in out];return
        add=sets[i];previous=set()
        for j in range(len(out)+1):
            group=out[j] if j<len(out) else []
            state=(len(group),weight(group))
            if state in previous:continue
            previous.add(state)
            if weight(group+add)>c['cap'] or len(group+add)>c['maxcount']:continue
            yield from pack(i+1,out[:j]+[group+add]+out[j+1:])
    best=min(pack(0,[]),key=lambda v:(len(v),max(map(weight,v)),v))
    return sorted(best,key=lambda v:d['order'].index(v[0]))
def defects(d,sheets):
    out=[]
    for k in sheets:
        if k not in d['docs']:continue
        v=d['docs'][k]['title']
        require(all(v.values()),'Check title fields')
        for role,code in [('DESIGNED','CHK_EQUALS_DES'),('DRAWN','CHK_EQUALS_DRW')]:
            if v[role]==v['CHECKED']:out.append(dict(sheet=k,defect=code))
        if k[0]!='G':
            names={r['REGISTRATION_FIELD'] for r in rows('review/reviewer_roster.csv') if r['REGISTRATION_FIELD'].startswith(k[0])}
            require(len(names)==1,'Ambiguous seal field')
            if v['seal'].upper() not in names:out.append(dict(sheet=k,defect='SEAL_DISCIPLINE_MISMATCH'))
    return out
def alternatives(row,c):
    name=row['PACKAGE']
    d=status(name,observe(name))
    addition=add_sheets(d,c)
    d.update(order=order(d),new=addition)
    opts=[i for i,r in d['comments'].items() if r['optional']]
    valid={i for i,r in d['comments'].items() if not r['void']}
    ref=one('index',(k for k,v in d['index'].items() if v['SHEET_NAME']=='DRAWING INDEX'))
    d['index_key']=ref
    offered=bool(row['ADVERTISED_DATE']);opening=date.fromisoformat(row['BID_OPENING'])
    require(offered==(name==c['published']) and row['STATUS']==('ADVERTISED' if offered else 'PENDING ADVERTISEMENT'),'Status conflict')
    proposals=[]
    for flags in itertools.product([False,True],repeat=len(opts)):
        declined=set(itertools.compress(opts,flags));approved=[v for i,v in d['comments'].items() if i in valid-declined]
        if any(v['unverified_transfer'] for v in approved):continue
        require(approved,'Empty proposal')
        sheets={ref,*addition.values()}
        for v in approved:
            sheets.add(v['mark']['sheet']);sheets.update(v['others'])
        full=[k for k in sheets if k in d['docs'] and d['docs'][k]['old_marks']>=c['capacity']]
        costs=[len(full)*c['oldest'],sum(len(d['docs'][k]['views'])>=3 for k in full)*c['spill']]
        buckets=packs(d,sheets,c)
        duration=math.ceil(len(sheets)/c['speed'])+len(buckets)*c['overhead']+len(declined)*c['review']
        for amend in ([True] if offered else [False,True]):
            window=c['back'] if amend else c['lead']
            finish=c['start']+timedelta(days=duration)
            if amend and not offered:finish=max(finish,c['adv'])
            deadline=opening if amend else c['adv']
            delay=max(0,(finish+timedelta(days=window)-deadline).days)
            number=c['prior']+1 if offered else 1
            use=amend and len(full)>0
            area=sum(v['mark']['area'] for v in approved)
            bill=dict(bundles_usd=len(buckets)*c['setup'],sheets_usd=plot_bill(len(sheets),len(addition),area,c),
                added_sheets_usd=len(addition)*c['extra'],revision_marks_usd=c['mark']*len(sheets) if amend else 0,
                overflow_option_usd=min(costs) if use else 0,non_concurrence_usd=len(declined)*c['decline'],delay_usd=c['linear']*delay+c['quad']*delay**2)
            bill['total_usd']=round(sum(bill.values()),2)
            meta=dict(issue_state='AMENDMENT' if amend else 'PRE_ADVERTISEMENT_REISSUE',change_number=str(number).zfill(4) if amend else '',
                overflow_option=(1+costs.index(min(costs))) if use else 'NONE',revision_layers=c['layers'] if amend else [],
                n_bundles=len(buckets),production_days=duration,delay_days=delay,backcheck_window_days=window,ledger=bill,
                title_block_defects=defects(d,sorted(sheets)))
            proposals.append(dict(info=meta,area=area,ready=(finish+timedelta(days=window)).isoformat(),declined=sorted(declined),reissued=sorted(sheets),groups=buckets,overflow=costs,finish=finish.isoformat(),
                cutoff=deadline.isoformat(),full=sorted(full)))
    return d,sorted(proposals,key=lambda r:r['info']['ledger']['total_usd'])
if __name__=='__main__':
    cfg=contract()
    for row in rows('contract/solicitation_schedule.csv'):
        d,plans=alternatives(row,cfg)
        print(row['PACKAGE'],len(plans),plans[0]['info'],[s for s in plans[0]['declined']],plans[0]['overflow'])

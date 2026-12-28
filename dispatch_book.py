"""Make an unsigned review packet for two packages. No project systems are contacted."""
import io,sys,zipfile
from control_table import controls
from issue_policy import *
from issue_checks import doc_list,record_basis,volume_guide,review_matrix
def tabular(name,records):
    schema=json.loads((P/'templates'/(name+'.schema.json')).read_text())
    buf=io.StringIO(newline='')
    wr=csv.writer(buf,lineterminator='\n');wr.writerow(schema['columns'])
    for seq in records:
        require(len(seq)==len(schema['columns']),'Column contract changed')
        wr.writerow(seq)
    return buf.getvalue().encode()
def join(s):return ';'.join(sorted(set(s)))
def answer(d,cid,v,plan):
    a=v['mark'] or {}
    loc=[a.get('sheet',''),a.get('view','')]
    start=[cid,v['author'],v['significance']]
    if v['void']:return start+['VOID',v['void'],'NOT_APPLICABLE','Hold the mark and retain its review history. '+v['void']]+loc+['NONE','','','CLOSED_ELEVATED' if cid in d['closed'] else 'VOID']
    if cid in plan['declined']:
        title=d['index'][a['sheet']]['SHEET_NAME'].lower()
        also=set(v['others'])-set(plan['reissued'])
        reason=(f"Retain the current presentation of {title} at view {a['view']}. The proposed change improves readability without establishing a technical defect. "
                f"It would add {len(also)} dependent plots to this plan. Request reviewer confirmation of equivalent clarity before closure.")
        if v['unverified_transfer']:
            reason=(f"Retain the current support layout on {a['sheet']} / {a['view']}. A different project does not establish allowable spacing here. "
                    "Obtain the current loads, span limits and mechanical lead review before any change. Return for backcheck.")
        return start+['VALID','','NON_CONCUR' ,reason]+loc+['NONE','','','NON_CONCUR_DOCUMENTED']
    direct={loc[0]}
    if cid in d['new']:direct.add(d['new'][cid])
    from response_prototype import response
    text=response(d,cid,v)
    if v['cross_review']:text+=' Require the '+v['discipline'].lower()+' lead to confirm the technical response.'
    return start+['VALID','','CONCUR',text]+loc+[a['kind'],join(direct),join(set(v['others'])-direct),'INCORPORATED']
def options():
    c=contract();issues=[]
    for row in rows('contract/solicitation_schedule.csv'):
        d,choices=alternatives(row,c);best=choices[0]
        best['solutions']=len(choices)
        best['compare']=min((p['info']['ledger']['total_usd'] for p in choices if p['info']['issue_state']!=best['info']['issue_state']),default=None)
        best['opening']=row['BID_OPENING']
        best['other']=next((p for p in choices if p['info']['issue_state']!=best['info']['issue_state']),None)
        issues.append((row['PACKAGE'],d,best))
    return c,issues
def summary(c,issues):
    return [dict(package=n,defects=len(b['info']['title_block_defects']),cost=b['info']['ledger']['total_usd'],delay=b['info']['delay_days'],
        affected=len(b['reissued']),view_edges=d['edges'],views=d['views'],possible_review_overreach=sum(len(r['excess']) for r in d['comments'].values() if not r['void']),
        scored_scenarios=b['solutions'],volumes=len(b['groups'])) for n,d,b in issues]
def make(c,issues,priority):
    comment=[];index=[];log=[];plan=[];brief=['# Continuation sheet','',f"Work order {c['job']} | Drawing changes for contracting officer review",'']
    meta=dict(packages={},governing_standards=['FC 1-300-09N 2024 Change 1 April 2025','A/E/C CAD Standard Release 6.2 SR-24-3','A/E/C Graphics Standard Release 2.2 SR-23-1','ER 1165-2-217 Review Policy','ERDC/ITL SR-21-6 Record Package Guidance (markup conventions only)','ER 415-1-11 BCOES reviews, 2013'],
        rejected_standards=['A/E/C CAD R6.0 TR-12-6 - superseded by R6.2','UFC 1-300-09N 2005 Change 7 - cancelled, FC governs','GSA PBS CAD Standard 2021 - different owner','ER 1110-1-8159 - outside the limited review adoption'],
        rate_parameters=dict(production_start=c['start'].isoformat(),sheets_per_day=c['speed'],days_per_bundle=c['overhead']),void_markups=[])
    notes=['## Release controls','',
        ['Resolve mismatched seals and checker conflicts before assembling the drawing volumes.','Confirm the change calendar and secure reviewer availability before freezing the index.'][priority],
        '',
        'This is a proposed issue, pending independent backcheck and professional authorization. Closure codes describe the dispositions in this proposed package. They do not certify that any person has signed. The review memorandum limits adoption of the civil works references to the review process. I excluded earlier plots and the unrelated discipline log.',
        '',
        'The contract includes FAR 52.236-25. Obtain field-specific approval of the proposed dispositions. I excluded dimensional transfers based solely on a previous project before comparing production costs.',
        '',
        'I read each callout as an edge between two drawing blocks, then traversed incoming edges. Parallel blocks on a common plot do not share references. I counted a plot once in each release even if several edits reach it. A name missing from the roster, a timestamp missing on a markup, a missing current annotation or an unreopened escalation prevents direction. I treated opinion as a permissible basis and priced the optional presentation changes in both states.',
        '',
        'The A/E/C CAD R6.2 layer list points to G-ANNO-REVC and G-ANNO-REVS. FC 1-300-09N §12-3.3.4 ranks the owner chapter above that default. I use Z-ANNO-REVC for clouds and Z-ANNO-REVS for triangle, text and issue marks under the owner convention in §12-3.6.1. That passage addresses record CAD. Confirm its use for pre-award plots with the owner. Retain underlying object layers and use a numbered triangle on changed plots. No record package is commissioned.','']
    for n,d,b in issues:
        m=b['info'];idx=d['index'];meta['packages'][n]=m
        number=m['change_number'];amend=bool(number);tag=str(int(number)) if amend else ''
        changed=set(b['reissued']);new=set(d['new'].values())
        for cid,r in d['comments'].items():
            comment.append([n]+answer(d,cid,r,b))
            if r['void']:meta['void_markups'].append(dict(comment_id=cid,reason=r['void']))
        for j,s in enumerate(d['order'],1):
            v=idx[s];touch=s in changed
            action='ADD' if s in new else 'REPLACE' if touch else 'UNCHANGED'
            index.append([n,j,s,v['SHEET_NAME'],tag if touch and amend else v['CURRENT_REVISION'],action,'YES' if touch else 'NO'])
            if not touch:continue
            if amend:
                pos=d['docs'][s]['old_marks']+1 if s in d['docs'] else 1
                if pos>c['capacity'] and m['overflow_option']==1:pos=1
                log.append([n,s,tag,'DESIGN REVIEW CORRECTIONS',date.fromisoformat(b['finish']).strftime('%b %Y').upper(),pos,m['overflow_option']])
            else:log.append([n,s,'','NO REVISION ENTRY - PRE-ADVERTISEMENT REISSUE','','','NONE'])
        base=c['job']+('Amend'+number if amend else '')+'dwg'
        for j,group in enumerate(b['groups'],1):
            file=base+(f'_{j:02d}' if len(b['groups'])>1 else '')+'.pdf'
            for rank,s in enumerate(group,1):
                v=idx[s];plan.append([n,j,file,s,v['DISCIPLINE_DESIGNATOR'],v['PLOT_PDF_MB'],rank])
        if amend:
            brief.extend(['## '+n+' | Amendment '+number,'',c['job']+'Amend'+number+'.pdf','','DRAWINGS:','',
                'On NAVFAC Drawing No. '+idx[d['index_key']]['NAVFAC_DWG_NO']+' ('+d['index_key']+'), amend the DRAWING INDEX and 00 01 15 LIST OF DRAWINGS. The following plots accompany the amendment.',''])
            for label,subset in [('ADD',new),('REPLACE',changed-new)]:
                brief.extend([label,''])
                for s in d['order']:
                    if s in subset:brief.append(f"- {s} [{idx[s]['NAVFAC_DWG_NO']}] {idx[s]['SHEET_NAME']} - "+('ADDED SHEET' if label=='ADD' else 'REPLACED SHEET'))
                brief.append('')
            doc_list(brief,c,b,d,changed,new,tag)
        else:brief.extend([f'## {n}','','Incorporate into the certified design before advertisement. No solicitation change or continuation is issued for this package.',''])
        notes.extend([f"## {n} | {m['issue_state'].replace('_',' ').title()}",'',
            f"I compared {b['solutions']} eligible options, including alternatives for preference-based comments, and packed complete discipline groups to a maximum of {c['cap']} MB per volume. Charge plot area using the annotation rectangle at 72 points per inch. Plot cost includes incorporated annotation area. The ledger uses {m['n_bundles']} volumes and {len(changed)} plots, including {len(new)} additions. It allows {m['production_days']} production days from {c['start']}. Straight-line and quadratic charges apply to {m['delay_days']} calendar day(s) beyond the reserved window. The proposed total is USD {m['ledger']['total_usd']:,.2f}.",''])
        notes.extend(record_basis(c,d,b))
        notes.extend(review_matrix(d,b))
        if amend:
            notes+=['The numeric mark identifies the change. The description summarizes the coordinated corrections across the set. Under FC §18-5.1 I kept the full procurement identifier on the change document. Use a 0.35 mm cloud and 3/32 in. block text for the proposed plots.',
                    'Hold the amendment for a separate construction estimate under FC §18-4. The production ledger covers issue costs only. No zero construction impact is assumed.','']
        notes.extend(volume_guide(c,d,b,n,plan,log))
        if n==c['pending']:
            other=b['other']
            require(other and b['compare']==other['info']['ledger']['total_usd'],'Need both lawful paths')
            plans=[b,other]
            early=next(q for q in plans if not q['info']['change_number'])
            late=next(q for q in plans if q['info']['change_number'])
            notes.extend([f"The officer memo of {c['memo_date']} sets advertisement at {c['adv']}, replacing {c['prior_date']} in the baseline schedule. Bid opening remains {b['opening']}.",
                f"Before publication, ER 415-1-11 §6.g calls for a backcheck start {c['lead']} calendar days before advertising. Target {c['adv']-timedelta(days=c['lead'])}. The corrected design reaches review {early['finish']}. This path costs USD {early['info']['ledger']['total_usd']:,.2f}.",
                f"After publication, {late['finish']} is the first handoff. The project planning interval of {c['back']} calendar days for a multidisciplinary backcheck comes from §6.e(4). Review extends to {late['ready']}, requiring {late['info']['delay_days']} days of extension at USD {late['info']['ledger']['delay_usd']:,.2f}. This path costs USD {late['info']['ledger']['total_usd']:,.2f}.",
                f"Use {m['issue_state'].replace('_',' ').lower()} with the {m['backcheck_window_days']}-day window. The controlling milestone is {'opening' if amend else 'advertisement'}. Resolve all outstanding comments before bid opening.",''])
        elif n==c['published']:
            notes.extend([f"The original advertisement predates this production start. A pre-advertisement revision cannot be made. Use the assigned amendment with the {c['back']}-day checking allowance from ER 415-1-11 §6.e(4). All comments must be resolved before opening under §6.g. Seek approval of any extension before relying on it.",''])
        if amend and b['full']:
            one,two=b['overflow']
            crowded=sum(len(d['docs'][k]['views'])>=3 for k in b['full'])
            notes.extend([f"A/E/C Graphics §7.3 gives {c['capacity']} rows. The set contains {len(b['full'])} full blocks, including {crowded} crowded sheets. The first method replaces the oldest entry for USD {one:,}. The second continues above the block for USD {two:,}. Apply option {m['overflow_option']} to the entire drawing set. Switching by sheet is disallowed. The set saves USD {abs(two-one):,} compared with the other option.",''])
    require(len(meta['void_markups'])==sum(bool(v['void']) for n,d,b in issues for v in d['comments'].values()),'Missing void reason')
    files={k+'.csv':tabular(k,r) for k,r in [('disposition_register',comment),('sheet_index',index),('revision_log',log),('issue_plan',plan)]}
    files['constraint_register.xlsx']=controls(issues,c)
    files['continuation_sheet.md']='\n'.join(brief).encode()
    fence=chr(96)*3
    files['design_basis.md']=('# Checks before issue\n\n'+fence+'json\n'+json.dumps(meta,indent=2)+'\n'+fence+'\n\n'+'\n'.join(notes)).encode()
    out=io.BytesIO()
    with zipfile.ZipFile(out,'w',zipfile.ZIP_DEFLATED) as z:
        for k,v in files.items():z.writestr(k,v)
    return out.getvalue()
if __name__=='__main__':
    c,x=options()
    if len(sys.argv)>1:
        data=make(c,x,int(sys.argv[2]))
        with Path(sys.argv[1]).open('xb') as f:f.write(data)
    print(json.dumps(summary(c,x)))

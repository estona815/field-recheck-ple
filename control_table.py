"""Controls tied to clauses actually present and to the objects under review."""
from issue_policy import *
from io import BytesIO
from openpyxl.styles import Font,Alignment,PatternFill
from openpyxl.utils import get_column_letter
def controls(issues,c):
    wb=openpyxl.Workbook();ws=wb.active;ws.title='CONSTRAINT REGISTER'
    headers=next(openpyxl.load_workbook(P/'templates/constraint_register_template.xlsx',read_only=True).active.values)
    ws.append(list(headers))
    ids=';'.join(cid for n,d,r in issues for cid in d['comments'])
    sh=';'.join(n+'/'+s for n,d,r in issues for s in r['reissued'])
    new=';'.join(n+'/'+s for n,d,r in issues for s in d['new'].values())
    packages=';'.join(n for n,_,_ in issues)
    from issue_checks import design_documents
    by_clause=design_documents()
    amended=';'.join(n+'/'+s for n,d,r in issues if r['info']['change_number'] for s in r['reissued'])
    active=';'.join(cid for n,d,r in issues for cid,v in d['comments'].items() if not v['void'])
    closed=';'.join(cid for n,d,r in issues for cid in d['closed'])
    def add(code,section,rule,value='',unit='',scope=packages,why='',kind='hard'):
        require(len(headers)==9,'Changed template')
        ws.append([f'RQ-{ws.max_row:03d}',by_clause[section] if code=='contract' else path(code).name,section,rule,value,unit,kind,scope,why])
    add('contract','36.609-4','Check the contract for application of the designer registration clause.',scope=packages,
        why='The supplied registration clause is present. Do not infer a waiver.')
    add('contract','52.236-25','Route technical preparation or review and approval to professionals registered in the specific field.',scope=active,
        why='Separate who raised the concern from who can approve its resolution. See review routing.')
    add('fc','18-1' ,'Solicitation change before award uses an amendment. Integrate earlier revisions into design.')
    add('fc','18-3','Use the next purchasing officer number with leading zeros.',4,'digits')
    if amended:
        add('fc','18-4','Provide a construction cost estimate before releasing the amendment.',scope=amended,
            why='Production charges do not establish construction cost impact. Await a priced takeoff.')
        add('fc','18-5.1','Keep the numeric mark and a common description of purpose on the revised sheets.',scope=amended,
            why='Use the graphic example for brevity. The owner requires a meaningful summary. Reserve the procurement number for change documents.')
        add('gfx','7.2','Use a medium cloud with the indicator adjacent.',0.35,'mm',amended)
        add('gfx','7.3','Check text height in the revision block.','3/32','in',amended)
    add('fc','18-5','Transmit drawing attachments by document type with individual bookmarks.')
    add('fc','18-5.1','Cross-reference replacement and added plots in both indices. Numeric deltas identify amendment clouds.',scope=sh)
    add('fc','Figure 18-1','Distinguish added and replaced sheets by designator, owner drawing number and caption.',scope=sh,kind='soft')
    add('fc','12-3.3.4','Chapter 12 controls if the A/E/C defaults conflict.',scope=sh,why='Give the owner CAD convention priority over the general revision layer list.')
    add('fc','12-3.5.1','Limit signed PDF size by bundle.',c['cap'],'MB')
    add('fc','12-3.5.1','Cap the plot count in one volume.',c['maxcount'],'sheets')
    add('fc','12-3.5.2','Use indexed PDF sheets and discipline bookmarks.',kind='soft')
    add('fc','12-3.5.2.1','Keep the discipline together in the same file.',scope=sh)
    add('fc','12-3.5.5','Name the final design file by job and type.',kind='soft')
    add('fc','12-3.5.6','Include job number and change identity in the amendment PDF name.')
    add('fc','12-3.6.1','Use owner revision names for clouds and delta notes in CAD.','Z-ANNO-REVC, Z-ANNO-REVS','layers',sh,'Adopted as the project convention for revisions. No new record drawing is issued.')
    add('fc','12-4.1','Check that checker initials differ from designer and drafter. Verify seal field against the sheet discipline.',scope=sh)
    add('cad','2.4.4','Coordinate discipline and sheet type with the two-place sequence.',scope=sh)
    add('cad','2.4.4.1','Avoid renumbering existing sheets. Use open numbers before an insertion suffix.',scope=new)
    add('cad','2.4.4.2','Preserve callout identifiers and move general notes ahead of ordinary sheets within discipline.',scope=sh)
    add('cad','Table 2-3','Sort by discipline using the published drawing sequence.',scope=sh)
    add('cad','Table 2-4','Match elevations, enlarged plans and details to the correct sheet type.',scope=new)
    add('gfx','7.3','Fill the issue record upward. Keep the same overflow method throughout a drawing set.',c['capacity'],'rows',sh)
    add('gfx','7.3','Show amendment as a number, concise purpose and MMM YYYY.',scope=sh,kind='soft')
    add('gfx','Figure 7-3','Displace earliest record where the first method applies.',scope=sh,kind='soft')
    add('gfx','Figure 7-4','Extend above the fixed block with the second method.',scope=sh,kind='soft')
    for clause,desc in [('5.8.3','Check completeness of each review submission.'),('5.8.3.1','Identify the issue on the correct plot.'),('5.8.3.2','Check the stated basis, including reasoned opinion.'),('5.8.3.3','Retain the severity from the review record.'),('5.8.3.4','Identify the proposed corrective action.'),('5.8.5','Do not turn personal preference into a compulsory redesign.'),('5.8.7','Write responses for valid review concerns.'),('5.8.7.1','Record agreement or disagreement explicitly.'),('5.8.7.2','Give an actionable resolution or a reason for declining.'),('5.8.7.3','Identify direct edits and referenced locations separately.'),('5.9.1.2','Preserve closed escalations. Do not silently reopen them.')]:
        add('er',clause,desc,scope=closed if clause=='5.9.1.2' else active if clause.startswith('5.8.7') else ids)
    add('rec','Markups','Treat red as removal, green as insertion and blue as clarification. Keep authority review separate.',scope=ids)
    add('er','5.8.2','Require a reviewer backcheck before closure. Route unavailability through the review manager.',scope=ids)
    add('er','5.9.1','Resolve disagreements with the review team before marking them complete.',scope=ids)
    add('gfx','7.1','Distinguish advertisement amendments from post-award modifications.',scope=packages)
    add('gfx','7.2','Place an equilateral delta beside the revision cloud on amendment sheets.',scope=sh)
    add('cad','Appendix A','General drawing defaults for cloud and indicator layers. Apply the owner precedence rule where they conflict.',scope=sh)
    add('fc','12-3.5.7','Avoid access locks in the delivered PDFs.',scope=packages)
    add('fc','12-4.1','Resolve the checking and sealing exceptions before the responsible professional signs. Preserve the client acceptance hold.',scope=sh)
    add('fc','18-5.1','Use the drawing list as a separate contract record in addition to the drawing index.',scope=new)
    add('back','6.h','Refer unresolved differences to the designated manager.',scope=ids)
    add('back','6.e(3)','Use the final design review for backchecking the proposed corrections.',scope=packages)
    add('back','6.e(4)','Plan a separate check period for the completed multi-discipline comments.',c['back'],'calendar days')
    add('back','6.g','Start backcheck ahead of advertisement. Resolve remaining issues before opening.',c['lead'],'calendar days')
    ws.freeze_panes='D2';ws.auto_filter.ref=ws.dimensions
    for j,w in enumerate([14,37,19,58,29,16,12,54,50],1):ws.column_dimensions[get_column_letter(j)].width=w
    for i,row in enumerate(ws,1):
        ws.row_dimensions[i].height=25 if i==1 else (105 if len(str(row[7].value))>180 else 60)
        for cell in row:
            cell.font=Font(name='Calibri',size=10,bold=i==1,color='FFFFFF' if i==1 else '193648')
            cell.fill=PatternFill('solid',fgColor='08585C' if i==1 else ('EDF6F4' if i%2==0 else 'FFFFFF'))
            cell.alignment=Alignment(wrap_text=True,vertical='center')
    buf=BytesIO();wb.save(buf);return buf.getvalue()

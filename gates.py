"""Screen the document-supported release gates in a simulated project. No outside legal advice."""
from frontage import *
def next_hearing(slots,asof):
    options=[x for x in slots if dt(x[2])>=asof]
    if not options:raise ValueError('No eligible meeting in the issued calendar')
    return min(options,key=lambda row:dt(row[0]))
def decision(records,asof):
    meeting,post,file_by=next_hearing(records['slots'],asof)
    delay=(dt(meeting)-dt(records['deadline'])).days
    return dict(first=meeting,posted=post,file_by=file_by,days_after=delay,
        stop=bool(records['unresolved'] and delay>0),
        release=not records['unresolved'] and not records['water_pending'] and not records['park_pending'])
def collect(request):
    q=physical()
    asof=dt(take('dated ('+DATE+')',request)[1])
    check(dt(q['deadline']).strftime('%m/%d') in request and 'street tree' in request.lower(),'Requested scope differs')
    agency='Correspondence/Agency/'
    client=mail('Client/*redline*.eml')
    recipient=take(r'([A-Z][a-z]+ [A-Z][a-z]+) (?:Senior )?Vice President, Land Development',client)[1]
    company=take(r'Vice President, Land Development ([A-Z][a-z]+ Land Partners)',client)[1]
    record_goal=take(r'(\d+/\d+) recordation',client)[1]+'/'+str(asof.year)
    check(company.split()[0] in request and recipient.split()[0] in request,'Client mismatch')
    take('single.family',mail('Client/*turf_exemption*.eml'))
    approval=pdf(agency+'*Conditions_of_Approval*.pdf')
    c=take(r'Conditions (\d+) through \d+\) Any significant change.*?landscape and streetscape.*?public hearing.*?Town Advisory Board and Planning Commission.*?prior to staff',approval[2])
    take('significant change under Condition '+c[1],approval[3])
    take('irrigation demand worksheet.*hydrozone',approval[4])
    case=take(r'TM-\d+-\d+',approval[0])[0]
    calendar=pdf('Meeting Notes/*TAB_Calendar*.pdf')
    days=int(take(r'Application Submittal Deadline \((\d+) days',calendar[0])[1])
    take('landscape design review.*?same '+str(days)+'-day',calendar[2])
    slots=re.findall(r'('+DATE+r') Wednesday \d+:\d+ PM ('+DATE+r') ('+DATE+r')',calendar[0])
    check(len(slots)==12 and all((dt(m)-dt(s)).days==days for m,p,s in slots),'Calendar inconsistent')
    upcoming,posted,closed=min((r for r in slots if dt(r[0])>asof),key=lambda r:dt(r[0]))
    check(dt(closed)<asof and dt(posted)>asof,'Recalculate schedule window')
    board=pdf('Correspondence/Client/*HOA*.pdf')
    take(re.escape(upcoming)+'.*?public comment',board[1])
    previous=pdf('Design-Drafting/Survey/*Ph1-2_FinalMap*.pdf')
    rec=take(r'BOOK (\d+) OF PLATS, AT PAGE (\d+), AS INSTRUMENT NO. (\d{8}-\d+)',previous[4])
    book,page,ref=rec.groups()
    date=datetime.strptime(ref[:8],'%Y%m%d').date()
    title=pdf('Reference/Title/*Preliminary_Title*.pdf')[2]
    take(re.escape(fmt(date))+'.*?'+re.escape(ref),title)
    time=take(r'Each successive final map.*?within two \((\d+)\) years.*?recorded',approval[1])
    runway=date.replace(year=date.year+int(time[1]))
    response=pdf(agency+'*ExtensionOfTime*.pdf')
    take('declines to act',response[2])
    take('recordation date',mail('Agency/*map_status*.eml'))
    conflicting=max(dt(t) for t in re.findall(DATE,mail('*/Title_officer*.eml')))
    check(conflicting>runway,'Different title assumptions')
    q['title_claim']=str(conflicting.year)
    turf=pdf('Reference/*Turf*Bulletin*.pdf')
    version=take(r'WRC-\d{4}-\d+',turf[0])[0]
    limit=take(r'Compliance Deadline\s*[: ]\s*('+DATE+')',turf[0])[1]
    take('HOA.owned or HOA.managed common.area',turf[1]);take('3.1 Playground.*?installed and operable',turf[1])
    take('waiver is not available',turf[3])
    prior=pdf('Design-Drafting/Landscape/*Ph1-2*APPROVED*.pdf')
    take(f"{q['prior_turf']:,} SF WITHIN DESIGNATED PLAY AREA",prior[8])
    current=pdf('Design-Drafting/Landscape/*Ph3_Landscape*.pdf')
    take('exempt',current[5])
    take('central open turf.*?walking path.*?bench',current[9])
    check(not re.search(r'\b(?:playground|swings?|slides?|climbing)\b',' '.join(current[9:13]),re.I),'Play evidence changed')
    check('single-family' in turf[1] and 'street' in approval[4].lower(),'Project references differ')
    log=tabs('Correspondence/*Resubmittal_Tracker.xlsx')
    r,=[row for row in log['Comment Response Log'].values if row[2]=='L-5']
    take('10 ft',r[6])
    actions={row[0]:row for row in log['Outstanding Items'].values if type(row[0])==int}
    take('10/09',mail('*internal*.eml'))
    q['manager']=str(actions[1][2])
    check(q['open']=='Open' and q['delta']>0 and q['turf_sf']>q['prior_turf'],'Refresh scenario')
    q.update(date=fmt(asof),recipient=recipient,client=company,condition=c[1],case=case,lead=days,slots=slots,
        upcoming=upcoming,posting=posted,closed=closed,record_goal=record_goal,book=book,page=page,ref=ref,recorded=fmt(date),
        present=fmt(runway),bulletin=version,limit=limit,unresolved=True,water_pending=True,park_pending=True)
    q.update(decision(q,asof))
    check(q['stop'] and not q['release'] and dt(q['first'])<dt(q['record_goal'])<=runway,'No supported hold scenario')
    return q
if __name__=='__main__':
    source=Path(sys.argv[1]).read_text()
    q=collect(source)
    print(json.dumps(dict(minimum=q['minimum'],after=q['new'],increment=q['add_gal'],target=q['deadline'],
        first_meeting=q['first'],delay=q['days_after'],decision='hold' if q['stop'] else 'recheck')))

"""Generate bounded internal review responses at the source. Do not edit an evaluation archive."""
import re
def response(d,cid,r):
    a=r['mark'];refs=sorted(set(r['others']))
    view=a['sheet']+' / '+a['view']
    op=r['probable_action'].strip().rstrip('.')
    def phrase(s):
        s=re.sub(r'\s+',' ',s.strip())
        if not s or len(re.findall(r'[a-z]{2,}',s.lower()))>12:raise ValueError('Review an extended noun group manually')
        return s
    def sentence(s):return s[0].upper()+s[1:]+'.'
    if cid in d['new']:
        new=d['new'][cid]
        item=phrase(d['index'][new]['SHEET_NAME'].lower())
        result=f"Add sheet {new} for {item}. Point the callout in {view} to this sheet."
    elif a['kind']=='DELETION':
        m=re.fullmatch(r'Delete the (.+?)(?: from .+?| shown) and reissue (?:the )?(.+?)(?: with a (.+?))?; sweep .+',op,re.I)
        if not m:raise ValueError('Approval needed on changed demolition scope')
        old,part,sub=m.groups()
        result=f"Remove the {phrase(old)} in {view}."
        if sub:result+=f" Coordinate a {phrase(sub)} with the structural designer."
        result+=f" Redraw the {phrase(part)} and reconcile dependent sections."
    else:
        if op.lower().startswith('consider '):
            action=op.split(' ',1)[1]
            changes=[('relocating','relocate'),('reordering','reorder'),('moving','move'),('showing','show'),('matching','match'),('repeating','repeat'),('adding','add'),('aligning','align')]
            for start,verb in changes:
                if action.startswith(start+' '):action=verb+action[len(start):];break
            else:action='use '+action
            result=f"Adopt the drafting preference on {view}. "+sentence(phrase(action))
        else:
            v,obj=op.split(' ',1)
            verb={'revise':'Update','lower':'Drop','dimension':'Annotate','add':'Include','correct':'Fix','complete':'Finish'}.get(v.lower())
            if not verb:raise ValueError('Unsupported direction')
            chunks=re.split(r' and (?:the )?',obj,maxsplit=1)
            result=f"{verb} {phrase(chunks[0])} on {view}."
            if len(chunks)>1:
                extra=phrase(chunks[1])
                if extra.startswith('revise '):result+=' '+sentence('coordinate '+extra[7:])
                else:result+=' '+sentence('check and update '+extra)
    if refs:result+=' Backcheck '+', '.join(refs)+'.'
    return result

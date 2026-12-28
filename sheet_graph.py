"""Extract drawing-level references and trace in the reverse direction within one issued package."""
from pathlib import Path
import collections as co, csv, re, json
from xml.etree import ElementTree as xml
import pymupdf
P=Path('project')
def require(ok,explanation):
    if not ok:raise ValueError(explanation)
def rows(path):
    with (P/path).open(newline='',encoding='utf-8-sig') as f:return list(csv.DictReader(f))
def one(s,seq):
    a=list(seq)
    if len(a)!=1:raise ValueError((s,len(a)))
    return a[0]
def scan(f):
    doc=pymupdf.open(f)
    with doc:
        require(len(doc)==1,'One sheet per plot required')
        p=doc[0]
        w=p.get_text('words')
        drawing=p.get_drawings()
        boxes=[d['rect'] for d in drawing if d['rect'].width>.2*p.rect.width and d['rect'].height>.32*p.rect.height and d['rect'].x0>.04*p.rect.width and d['rect'].x1<.88*p.rect.width]
        require(boxes,'No drawing borders')
        views={}
        refs={}
        for r in boxes:
            ids=[s for x,y,_,__,s,*_ in w if 0<x-r.x0<25 and 0<y-r.y1<21 and re.fullmatch('[A-Z0-9]+',s)]
            node=one('missing or ambiguous view on '+f.stem,ids)
            require(node not in views,'Repeated view')
            views[node]=r;refs[node]=[]
            inside=[a for a in w if (a[0],a[1]) in r]
            for x,y,u,v,s,*_ in inside:
                if not re.fullmatch(r'[A-Z]{1,2}-\d{3}',s):continue
                pts=[a[4] for a in inside if 10<y-a[1]<22 and abs((x+u-a[0]-a[2])/2)<5 and re.fullmatch('[A-Z0-9]+',a[4])]
                ref=one('callout '+s,pts)
                refs[node].append(s+'/'+ref)
        annotations={}
        for a in p.annots():
            inf=a.info
            if not re.fullmatch('MK-[0-9]+-[0-9]+',inf['id']):continue
            x,y,u,v=a.rect
            which=one('mark '+inf['id'],(i for i,r in views.items() if ((x+u)/2,(y+v)/2) in r))
            require(inf['id'] not in annotations,'Repeated markup')
            annotations[inf['id']]=dict(author=inf['title'],date=inf['creationDate'][2:10],view=which,kind=inf['subject'].upper(),
                color=[round(z,2) for z in a.colors['stroke']],area=(u-x)*(v-y)/72**2)
        text=' '.join(p.get_text().split())
        def read(k):
            m=re.search(k,text)
            return m.group(1) if m else None
        names={k:read(k+' BY: (\\S+)') for k in ('DESIGNED','DRAWN','CHECKED')}
        names.update(seal=read(r'REGISTERED PROFESSIONAL - (\w+)'))
        prior=read('REVISION \\(ISSUE\\) BLOCK MARK DESCRIPTION DATE (.*?) OWNER')
        return dict(views=refs,marks=annotations,title=names,old_marks=len(re.findall(r'\b[A-Z]{3} 20\d\d\b',prior or '')))
def closure(graph,initial):
    changed=set(initial)
    todo=list(initial)
    while todo:
        for r in graph.get(todo.pop(),[]):
            if r not in changed:
                todo.append(r);changed.add(r)
    return changed
def sheets(views):return set(k.split('/')[0] for k in views)
def observe(package):
    folder=P/'drawings'/(package.lower().replace('-','')+'_current')
    index={r['SHEET_NUMBER']:r for r in rows('index/sheet_index_export_'+package+'.csv')}
    files={p.stem.split('_')[-1]:p for p in folder.glob('*.pdf')}
    require(index.keys()==files.keys(),'Index does not match current issue')
    docs={k:scan(p) for k,p in sorted(files.items())}
    back=co.defaultdict(set);loose=co.defaultdict(set);miss=[]
    marks={}
    for k,d in docs.items():
        for i,ns in d['views'].items():
            for target in ns:
                s,j=target.split('/')
                if s not in docs or j not in docs[s]['views']:
                    miss.append([k+'/'+i,target]);continue
                back[target].add(k+'/'+i)
                loose[s].add(k)
        for ref,r in d['marks'].items():
            require(ref not in marks,'Annotation identity repeated')
            marks[ref]=dict(r,sheet=k)
    require(not miss,'References to unknown blocks '+str(miss))
    log=xml.parse(P/'review'/('eor_markup_log_'+package+'.xml')).getroot()
    findings={}
    for row in log:
        cid=row.get('id')
        data={x.tag:(x.text or '').strip() for x in row}
        require(cid not in findings and row.get('package')==package,'Check package')
        mk=marks.get(row.get('markup_ref'))
        if mk:
            s=mk['sheet']
            affected=sorted(sheets(closure(back,[s+'/'+mk['view']]))-{s})
            extra=sorted(closure(loose,[s])-set(affected)-{s})
        else:affected=[];extra=[]
        findings[cid]=dict(data,mark=mk,others=affected,excess=extra)
    return dict(docs=docs,index=index,comments=findings,edges=sum(len(v) for v in back.values()),views=sum(len(d['views']) for d in docs.values()))
if __name__=='__main__':
    for p in rows('contract/solicitation_schedule.csv'):
        d=observe(p['PACKAGE'])
        print(p['PACKAGE'],len(d['docs']),d['views'],d['edges'],len(d['comments']))
        print([(k[-3:],len(r['others']),len(r['excess'])) for k,r in d['comments'].items() if r['excess'] or not r['mark']])

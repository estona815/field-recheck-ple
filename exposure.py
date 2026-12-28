"""Interpolate the first rising thermal crossings using the participant's primary records."""
from pathlib import Path
from pypdf import PdfReader
from docx import Document
import re,csv,math,io,sys,json
def only(seq):
    a,=list(seq)
    return a
def readpdf(f):
    return ' '.join(' '.join(p.extract_text() for p in PdfReader(f).pages).split())
def first(rows,col,delta):
    target=delta+rows[0][col]
    for a,b in zip(rows,rows[1:]):
        assert b['time_min']>a['time_min']
        if a[col]<target<=b[col]:
            r=(target-a[col])/(b[col]-a[col])
            return {k:u+r*(b[k]-u) for k,u in a.items()}
    raise ValueError('No crossing in simulated time. Avoid extrapolation.')
def capture(pattern,t):
    return only(re.findall(pattern,t,flags=re.I))
def analyze(root):
    data=only((root/'Projects').glob('*/Validation/*companion*csv'))
    p=data.parent.parent
    raw=data.read_text()
    run=capture(r'\(([a-z0-9_-]+_rev[A-Z])\)',raw)
    sim=[{k:float(v) for k,v in d.items()} for d in csv.DictReader(x for x in raw.splitlines() if not x.startswith('#'))]
    assert all(b['time_min']>a['time_min'] for a,b in zip(sim,sim[1:]))
    assert all(r['T_unexposed_max_C']>=r['T_unexposed_avg_C'] for r in sim)
    assert len(sim)>2 and all(math.isfinite(v) for r in sim for v in r.values())
    report,cert=[readpdf(only(data.parent.glob(q))) for q in ('*test_report*pdf','*certification*pdf')]
    tid=capture(r'Report Number: ([a-z]+-[0-9-]+)',report)
    cid=capture(r'Document No.: ([a-z-]+[0-9-]+)',cert)
    assert tid in cert and tid in raw
    spec=only((p/'Reports').glob('*Phase1*docx'))
    draft=' '.join(a.text for a in Document(spec).paragraphs)
    assert run in draft
    limits=[tuple(map(float,capture(pattern,report))) for pattern in (r'maximum rise reached (\d+) degC at (\d+) min',r'mean rise reached (\d+) degC at (\d+) min')]
    pt,D=limits[0];av,Dt=limits[1]
    tc=int(capture(r'governing thermocouple at the moment the criterion was reached: thermocouple (\d+)',report))
    testmean=float(capture(r'mean rise stood at approximately ([0-9.]+) degC',report))
    a=first(sim,'T_unexposed_max_C',pt)
    b=first(sim,'T_unexposed_avg_C',av)
    air=sim[0]['T_unexposed_avg_C']
    assert air==sim[0]['T_unexposed_max_C']
    revised=list(csv.DictReader(x for x in only(data.parent.glob('*revised*.csv')).read_text().splitlines() if not x.startswith('#')))
    old,new=map(float,[revised[0]['as_tested_min'],revised[0]['revised_min']])
    assert old==D and float(revised[1]['revised_min'])==Dt
    proc=readpdf(only(root.glob('Firm/QA/*Validation*.pdf'))).split('Worked Example')[0]
    nums=[float(k) for k in re.findall(r'default value (?:for the same class of problem )?is ±([0-9.]+) min',proc)]
    assert len(nums)==3
    perc=float(capture(r'acceptance criterion is .{0,12}?([0-9]+)% of D',proc))
    reference=min(D,Dt)
    tol=perc*reference/100
    est=float(capture(r'simulation predicts S = ([0-9.]+) min',draft))
    stamp=only(q.text for q in Document(spec).paragraphs if q.text.startswith('CFD thermal analysis only.'))
    single=a['time_min'];mean=b['time_min'];u=math.hypot(*nums)
    delta=min(single,mean)-reference
    dims=[capture(q,cert) for q in (r'Leaf thickness [^)]*\) (\d+) mm',r'Cavity width [^)]*\) (\d+) mm',r'Overall specimen thickness (\d+) mm',r'(\d+-gauge) \(([0-9.]+) mm\)',r'Tie vertical spacing (\d+) mm',r'Tie embedment into each leaf (\d+) mm')]
    assert 2*int(dims[0])+int(dims[1])==int(dims[2])
    for val in dims[:3]+list(dims[3])+dims[-2:]:
        assert val in draft and (val in report or val in dims[2:3])
    setup=only((p/'Case/verification').glob('*grid*.txt')).read_text().splitlines()[0]
    assert 'desert-fire' in setup
    rung=float(capture(r'requires (\d+) min of demonstrated endurance',cert))
    rating=float(capture(r'certifies the assembly for a (\d+)-hour',cert))
    return dict(test=tid,cert=cid,run=run,ambient=air,threshold=pt,average=av,tc=tc,
        measured=D,later=Dt,accepted_max=reference+tol,alt=new,sim=single,simmean=mean,proposal=est,
        obs_gap=Dt-D,sim_gap=mean-single,obs_excess=pt-testmean,sim_excess=a['T_unexposed_max_C']-a['T_unexposed_avg_C'],
        obs_mean=testmean,sim_mean=a['T_unexposed_avg_C']-air,tolerance=tol,percent=perc,uncertainties=nums,
        combined=u,error=delta,stamp=stamp,dimensions=dims,rating=rating,rung=rung)
if __name__=='__main__':
    print(json.dumps(analyze(Path.cwd()),ensure_ascii=False))

"""Recompute crossing times using a second interpolation on actual and perturbed traces."""
from exposure import analyze,first,only
from pathlib import Path
from docx import Document
import re,io,zipfile,sys,csv,math,hashlib,json
import numpy as np
def audit(root,doc):
    q=analyze(root)
    data=only((root/'Projects').glob('*/Validation/*companion*csv'))
    reader=np.genfromtxt(io.StringIO('\n'.join(l for l in data.read_text().splitlines() if not l.startswith('#'))),names=True,delimiter=',')
    t=reader['time_min']; assert np.all(np.diff(t)>0)
    points=[]
    for k,lim,val in [('T_unexposed_max_C','threshold','sim'),('T_unexposed_avg_C','average','simmean')]:
        values=reader[k]-reader[k][0]
        idx=int(np.flatnonzero(values>=q[lim])[0])
        assert 0<idx<len(t) and np.all(values[:idx]<q[lim])
        s=np.interp(q[lim],values[idx-1:idx+1],t[idx-1:idx+1])
        assert t[idx-1]<s<=t[idx] and abs(q[val]-s)<1e-8
        points.append(s)
        for dt,dy in ((1.,40.),(.83,-1.57),(1.35,0.)):
            rows=[{'time_min':float(a)*dt,k:float(b)+dy} for a,b in zip(t,reader[k])]
            assert abs(first(rows,k,q[lim])['time_min']-s*dt)<1e-8
        try:first(rows[:idx],k,q[lim])
        except ValueError:pass
        else:raise AssertionError('Failed to reject missing crossing')
    assert abs(np.diff(points)[0]-q['sim_gap'])<1e-8
    assert abs(np.interp(points[0],t,reader['T_unexposed_max_C']-reader['T_unexposed_avg_C'])-q['sim_excess'])<1e-8
    assert math.isclose(np.linalg.norm(q['uncertainties']),q['combined'])
    from decide import decision,verdict,next_step
    d=decision(q)
    reference=min(q['measured'],q['later'])
    value=min(points)
    assert abs((value-reference)-d['E'])<1e-7
    assert abs(q['error']-d['E'])<1e-7
    assert abs((reference+q['tolerance'])-q['accepted_max'])<1e-7
    assert (abs(value-reference)>d['u'])==d['outside_uncertainty']
    with zipfile.ZipFile(doc) as z:
        assert not z.testzip()
        assert all(b'TargetMode="External"' not in z.read(k) for k in z.namelist() if k.endswith('.rels'))
    txt=' '.join(p.text for p in Document(doc).paragraphs)
    for v in ('test','cert','run','stamp'):assert q[v] in txt
    assert verdict(d) in txt and next_step(d) in txt
    items=[(k,f"{q[k]:g} min") for k in ['measured','later','alt','proposal','tolerance','rung']]
    items+=[(k,f"{q[k]:.2f} min") for k in ['sim','simmean','sim_gap','combined']]
    items+=[(k,f"{q[k]:g} °C") for k in ['ambient','threshold','average','obs_mean','obs_excess']]
    items+=[(k,f"{q[k]:.2f} °C") for k in ['sim_mean','sim_excess']]
    assert all(item in txt for k,item in items)
    assert f"{d['E']:+.2f} min" in txt and f"{d['signed_percent']:+.2f}%" in txt
    return dict(sha256=hashlib.sha256(doc.read_bytes()).hexdigest(),bytes=doc.stat().st_size,native_docx=True,
        count_crossings=len(points),perturbations=6,missing_crossings_rejected=2,verified_unit_fields=len(items)+2,finding=verdict(d))
if __name__=='__main__':print(json.dumps(audit(Path.cwd(),Path(sys.argv[1]))))

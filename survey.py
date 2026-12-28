"""Rigidly register the issued 3D survey from reflective spheres. All lengths in feet."""
from itertools import permutations
import numpy as np
from pathlib import Path
import csv,re,json
def single(expr):
    f,=Path('project').glob(expr)
    return f
def register():
    with single('20_survey/*.csv').open() as f:
        wanted=np.array([[float(r[t+'_ft']) for t in 'xyz'] for r in csv.DictReader(f)])
    with single('40*/*.ply').open('rb') as f:
        header=[]
        for i in range(50):
            t=f.readline().decode().strip()
            header.append(t)
            if t=='end_header':break
        assert 'format binary_little_endian 1.0' in header
        assert [t.split()[-1] for t in header if t.startswith('property')]==['x','y','z','intensity']
        n=int(next(t for t in header if t.startswith('element vertex')).split()[-1])
        p=np.fromfile(f,'<f4').reshape(n,4)
    high=p[p[:,3]>240,:3].astype(float)
    centres=[];radii=[]
    while len(high)>0:
        group=np.linalg.norm(high-high[0],axis=1)<.7
        q=high[group];high=high[~group]
        assert len(q)>15
        fit=np.linalg.lstsq(np.c_[2*q,np.ones(len(q))],(q*q).sum(1),rcond=None)[0]
        centres.append(fit[:3]);radii.append(float(np.sqrt(fit[3]+fit[:3]@fit[:3])))
    assert len(centres)==len(wanted)==4
    fits=[]
    for perm in permutations(centres):
        a=np.array(perm)
        u,_,vt=np.linalg.svd((a-a.mean(0)).T@(wanted-wanted.mean(0)))
        R=u@np.diag([1,1,np.linalg.det(u@vt)])@vt
        if R[2,2]<.90:continue
        t=wanted.mean(0)-a.mean(0)@R
        err=np.linalg.norm(a@R+t-wanted,axis=1)
        fits.append((float(np.sqrt((err**2).mean())),R,t))
    fits.sort(key=lambda a:a[0])
    rms,R,t=fits[0]
    assert rms<.05 and fits[1][0]>5*rms
    return p[:,:3]@R+t,dict(rms_ft=rms,other_ft=fits[1][0],count=n,sphere_radii_ft=radii,rotation=R.tolist(),translation=t.tolist())
def openings():
    out={}
    with single('60*/*csv').open() as f:
        for row in csv.DictReader(f):
            k=row['panel'];side=row['wall']
            if side not in list('SNWE'):continue
            a,b=[float(row['erected_'+x+'_ft']) for x in ['start','width']]
            out[k]={'side':side,'from':a,'to':a+b,'width':b}
    return out
def slice_wall(p,key,W,H):
    axis=int(key in 'WE');e={'S':0,'N':H,'W':0,'E':W}[key]
    low=abs(p[:,1-axis]-e)<.075
    return p[low][:,[axis,2]]
if __name__=='__main__':
    points,meta=register()
    print(meta['rms_ft'],meta['other_ft'],meta['sphere_radii_ft'])
    print(np.percentile(points,[.5,5,50,95,99.5],axis=0))
    for k in 'SNWE':
        wall=slice_wall(points,k,240,180)
        print(k,len(wall))
        for mark,q in openings().items():
            if q['side']!=k:continue
            a,b=q['from'],q['to']
            h=wall[(wall[:,0]>a+.18)&(wall[:,0]<b-.18),1]
            print(mark,np.histogram(h,bins=np.arange(0,33,4))[0])

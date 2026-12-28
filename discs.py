"""Compare an unbroken ring with segmented arcs, independently by topology and by radial coverage."""
from pathlib import Path
import numpy as np,json,hashlib
from scipy.ndimage import label,find_objects,maximum_filter
from scipy.signal import fftconvolve
from search import groups,legend,read,write,HERE,one
from collections import Counter
def lines(q,axis):
    counts=(q<65).sum(axis=axis)
    ticks=[x for x in groups(np.where(counts>min(q.shape)*.48)[0]) if 3<=len(x)<=5 and counts[x].max()<.85*q.shape[axis]]
    # The outside and inside faces of walls run the full extent of this view.
    return int(ticks[0][0]),int(ticks[-1][-1])
def geometry(sheet):
    x,r=lines(sheet,0);y,t=lines(sheet,1)
    assert 0<x<r and 0<y<t
    return x,y,r,t
def mark(q,cut=85):
    # Continuous diametral stroke and approximate circular cross-section are both required.
    a=q<cut
    if a.shape!=(45,45):return
    y,x=np.indices(a.shape);x=x-22;y=y-22
    if np.max(a[20:25,8:37].sum(axis=1))<22:return
    radius=np.hypot(x,y)
    ring=(radius>=10)&(radius<16)
    foreground=a&ring
    if (a&(radius>17)).sum()>92 or (a&(radius<9)&(abs(y)>3)).sum()>20:return
    if min((foreground&(y*dy>0)&(x*dx>0)).sum() for dx in [1,-1] for dy in [1,-1])<14:return
    objects,n=label(a,np.ones((3,3)))
    if not objects[22,22]:return
    share=(foreground&(objects==objects[22,22])).sum()/foreground.sum()
    pieces=len(set(objects[foreground].tolist()))
    if share<.58 and pieces>=6:return 'broken'
    if share>.92 and pieces<=2:return 'whole'
def cc(sheet,bounds,cut):
    x,y,r,t=bounds
    ink=sheet[y:t,x:r]<cut
    comp,num=label(ink,np.ones((3,3)))
    pop=np.bincount(comp.ravel())
    out=[]
    for i,(h,w) in enumerate(find_objects(comp),1):
        if not (75<=pop[i]<=510 and 25<=w.stop-w.start<=36 and 7<=h.stop-h.start<=33):continue
        u=x+(w.start+w.stop-1)//2;v=y+(h.start+h.stop-1)//2
        k=mark(sheet[v-22:v+23,u-22:u+23],cut)
        if k:out.append([u,v,k])
    return out
def angles(sheet,bounds,symbol):
    x,y,r,t=bounds
    f=(sheet[y:t,x:r]<100).astype(np.float32)
    # Match the solid outline, then distinguish missing sectors around its estimated centre.
    p=(symbol>.5).astype(np.float32)
    z=fftconvolve(f,p[::-1,::-1],mode='same')
    scores=z/p.sum()
    peaks=np.argwhere((scores==maximum_filter(scores,17))&(scores>.48))
    out=[]
    ang=np.linspace(0,2*np.pi,120,endpoint=False)
    for j,i in peaks:
        if min(j,i,f.shape[0]-j,f.shape[1]-i)<20:continue
        s=f[j-20:j+21,i-20:i+21]
        if s[19:22,9:32].sum()<48 or s[:4,:].sum()+s[-4:,:].sum()>35:continue
        def sector(scale):
            radius=np.arange(*scale)[:,None]
            return s[np.rint(20+np.sin(ang)*radius).astype(int),np.rint(20+np.cos(ang)*radius).astype(int)]
        shell=sector((10,16)).max(axis=0);inside=sector((5,9))
        if inside[:,np.abs(np.sin(ang))>.65].mean()>.1 or shell.mean()<.52:continue
        cuts=int(np.count_nonzero(np.diff(np.r_[shell,shell[0]])))
        if cuts==0 and shell.min():k='whole'
        elif cuts>=10 and shell.mean()<.94:k='broken'
        else:continue
        out.append([int(i+x),int(j+y),k])
    return out
def compare(a,b):
    def near(t,u):return abs(t[0]-u[0])<=3 and abs(t[1]-u[1])<=3 and t[2]==u[2]
    return [t for t in a if sum(near(t,u) for u in b)!=1]

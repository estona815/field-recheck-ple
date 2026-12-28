"""Match glyphs on an issued symbol sheet to dark and screened drawing objects.
Only reads the participant's drawing set. No saved patches or fitted weights.
"""
from pathlib import Path
from collections import Counter
import csv,sys,json,math,re,hashlib
import numpy as np
from PIL import Image
from scipy.ndimage import maximum_filter,uniform_filter
from scipy.signal import fftconvolve
HERE=Path(__file__).resolve().parent
def one(p):
    f,=Path('drawings').glob(p)
    return f
def groups(arr):
    return [x for x in np.split(arr,np.where(np.diff(arr)>1)[0]+1) if len(x)]
def read(pr):
    with Image.open(one(pr+'*.png')) as f:
        return np.asarray(f.convert('L'))
def legend():
    src=read('E-001')
    table=one('E-002*.md').read_text()
    codes=re.findall(r'^\| ([A-Z]+[0-9]+) \|',table,re.M)
    h,w=src.shape
    rows=np.where(np.sum(src<250,axis=1)>w*.77)[0]
    boundaries=np.array([int(np.mean(t)) for t in groups(rows)])
    gaps=np.diff(boundaries)
    step=Counter(gaps.tolist()).most_common(1)[0][0]
    idx,= [v for v in groups(np.where(abs(gaps-step)<3)[0]) if len(v)==len(codes)+1]
    centres=[(boundaries[i]+boundaries[i+1])//2 for i in idx[1:]]
    left=int(w*.064);right=int(w*.083)
    result={}
    for mark,y in zip(codes,centres):
        line=src[y-step//3:y+step//3,left:right]
        u,v=np.where(line<120)
        assert len(u)>100
        cx=int((v.min()+v.max())//2+left)
        cy=int((u.min()+u.max())//2+y-step//3)
        patch=src[cy-22:cy+23,cx-22:cx+23]
        assert patch.shape==(45,45)
        result[mark]=np.maximum(0.,(180.-patch.astype(np.float32))/163)
    return result
def small(a):
    h,w=a.shape
    return np.asarray(Image.fromarray(a).resize((w//3,h//3),Image.Resampling.BOX))
def find(prefix,lib):
    src=read(prefix)
    h,w=src.shape
    x0,y0=round(w*.045),round(h*.034)
    x1,y1=round(w*.692),round(h*.936)
    x1-=(x1-x0)%3;y1-=(y1-y0)%3
    img=src[y0:y1,x0:x1]
    field=np.maximum(0.,(180.-img.astype(np.float32))/163)
    mini=small(field)
    den=np.sqrt(np.maximum(1.e-4,uniform_filter(mini*mini,15)*225))
    pro=[]
    for k,pat in lib.items():
        l=small(pat);l=l/np.linalg.norm(l)
        filt=fftconvolve(mini,l[::-1,::-1],mode='same')/den
        loc=np.argwhere((filt==maximum_filter(filt,7))&(filt>.74)&(den>1.75))
        for y,x in loc:pro.append((float(filt[y,x]),3*int(x)+1,3*int(y)+1,k))
    pro.sort(reverse=True);seen=set()
    profiles=list(lib)
    vectors=np.stack(list(lib.values())).reshape(len(lib),-1)
    vectors/=np.linalg.norm(vectors,axis=1)[:,None]
    hits=[]
    for score,x,y,k in pro:
        if (x//10,y//10) in seen:continue
        if x<25 or y<25 or x+25>=field.shape[1] or y+25>=field.shape[0]:continue
        window=field[y-25:y+26,x-25:x+26]
        patches=np.lib.stride_tricks.sliding_window_view(window,(45,45)).reshape(49,-1).copy()
        energy=np.maximum(1.e-5,np.linalg.norm(patches,axis=1))
        matched=(patches@vectors.T)/energy[:,None]
        best=matched.max(axis=0)
        pos=int(best.argmax());j=int(matched[:,pos].argmax())
        value=float(best[pos]); runner=float(np.partition(best,-2)[-2])
        if value<.70:continue
        x+=j%7-3;y+=j//7-3
        for a in [-1,0,1]:
            for b in [-1,0,1]:seen.add((x//10+a,y//10+b))
        hits.append([prefix,profiles[pos],x+x0,y+y0,round(value,5),round(value-runner,5),round(float(energy[j]),3)])
    return sorted(hits,key=lambda r:(r[3],r[2]))
def write(path,data):
    if path.exists():assert path.read_bytes()==data
    else:
        with path.open('xb') as f:f.write(data)
if __name__=='__main__':
    lib=legend()
    for sheet in sys.argv[1:]:
        hits=find(sheet,lib)
        print(sheet,len(hits),[(n,dict(Counter(t[1] for t in hits if t[4]>=n))) for n in [.93,.84,.76]],flush=True)
        write(HERE/(sheet+'.json'),json.dumps(hits).encode())

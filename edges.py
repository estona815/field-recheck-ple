"""Pair screened views with their owning quadrant using the two dashed reference lines on each plan."""
import numpy as np,json,hashlib
from search import read,groups,HERE,legend,one,write
from collections import Counter
def locate(im,axis):
    y=int(im.shape[0]*.04);x=int(im.shape[1]*.0485)
    win=im[y:int(im.shape[0]*.82),x:int(im.shape[1]*.676)]
    start=[x,y][axis]
    a=(win if axis==0 else win.T)<65
    spans=groups(np.where(a.sum(axis=0)>820)[0])
    ticks=[int(np.rint(start+np.mean(q))) for q in spans if 3<=len(q)<=6 and 65<np.median(np.count_nonzero(np.diff(a[:,q],axis=0),axis=0))<240]
    assert len(ticks)==1,ticks
    return ticks[0]
def anchor(im,axis,origin):
    view=im[175:3600,330:4600]
    q=(view if axis==0 else view.T)<65
    walls=[np.mean(a)+[330,175][axis] for a in groups(np.flatnonzero(q.sum(axis=0)>1100)) if len(a)==4 and np.median(np.count_nonzero(np.diff(q[:,a],axis=0),axis=0))<25]
    return float(max(walls,key=lambda u:abs(u-origin)))

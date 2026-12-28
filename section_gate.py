"""Screen a color-coded architectural section before considering overhead service routing.

Only classify a zone. Never dimension it from pixels. Abstain on missing color or ambiguous geometry.
The numeric schedule and obstruction tests remain authoritative.
"""
import numpy as np

def spans(indices,bridge):
    return [group for group in np.split(indices,np.flatnonzero(np.diff(indices)>bridge)+1) if len(group)]

def classify(rgb):
    if rgb.ndim!=3 or rgb.shape[-1]!=3:raise ValueError('RGB sheet required')
    r,g,b=rgb.astype(np.int16).transpose(2,0,1)
    h,w=r.shape
    yes=(g>r+3)&(g>b+3)&(r>120)
    no=(r>g+4)&(r>b+4)&(g>150)
    # Find a common axis with both height restrictions and path zones.
    minimum=.05*w
    groups=spans(np.flatnonzero((no.sum(axis=0)>.07*h)&(yes.sum(axis=0)>.007*h)),max(2,w//500))
    picks=[x for x in groups if len(x)>minimum]
    if len(picks)!=1:raise ValueError('No unique section')
    x=picks[0]
    def lines(mask):
        occupied=np.where(mask[:,x].sum(1)>.62*len(x))[0]
        return [(int(y[0]),int(y[-1])) for y in spans(occupied,int(.014*h)) if len(y)>=.005*h]
    free=lines(yes)
    exclusion=lines(no)
    if not free or not exclusion:raise ValueError('Missing red or green band')
    clear=max(exclusion,key=lambda row:row[1]-row[0])
    if clear[1]-clear[0]<.08*h:raise ValueError('Clear height not identified')
    if abs(free[-1][0]-clear[1])>.015*h:raise ValueError('No verified underfloor pathway')
    if len(free)==1:
        # Red must run continuously above the clear zone to rule an overhead path out.
        if len(exclusion)!=1:raise ValueError('Unknown upper geometry')
        overhead=False
    elif len(free)==2:
        if len(exclusion)!=2 or free[0][1]>=clear[0] or free[0][0]<=exclusion[0][1]:raise ValueError('Unverified overhead band')
        overhead=True
    else:raise ValueError('Multiple possible details')
    return dict(has_overhead_band=overhead,has_underfloor_band=True)


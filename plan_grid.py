"""Quantities from a tiled power plan, detail sheets, fire plan and architectural key.
Assumptions apply to the issued 200 dpi sheet layout. Stop on a different grid.
"""
from search import *
from discs import cc,geometry,angles,compare
from edges import locate,anchor
from scipy.ndimage import binary_dilation,label,find_objects
from collections import defaultdict
def plan_palette(pr,col,region):
    with Image.open(one(pr+'*.png')) as src:
        im=np.array(src.crop(region).convert('RGB'))
    mask=np.all(im==np.array(col,np.uint8),axis=-1)
    blocks=find_objects(label(binary_dilation(mask,iterations=4))[0])
    result=[]
    for y,x in blocks:
        w=x.stop-x.start-8;h=y.stop-y.start-8
        if w>37 and h>37:
            result.append([region[0]+(x.start+x.stop-1)/2,region[1]+(y.start+y.stop-1)/2,w,h])
    return result
def scanned_region():
    im=read('A-102');x,y,r,b=geometry(im)
    # Convert a two-dimensional printed extent to 600 mm tile increments.
    density=200/(25.4*75)
    width=round((r-x)/density/600)*600
    height=round((b-y)/density/600)*600
    assert abs((r-x)-width*density)<6 and abs((b-y)-height*density)<6
    columns=plan_palette('A-102',(181,185,191),(x,y,r,b))
    def axes(pos):
        return sorted({round(((b-c[1]) if pos else (c[0]-x))/density/100)*100 for c in columns})
    xs,ys=axes(0),axes(1)
    assert len(xs)*len(ys)==len(columns)>1
    area=im[y:b,x:r]
    col=groups(np.flatnonzero((area<95).sum(axis=0)>.22*(b-y)))
    rails=[q for q in col if len(q)>20]
    assert len(rails)==1
    rated=round(np.mean(rails[0])/density/100)*100
    # The entry hatch starts where a second family of stipple marks fills the west strip.
    vest=area[:,35:int(rated*density)-32]
    steps=np.flatnonzero(np.convolve((vest<85).mean(axis=1),np.ones(45)/45,'same')>.062)
    start=next(v[0] for v in groups(steps) if len(v)>150)
    apron=groups(np.flatnonzero((area[-160:-156,:]<90).max(axis=0)>0))
    apron_ranges=[(round(z[0]/density/100)*100,round(z[-1]/density/100)*100) for z in apron if len(z)>100]
    # Detect edges along the top of the hatch by looking for the long narrow outlines.
    top=groups(np.flatnonzero((area[-240:-55,:]<80).sum(axis=1)>750))[0]
    apron_depth=round((240-top[0])/density/100)*100
    return dict(width=width,height=height,xs=xs,ys=ys,rated=rated,vestibule=round((b-y-start)/density/100)*100,
                aprons=apron_ranges,apron_depth=apron_depth,bounds=[x,y,r,b])
def equipment(g):
    im=read('A-101')
    # Outer dimensions taken from the full-width outline, excluding the detail at right.
    u=im[680:2550,830:3220]
    rows=groups(np.flatnonzero((u<95).sum(axis=1)>1900))
    assert len(rows)>=2
    lo,hi=[round(z.mean()+680) for z in [rows[0],next(t for t in rows if t[0]-rows[0][0]>g["height"]*.065)]]
    s=200/2540
    assert abs((hi-lo)/s-round((hi-lo)/s/600)*600)<55
    ends=np.flatnonzero((im[lo-1:lo+2,830:3220]<120).max(0))
    left=830+next(z[0] for z in groups(ends) if len(z)>1800)
    output={}
    for k,color in [('cooling',(207,227,220)),('power',(246,221,196))]:
        blocks=plan_palette('A-101',color,(int(left),lo,int(left+g['width']*s+3),hi+5))
        assert blocks
        output[k]=[[round((a-left)/s),round((hi-b)/s)] for a,b,w,h in blocks]
    return output
def detail(pr,u,v,q,g):
    # Read the internal vertical wall pairs. Shorter east views have their origin at the east face.
    first=int(pr[-1]);lower=v>2050
    if first==1:
        left=True;offset=int((u-300)//1200);i=offset+3*lower
    elif first==2:
        left=not lower and u<1550
        i=6 if left else (0 if not lower else 1+int(u>2360))
        offset=0
    else:
        left=False;i=3+int(u>2360)+2*lower;offset=0
    j0,j1=(2210,3760) if lower else (165,1710)
    yl=q[j0:j1,:]
    origin=500+1200*offset if left else (3215 if first==2 and not lower else 2015+2100*int(u>2360))
    # Snap to a wall actually present on the relevant panel.
    a=origin-32;h=(yl[:,a:origin+32]<70).sum(0)
    rails=groups(np.flatnonzero(h>500));assert rails
    x0=a+np.mean(max(rails,key=len))
    scale=200/(25.4*20)
    x=(u-x0)/scale if left else g['width']-(x0-u)/scale
    # Seven equal windows, covering the measured height plus a half tile at each end.
    y=(1541+2050*lower-v)/scale+i*(g['height']+600)/7
    # Independently compare to the printed tile course rule at 5-tile intervals.
    j=round(y/3000)
    check=round(v+(y-3000*j)*scale)
    assert -.5<x<g['width']+1 and -1<y<g['height']+1
    return round(x),round(y),('entry' if left else 'gallery')+'-'+str(i+1),int(check)
def corner(pr,im):
    x,y=[locate(im,i) for i in [0,1]]
    a=anchor(im,0,x);b=anchor(im,1,y)
    return x,y,a,b
def rim_mark(q,x,y,lib):
    # Near walls, compare the inside of the printed glyph without the wall line below it.
    tile=np.clip((180.-q[y-21:y+22,x-21:x+22].astype(np.float32))/163,0,1)
    windows=np.lib.stride_tricks.sliding_window_view(tile,(27,35)).reshape(-1,945)
    p=lib['R1'][9:-9,5:-5].ravel()
    sim=(windows@p)/(np.linalg.norm(p)*np.maximum(np.linalg.norm(windows,axis=1),1))
    j,i=divmod(int(sim.argmax()),9)
    return x+i-4,y+j-8,float(sim.max())
def classify(g,k,x,y,table):
    desc,height,mount,wire,color,branch,_=table[k]
    if branch=='EMERGENCY':return 'EMERGENCY'
    if 'ISOLATED GROUND' in desc:return 'IG'
    if 'ACCESS FLOOR' in mount:return 'ACCESS-FLOOR'
    if 'CEILING' in mount or 'DUCT' in mount:return 'CEILING'
    if (x<=g['rated'] and y<=g['vestibule']) or (y<=g['apron_depth'] and any(a<=x<=b for a,b in g['aprons'])):return 'DAMP'
    return min([(x,'DRY-STUD'),(g['width']-x,'DRY-STUD'),(abs(x-g['rated']),'RATED-2HR'),(y,'DRY-MASONRY'),(g['height']-y,'DRY-MASONRY')])[1]
def bay(g,x,y):
    return 'ABCDEFGHJKLMNPQRSTUVWXYZ'[sum(x>u for u in g['xs'])]+str(1+sum(y>v for v in g['ys']))

"""Read gridded coordination sheets using their own tiles, screened fills and section keys.

The drawing family uses a 600 mm datum, alternating front bays, 600/800 mm modules,
1200/1070 mm depths and a common set of plant symbols. No routing solution is stored here.
"""
import io, math, json
from statistics import median
from collections import Counter
import numpy as np
from PIL import Image
from section_gate import classify,spans

def raster(data):
    with Image.open(io.BytesIO(data)) as im:
        if im.size!=(1600,1100) or im.format!='PNG':raise ValueError('unsupported plot')
        return np.asarray(im.convert('RGB'),dtype=np.int16)

def parts(mask,bridge=1,n=1):
    return [a for a in spans(np.flatnonzero(mask),bridge) if len(a)>=n]
def match(a,col):
    return np.all(a==col,2)
def snap(a,h):
    return int(round(float(a)/h))*h
def mid(g):return float(g[0]+g[-1])/2

class Plan:
    def __init__(self,a):
        self.rgb=a
        search=np.zeros(a.shape[:2],bool)
        search[130:800,220:1020]=True
        rule=search&(np.max(a,2)<70)
        x=[mid(g) for g in parts(rule.sum(0)>120)]
        y=[mid(g) for g in parts(rule.sum(1)>120)]
        if len(x)!=len(y) or len(x) not in (2,3):raise ValueError('outline')
        self.x0,self.y0=x[0],y[-1]
        grid=match(a,[216,220,225])&search
        dx=np.array([mid(g) for g in parts(grid.sum(0)>74)])
        ix=np.rint((dx-x[0])/np.mean(np.diff(dx)[np.abs(np.diff(dx)-np.median(np.diff(dx)))<1.4]))
        step=np.polyfit(ix,dx,1)[0]
        if not 14<step<17:raise ValueError('scale')
        self.w=snap((x[-1]-x[0])/step,1)*600
        self.h=snap((y[-1]-y[0])/step,1)*600
        self.unit=(x[-1]-x[0])/self.w
        self.area=search
        self.notch=[self.w,self.h] if len(x)==2 else [snap(self.x(x[1]),600),snap(self.y(y[1]),600)]
        self.col=match(a,[92,100,114])&search
        self.axes=[mid(g) for g in parts(self.col.sum(0)>7,1,8)]
        self.columns=[]
        for ys in parts(self.col.sum(1)>4,1,8):
            for xs in parts(self.col[ys].sum(0)>5,1,7):
                self.columns.append([snap(self.x(mid(xs)),150),snap(self.y(mid(ys)),150)])
        if not self.columns:raise ValueError('columns')
    def x(self,v):return float(v-self.x0)/self.unit
    def y(self,v):return float(self.y0-v)/self.unit
    def px(self,v):return round(self.x0+float(v)*self.unit)
    def plant(self,col):
        mask=match(self.rgb,col)&self.area
        out=[]
        for ys in parts(mask.sum(1)>2,3,9):
            for xs in parts(mask[ys].sum(0)>1,3,8):
                out.append((self.x(mid(xs)),self.y(mid(ys))))
        return sorted(out,key=lambda r:r[1])
    def entry(self):
        r,g,b=self.rgb.transpose(2,0,1)
        y,x=np.where(self.area&(r>235)&(g>222)&(b<195))
        if len(y)<35 or abs(np.median(x)-self.x0)>4:raise ValueError('entry symbol')
        return self.y(np.median(y))
    def rows(self):
        m=match(self.rgb,[245,247,249])&self.area
        rows=[]
        for ys in parts(m.sum(1)>100,4,18)[::-1]:
            v=np.median(self.rgb[ys,:,0],0)
            edges=[]
            for group in parts(v<196):
                c=mid(group)
                if not self.x0+1<c<self.px(self.w):continue
                if min(abs(axis-c) for axis in self.axes)<1.6 and v[group].min()>=167:continue
                edges.append(snap(self.x(c),200))
            racks=[]
            for left,right in zip(edges,edges[1:]):
                if right-left not in (600,800):continue
                if m[ys,self.px(left)+2:self.px(right)-1].mean()>.28:
                    racks.append([left,right-left])
            if len(racks)<3:raise ValueError('short row')
            dep=min([1070,1200],key=lambda d:abs(d-(ys[-1]-ys[0]+4)/self.unit))
            # Anchor to the standard aisle and cabinet dimension chains.
            estimate=self.y(mid(ys))
            if rows:
                prev=rows[-1]
                dy=estimate-prev['y']
                pitch=min([2400,3000],key=lambda k:abs(dy-(k+(dep-prev['depth'])/2)))
                yy=int(prev['y']+pitch+(dep-prev['depth'])/2)
            else:yy=snap(estimate,600)
            if abs(yy-estimate)>55:raise ValueError(('row datum',estimate,dep,yy))
            rows.append(dict(y=yy,depth=dep,racks=racks))
        return rows
    def heads(self):
        r,g,b=self.rgb.transpose(2,0,1)
        red=(r>g+50)&(g<175)&self.area
        active=set(map(tuple,np.argwhere(red).tolist()))
        ceiling=[];low=[]
        while active:
            initial=active.pop()
            pts=[initial]
            for y,x in pts:
                for j in range(y-1,y+2):
                    for k in range(x-1,x+2):
                        if (j,k) in active:
                            active.remove((j,k));pts.append((j,k))
            if len(pts)<16:continue
            yy,xx=zip(*pts)
            y=(min(yy)+max(yy))*.5;x=(min(xx)+max(xx))*.5
            if max(xx)-min(xx)>14 or max(yy)-min(yy)>14:
                cores=[(j,k) for j,k in pts if red[j-2:j+3,k-2:k+3].all()]
                if not cores: raise ValueError('ambiguous touching symbols')
                cy,cx=np.mean(cores,axis=0)
                low.append((self.x(cx),self.y(cy)))
                yy,xx=zip(*[(j,k) for j,k in pts if (j-cy)**2+(k-cx)**2>25])
                if max(xx)-min(xx)>11 or max(yy)-min(yy)>11: raise ValueError('inseparable symbols')
            core=red[round(y)-2:round(y)+3,round(x)-2:round(x)+3]
            (low if core.mean()>.86 else ceiling).append((self.x(x),self.y(y)))
        pitch=snap(median(np.diff(sorted(x for x,y in ceiling if y<min(t for _,t in ceiling)+70))),100)
        if pitch<=0:raise ValueError('pitch')
        def nearest(x):
            p=pitch/2+snap(x-pitch/2,pitch)
            return int(p) if abs(x-p)<43 else snap(x,50)
        return sorted([nearest(x),nearest(y)] for x,y in ceiling),sorted(low)

def section(a):
    # The section is drawn at the same scale horizontally and vertically.
    bars=parts((a[120:700,475:790].max(2)<190).sum(1)>248,2,2)
    if len(bars)!=3:raise ValueError('section markings')
    top,ff,slab=bars
    # Cabinet silhouette has a uniform finish. Use the specified 2000 mm cabinet height.
    cabinet=match(a,[223,229,238])
    ys=parts(cabinet[120:625,590:790].sum(1)>35,3,80)
    if len(ys)!=1:raise ValueError('cabinet profile')
    scale=2000/(ff[0]-ys[0][0]+1.8)
    soffit=snap((ff[0]-top[-1])*scale,50)
    well=snap((slab[0]-ff[0])*scale,100)
    return soffit,well

def read_sheets(sheets):
    plans={n:Plan(raster(sheets[n])) for n in ('F-101','M-101','E-101')}
    fire,mec,ele=plans.values()
    if any((p.w,p.h,p.columns,p.notch)!=(fire.w,fire.h,fire.columns,fire.notch) for p in [mec,ele]):raise ValueError('plan mismatch')
    rows=fire.rows()
    power=ele.plant([246,221,196])
    if len(power)!=len(rows):raise ValueError('panel schedule mismatch')
    for idx,(row,(x,y)) in enumerate(zip(rows,power)):
        row['name']=chr(65+idx)
        row['front']=1 if y>row['y'] else -1
        row['pdu']=[snap(x-381,200),row['y']+row['front']*(row['depth']-813)*.5]
        row['coolers']=[]
    perimeter=[]
    for xx,yy in mec.plant([207,227,220]):
        row=min(rows,key=lambda r:abs(r['y']-yy))
        if yy<1000:
            perimeter.append([snap(xx-600,600),450])
        elif abs(yy-row['y'])<60:
            row['coolers'].append(snap(xx-300,200))
        else:raise ValueError('unplaced cooler')
    for row in rows:
        row['coolers'].sort()
        row['span']=[min(x for x,w in row['racks']),max(x+w for x,w in row['racks'])]
        if any(x<0 or x+w>fire.w for x,w in row['racks']):raise ValueError('outside')
    high,low=fire.heads()
    entry=median([ele.entry(),mec.entry()])
    if abs(ele.entry()-mec.entry())>55:raise ValueError('split service ingress')
    # Candidate datum is an aisle center or the center of the outer service aisle.
    possible=[r['y']+r['depth']/2+a for r in rows for a in [600,900]]
    yy=int(min(possible,key=lambda v:abs(v-entry)))
    if abs(entry-yy)>55:raise ValueError('entry off module')
    top,space=section(raster(sheets['A-301']))
    access=classify(raster(sheets['A-602']))
    if access['has_overhead_band']!=(top-25.4-460>2600):raise ValueError('section disagreement')
    stripe=[]
    for a,b in zip(rows,rows[1:]):
        if a['front']<0 or b['front']>0:continue
        y1=a['y']+a['depth']/2;y2=b['y']-b['depth']/2
        center=(y1+y2)/2
        line=sorted(x for x,y in low if abs(y-center)<60)
        if not line:raise ValueError('no in-aisle deflectors')
        stripe.append(dict(label=a['name']+b['name'],center=center,clear=y2-y1,heads=[snap(x,10) for x in line]))
    if sum(len(x['heads']) for x in stripe)!=len(low):raise ValueError('unassigned deflectors')
    return dict(w=fire.w,h=fire.h,notch=fire.notch,soffit=top,plenum=space,entry=yy,rows=rows,perimeter=perimeter,
                columns=fire.columns,heads=high,aisles=stripe,overhead=access['has_overhead_band'])


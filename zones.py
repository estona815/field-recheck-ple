"""Search a bounded set of spatial assignments. Use the governing demand in every intersected cell."""
from selection import *
from measure_roof import split
from collections import Counter
def demand_map(p,d):
    W,H=p['width'],p['height'];dx,dy=p['pitch'];b=d['basis'];a=b['A_ZONE_FT']
    X,Y=np.meshgrid(np.arange(0,W,dx),np.arange(0,H,dy))
    w=np.minimum(X,W-X-dx);h=np.minimum(Y,H-Y-dy)
    u=np.where((w<a)&(h<a),0,np.where(np.minimum(w,h)<a,1,np.where(np.minimum(w,h)<2*a,2,3)))
    data,peaks=drifts(p,d)
    maps={k:np.zeros_like(X) for k in peaks}
    for (name,face),(high,at,to) in data.items():
        if not high:continue
        if name=='PARAPET':
            x,y,r,t=0,0,W,H;key='S03'
        else:
            x,y,r,t,_=d['obstacles'][name]
            key='S02' if 'PH-' in name else 'S04'
        if face in ['W','E']:edge,step,span=X,dx,(Y<t)&(Y+dy>y)
        else:edge,step,span=Y,dy,(X<r)&(X+dx>x)
        # The nearest point in the overlap carries the worst triangular pressure.
        dist=np.maximum(0,edge-at if to>at else at-edge-step)
        active=span & (edge+step>min(at,to)) & (edge<max(at,to))
        maps[key]=np.maximum(maps[key],np.where(active,high*np.clip(1-dist/abs(to-at),0,1),0))
    return maps,np.take(d['net_gc'],u)*b['QH_PSF'],data
def demands(maps,gc,index,model,p,d):
    peaks={key:float(field[index].max()) for key,field in maps.items()}
    g=gravity_check(p,d,peaks,model)
    g['up']=float(gc[index].max())-.9*(model['wt']+d['roofing'])
    g['ratios']['uplift']=g['up']/model['uplift']
    return g
def optimize(p,d):
    """Search edge bands with one gage, avoiding sheet breaks at attachment changes."""
    solve=assemble(p,d)
    maps,gc,_=demand_map(p,d)
    dx,dy=p['pitch'];width,height=p['width'],p['height']
    X,Y=np.meshgrid(np.arange(0,width,dx),np.arange(0,height,dy))
    px,py=np.array(solve.segments).T
    depth=solve.panel_depth
    a=d['basis']['A_ZONE_FT']
    cx=dx*math.ceil(a/dx);cy=dy*math.ceil(a/dy)
    assert dx<=cx<width/2 and dy<=cy<height/2
    fees=d['fees']
    active=np.ones_like(X,dtype=bool)
    for x,y,r,t in p['openings']:
        active &= ~((X<r)&(X+dx>x)&(Y<t)&(Y+dy>y))
    assert active.sum()*dx*dy==p['net_sf']
    options=[]
    # Corner pressures control screw density. At the braced walls, also test
    # a longer end band up to the far column of the first frame.
    def shapes():
        yield np.zeros_like(active)
        lengths=sorted({cx,depth,*(frame[3] for frame in d['frames'] if frame[0]=='X' and frame[1]==0 and frame[3]<=width/2)})
        heights=sorted({cy,depth})
        for x in lengths:
            for y in heights:
                corners=((X<x)|(X+dx>width-x))
                for h in sorted({cy,depth,*(height-r[1] for r in p['rectangles'] if r[3]==height)}):
                    for north in (True,False):
                        cap=(Y+dy>height-h) if north else (Y<h)
                        ends=(Y<y) if north else (Y+dy>height-y)
                        yield cap|(ends&corners)
        # Make the last full-width row beside a large opening an optional
        # transfer strip. This can stiffen the load path without an extra gage.
        for edge in sorted({math.ceil(o[3]/dy)*dy for o in p['openings']}):
            top=math.ceil(edge/depth)*depth
            if edge>=top:continue
            for x in lengths:
                for h in {cy,depth,*(height-r[1] for r in p['rectangles'] if r[3]==height)}:
                    south=((X<x)|(X+dx>width-x))&(Y<depth)
                    north=Y+dy>height-h
                    strip=(Y>=edge)&(Y<top)
                    for keep in (False,True):
                        mask=south|north|strip
                        if keep:
                            for left,bottom,right,end in p['openings']:
                                if math.ceil(end/dy)*dy==edge:mask=mask|((X>=right)&(Y>=bottom)&(Y<edge))
                        yield mask
    masks=set()
    for heavy in shapes():
        key=(active&heavy).tobytes()
        if key in masks:continue
        masks.add(key)
        tiles=[active&~heavy,active&heavy] if heavy.any() else [active]
        if not all(q.any() for q in tiles):continue
        rects=[];ids=[]
        for j,mask in enumerate(tiles):
            blocks=min(split(mask),[(b,a,d0,c)for a,b,c,d0 in split(mask.T)],key=len)
            for x,y,r,t in blocks:
                rects.append([x*dx,y*dy,r*dx,t*dy]);ids.append(j)
        if len(rects)>14:continue
        frac=[]
        for j in range(len(tiles)):
            frac.append(sum(((px>=x)&(px<r))*np.maximum(0,np.minimum(t,py+depth)-np.maximum(y,py))/depth
                            for k,(x,y,r,t) in zip(ids,rects)if k==j))
        assert np.allclose(np.sum(frac,axis=0),1)
        legal=[]
        for mask in tiles:
            rows=[]
            for m in d['profiles']:
                r=demands(maps,gc,mask,m,p,d)['ratios']
                if max(r.values())<=1:rows.append((m,max(r.values())))
            legal.append(rows)
        for values in itertools.product(*legal):
            group=[m for m,_ in values]
            if len(group)==2 and (group[0]['gage']!=group[1]['gage'] or group[0]['G']>=group[1]['G']):continue
            cost=sum(m['usd']*q.sum()/active.sum() for m,q in zip(group,tiles))
            cost+=(len(group)-1)*(fees['zone']+fees['pattern'])+(len(rects)-len(p['rectangles']))*fees['rectangle']
            options.append((round(float(cost),2),rects,ids,group,np.asarray(frac),max(r for m,r in values)))
    pool=[];attempts=0
    for amount,rects,ids,group,frac,vertical in sorted(options,key=lambda a:a[0]):
        if pool and amount>pool[0]['cost']*1.01:break
        attempts+=1
        stiffness=1/(frac.T@np.array([1/m['G'] for m in group]))
        cases,_,loads=solve(stiffness,details=True)
        ratios=check_schedule(cases,d)
        ratios['vertical']=vertical
        ratios['story']=max(t['drift_max'] for c in cases.values() for t in c['pairs'])/(12*d['site_height']*d['drift_limit'])
        ratios['collector_both']=max(cases[k]['collector'] for k in ('S07','S08'))*d['omega']/d['splices'][1]
        peak=np.max(list(loads.values()),axis=0)
        ratios['shear']=max(float(peak[f>0].max())/m['shear'] for f,m in zip(frac,group))
        if max(ratios.values())>1:continue
        pool.append(dict(ratios=ratios,cost=amount,penalty=0.,profiles=group,regions=rects,ids=ids,cases=cases))
    if not pool:raise ValueError('No schedule cleared the bounded edge study')
    best=pool[0]
    alt=min(pool,key=lambda q:(max(q['ratios'].values()),q['cost']))
    if alt is not best:best['alternative']=alt
    best.update(attempts=attempts,feasible=len(pool))
    return best

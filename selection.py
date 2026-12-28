"""Check uniform schedules, then try two distinct attachment details within the selected gauge."""
import math,itertools
import numpy as np
from diaphragm import assemble
def drift(face_pos,sign,wind_fetch,lee_fetch,above,basis):
    # Envelope windward and leeward peaks. Choose longer footprint for equal peaks.
    snow=basis['PG_PSF'];density=basis['GAMMA_PCF']
    hc=above-basis['PF_PSF']/density
    if hc<=0 or (lee_fetch is not None and hc<=2):return [0.,face_pos,face_pos]
    def shape(length,factor):
        hd=factor*max(0.,.43*max(length,20.)**(1/3)*(snow+10.)**.25-1.5)
        return min(hd,hc)*density,4*hd if hd<=hc else min(4*hd*hd/hc,8*hc)
    all_shapes=[shape(wind_fetch,.75)]
    if lee_fetch is not None:all_shapes.append(shape(lee_fetch,1.))
    pressure,width=max(all_shapes)
    return [pressure,face_pos,face_pos+sign*width]
def drifts(plan,src):
    W,H=plan['width'],plan['height']
    basis=src['basis'];data={};peaks=dict(S02=0.,S03=0.,S04=0.)
    for name,(x,y,e,n,h) in src['obstacles'].items():
        for face,args in [('W',(x,-1,x,e-x)),('E',(e,1,W-e,e-x)),('S',(y,-1,y,n-y)),('N',(n,1,H-n,n-y))]:
            row=drift(*args,h,basis);data[name,face]=row
            key='S02' if 'PH-' in name else 'S04'
            peaks[key]=max(peaks[key],row[0])
    for face,args in [('W',(0,1,W)),('E',(W,-1,W)),('N',(H,-1,H)),('S',(0,1,H))]:
        row=drift(*args,None,src['parapet'],basis)
        data['PARAPET',face]=row;peaks['S03']=max(peaks['S03'],row[0])
    return data,peaks
def gravity_check(plan,src,peaks,material):
    b=src['basis'];dx=plan['pitch'][0];L=dx*12
    dead=src['collateral']+material['wt']
    snow={k:v+b['PF_PSF'] for k,v in peaks.items()}
    env={**snow,'S01':b['LR_PSF']}
    worst=max(env,key=env.get);imposed=env[worst];total=dead+imposed
    delta=.0069*(imposed/12)*L**4/(src['deckE']*1000*material['I'])
    uplift=b['QH_PSF']*max(src['net_gc'])-.9*(material['wt']+src['roofing'])
    return dict(governs=worst,loads={k:v+dead for k,v in env.items()},total=total,delta=delta,up=uplift,
        ratios={'gravity':total/material['gravity'],'uplift':uplift/material['uplift'],
                'deflection':delta/(L/src['deflection']),'end':.4*total*dx/material['bearing']})
def check_schedule(metrics,src):
    c,l=src['splices']
    return dict(inplane=max(v['deflection'] for v in metrics.values())/src['inplane_limit'],
                chord=max(v['chord'] for v in metrics.values())/c,
                collector=max(v['collector'] for v in metrics.values())/l)
def search(plan,src,include_mixed=True):
    solve=assemble(plan,src)
    snow,peaks=drifts(plan,src)
    uniform=[];mixed=[];baseline={}
    for m in src['profiles']:
        local=gravity_check(plan,src,peaks,m)
        cases=solve(m['G'])
        ratios={**local['ratios'],**check_schedule(cases,src),'shear':max(r['shear'] for r in cases.values())/m['shear']}
        info=dict(ratios=ratios,penalty=sum(max(0,v-1.) for v in ratios.values()),cost=m['usd'],profiles=[m],regions=plan['rectangles'],ids=[0]*len(plan['rectangles']))
        uniform.append(info)
    rank=lambda a:(round(a['penalty'],8),a['cost'])
    uniform.sort(key=rank)
    # Use only profiles passing the full gravity and wind envelope, even in internal subregions.
    legal=[r['profiles'][0] for r in uniform if all(r['ratios'][k]<=1 for k in ['gravity','uplift','deflection','end'])]
    depth=solve.panel_depth
    span=plan['pitch'][0];X,Y=np.array(solve.segments).T
    def evaluate(m,n,axis,bound,alternate=False):
        regions=[];ids=[];area=0.
        for rect in plan['rectangles']:
            if rect[axis]<bound<rect[axis+2]:
                left=list(rect);right=list(rect);left[axis+2]=right[axis]=bound
                parts=[left,right]
            else:parts=[rect]
            for part in parts:
                idx=int(part[axis]>=bound)
                if idx==0:area+=(part[2]-part[0])*(part[3]-part[1])
                regions.append(part);ids.append(idx)
        if len(ids)>14 or len(set(ids))!=2:return
        fraction=(np.clip((bound-X)/span,0,1) if axis==0 else np.clip((bound-Y)/depth,0,1))
        eff=1/(fraction/m['G']+(1-fraction)/n['G'])
        case,_,dem=solve(eff,details=True)
        peaks0=np.max(list(dem.values()),axis=0)
        ratios=check_schedule(case,src)
        ratios['shear']=max(float(peaks0[fraction>0].max())/m['shear'],float(peaks0[fraction<1].max())/n['shear'])
        duty=area/plan['net_sf']
        # Single-gage pricing, shared setup. Additional charges are read from the cost plan.
        fees=src['fees']
        cost=m['usd']*duty+n['usd']*(1-duty)+fees['zone']+fees['pattern']+fees['rectangle']*(len(regions)-len(plan['rectangles']))
        mixed.append(dict(ratios=ratios,penalty=sum(max(0,v-1.) for v in ratios.values()),cost=round(cost,2),
            profiles=[m,n],regions=regions,ids=ids,split=(axis,bound)))
    if include_mixed:
        for m,n in itertools.permutations(legal,2):
            if m['gage']!=n['gage']:continue
            for axis,bounds in [(0,np.arange(depth,plan['width'],depth)),(1,np.arange(depth,plan['height'],depth))]:
                for s in bounds:evaluate(m,n,axis,float(s))
    mixed.sort(key=rank)
    chosen=min(uniform+mixed,key=rank)
    return chosen,uniform,mixed

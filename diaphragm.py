"""Small-displacement panel model. Forces in kip, lengths and translations in inches, shear flows in plf."""
import math
import numpy as np
from scipy.sparse import coo_matrix,eye,diags
from scipy.sparse.linalg import splu

def assemble(plan,src,*,trim=None,mode='issued'):
    cross=[];trial=[]
    if trim:
        from opening_path import axial as opening_bars
        member,headers=opening_bars(trim,mode,plan['pitch'][0])
    else:assert mode=='issued'

    basis=src['basis']; W,H=plan['width'],plan['height']
    dx,sy=plan['pitch'];dy=H/(len(plan['framing']['S-GIRDER'])-1)
    nx,ny=int(W/dx)+1,int(H/dy)+1
    assert math.isclose(dx*(nx-1),W) and math.isclose(dy*(ny-1),H)
    N=2*nx*ny
    X,Y=np.meshgrid(np.linspace(0,W,nx),np.linspace(0,H,ny))
    coords=np.column_stack([X.ravel(),Y.ravel()])
    a=np.ones((ny,nx));a[:,[0,-1]]*=.5;a[[0,-1],:]*=.5
    def dof(x,y,axis):
        k=round(x/dx)+nx*round(y/dy)
        assert np.allclose(coords[k],[x,y])
        return k*2+axis
    indices=[];axial=[];panels=[];segments=[]
    def unit_line(k,axis,ea,length):
        i,j=k*2+axis,(k+[1,nx][axis])*2+axis
        indices.extend([(i,i,ea/length),(j,j,ea/length),(i,j,-ea/length),(j,i,-ea/length)])
        return i,j,ea/length
    joist,girder,edge=src['EA']
    for k,(x,y) in enumerate(coords):
        if x<W:
            perim=y in (0,H)
            i,j,ea=unit_line(k,0,girder+(edge if perim else 0.),dx*12)
            if perim:axial.append((i,j,ea,0,x,x+dx,y))
        if y<H:
            perim=x in (0,W)
            EAj,tag=member(x,y,joist) if trim else (joist,None)
            i,j,ea=unit_line(k,1,EAj+(edge if perim else 0.),dy*12)
            if tag:cross.append((tag,i,j,ea))
            if perim:axial.append((i,j,ea,1,y,y+dy,x))
        if x>=W or y>=H:continue
        # One open strip breaks the series load path through this bay.
        if any(x<c and x+dx>a0 and y<d and y+dy>b0 for a0,b0,c,d in plan['openings']):continue
        # gamma_xy = du/dy + dv/dx at the cell centre. Linear fields integrate exactly.
        u=1/(24*dy);v=1/(24*dx)
        B=[-u,-v,-u,v,u,-v,u,v]
        p=[2*(k+r)+t for r in [0,1,nx,nx+1] for t in [0,1]]
        panels.append((p,B));segments.append((x,y))
    if trim:
        for weights,stiff,tag in headers:
            row=[(dof(x,y,0),r)for x,y,r in weights if r]
            indices.extend((i,j,r*s*stiff)for i,r in row for j,s in row)
            trial.append((tag,row,stiff))
    Kb=[];frames=[]
    for direction,line,start,end,stiff in src['frames']:
        axis='XY'.index(direction)
        frames.append((axis,line,start,end))
        for pos in (start,end):
            i=dof(*( (pos,line) if axis==0 else (line,pos) ),axis)
            indices.append((i,i,stiff/2));Kb.append((axis,i,stiff/2))
    def sparse(triples,shape):
        i,j,q=zip(*triples)
        return coo_matrix((q,(i,j)),shape=shape).tocsc()
    K=sparse(indices,(N,N))
    B=sparse([(n,i,x) for n,(p,b) in enumerate(panels) for i,x in zip(p,b)],(len(panels),N))
    assert max(abs(B@coords.ravel()))<1.e-10
    Bs=(B.T@B)*(dx*dy*144)
    forces=[];labels=[]
    for axis in [0,1]:
        normal=coords[:,1-axis];span=[H,W][axis]
        for is_wind in [True,False]:
            magnitude=[basis['WIND_X_KIP'],basis['WIND_Y_KIP']][axis] if is_wind else basis['FPX_KIP']
            weights=a.ravel().copy()
            if is_wind:weights[(coords[:,axis]!=0)&(coords[:,axis]!=[W,H][axis])]=0
            weights/=weights.sum()
            arm=(normal-span/2)/span
            # Add a force-neutral linearly distributed loading for the specified couple.
            for scale,ecc in ([(1,0),(.75,-.15),(.75,.15)] if is_wind else [(1,-.05),(1,.05)]):
                F=np.zeros(N)
                F[axis::2]=magnitude*scale*weights*(1+ecc*arm/(weights@(arm**2)))
                assert math.isclose(F.sum(),magnitude*scale) and abs(arm@F[axis::2]-magnitude*scale*ecc)<1.e-7
                forces.append(F);labels.append((axis,is_wind,ecc))
    F=np.array(forces).T
    cols=[]
    for i,j,ea,dir_,u,v,line in axial:
        # A full brace bay on either side of the frame, measured along its wall.
        is_col=any(dir_==ax and line==wall and u<end+(end-start) and v>start-(end-start)
                   for ax,wall,start,end in frames)
        cols.append(is_col)
    def solve(stiffness,stab=1.e-7,details=False,audit=None):
        if np.isscalar(stiffness):
            stiffness=np.full(len(panels),float(stiffness))
        assert stiffness.shape==(len(panels),) and np.all(stiffness>0)
        M=K+(B.T@diags(stiffness)@B)*(dx*dy*144)+eye(N,format='csc')*stab
        U=splu(M).solve(F)
        assert np.max(abs(M@U-F))<1.e-6
        flow=abs(B@U)*stiffness[:,None]*12000
        axial_forces=abs(np.array([(U[i]-U[j])*ea for i,j,ea,*tail in axial]))
        if audit is not None:
            assert trim and stab>0
            from opening_path import equilibrium
            audit.update(equilibrium(trim,labels,F,U,stab,Kb,coords,cross,trial,segments,flow,dx,dy))
        cases={}; demand={};pairs={}
        for n,(axis,wind,ecc) in enumerate(labels):
            snap='S%02d'%((5 if wind else 7)+axis)
            ids=[i for i,(a,index,k) in enumerate(Kb) if a==axis]
            delta=np.array([U[Kb[i][1],n] for i in ids])
            reaction=sum(Kb[i][2]*U[Kb[i][1],n] for i in ids)
            ratio=abs(1-reaction/float(F[:,n].sum()))
            assert ratio<.02
            absolute=max(abs(U[axis::2,n]))
            # Diaphragm distortion excludes translation and rotation of the line between supports.
            span_coordinate=coords[:,1-axis]
            supp=span_coordinate[[Kb[i][1]//2 for i in ids]]
            endpoints=[np.mean(delta[supp==at]) for at in [0.,span_coordinate.max()]]
            reference=np.interp(span_coordinate,[0.,span_coordinate.max()],endpoints)
            peak=max(abs(U[axis::2,n]-reference))
            drift=float(np.mean(abs(delta)))
            chord=max(axial_forces[i,n] for i,a0 in enumerate(axial) if a0[3]!=axis)
            collector=max(axial_forces[i,n] for i,a0 in enumerate(axial) if cols[i] and a0[3]==axis)
            # Compare the relative motion with drift from this exact load vector.
            pairs.setdefault(snap,[]).append(dict(ecc=float(ecc),dd=float(peak),drift=drift,
                drift_max=float(max(abs(delta))),absolute=float(absolute),
                reaction_kip=float(reaction),applied_kip=float(F[:,n].sum()),
                collector=float(collector),chord=float(chord),ratio=float(peak/(src['drift_factor']*drift))))
            results=np.array([max(flow[:,n]),peak,chord,collector,drift,ratio,absolute])
            cases[snap]=np.maximum(cases.get(snap,0),results)
            demand[snap]=np.maximum(demand.get(snap,0),flow[:,n])
        cases['S10']=cases['S07'].copy();cases['S10'][3]*=src['omega']
        pairs['S10']=[dict(item,collector=item['collector']*src['omega']) for item in pairs['S07']]
        summary={}
        for k,x in sorted(cases.items()):
            q,dd,c,l,avg,res,absolute=x.tolist()
            summary[k]=dict(shear=q,deflection=dd,chord=c,collector=l,drift=avg,reg_fraction=res,absolute=absolute,
                            pairs=pairs[k],classification='FLEXIBLE' if any(z['ratio']>1 for z in pairs[k]) else 'SEMI-RIGID')
        if details:return summary,segments,{k:v.tolist() for k,v in demand.items()}
        return summary
    solve.segments=segments
    solve.panel_depth=dy
    return solve

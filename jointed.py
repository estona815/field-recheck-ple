"""Jointed panel condensation in kip and inch, retaining unit-load recovery."""
from dataclasses import dataclass
import numpy as np
@dataclass
class WallResponse:
    stiffness:float
    joint:np.ndarray
    axial:np.ndarray
    equilibrium_moment:np.ndarray
    moment:np.ndarray
    shear:np.ndarray
    rotation:np.ndarray
    slip:np.ndarray
    def demand(self,width):
        return np.abs(self.moment)/(.8*np.asarray(width))+np.abs(self.axial)

def segment(width,height,thick,joint_k,fc=6000.,solid=1.,crack=.50):
    widths=np.asarray(width,float)
    assert widths.ndim==1 and len(widths)>0
    n=len(widths);h=float(height)
    joint=np.broadcast_to(np.asarray(joint_k,float),(n-1,))
    t=np.broadcast_to(np.asarray(thick,float),(n,))
    solid=np.broadcast_to(np.asarray(solid,float),(n,))
    assert h>0 and fc>0 and 0<crack<=1 and np.all(widths>0) and np.all(t>0)
    assert np.all(joint>=0) and np.all((solid>0)&(solid<=1))
    E=57*np.sqrt(fc);G=E/2.4
    a=t*widths
    EI=E*crack*solid*t*widths**3/12
    GA=G*solid*(5/6)*a
    m=1+2*n
    K=np.zeros((m,m));B=[]
    for i in range(n):
        flex=np.array([[h**3/(3*EI[i])+h/GA[i],h*h/(2*EI[i])],[h*h/(2*EI[i]),h/EI[i]]])
        normal=1+2*i
        K[normal,normal]=E*a[i]/h
        ix=np.array([0,normal+1]);bend=np.linalg.inv(flex)
        K[np.ix_(ix,ix)]+=bend
        B.append((ix,bend))
    C=np.zeros((n-1,m))
    for i in range(n-1):
        C[i,1+2*i:5+2*i]=[1,widths[i]/2,-1,widths[i+1]/2]
    K+=C.T@(joint[:,None]*C)
    # Unit common translation, no external action on internal coordinates.
    q=np.r_[1.,np.linalg.solve(K[1:,1:],-K[1:,0])]
    k=float(K[0]@q)
    assert k>0
    q/=k
    shear,tip=np.array([b@q[ix] for ix,b in B]).T
    slip=C@q;transfer=joint*slip
    axial=E*a/h*q[1::2]
    moment=h*shear+tip
    assert np.allclose(K@q,np.eye(m)[0],rtol=1e-7,atol=1e-7)
    assert abs(sum(axial))<1.e-7 and abs(sum(shear)-1)<1.e-7
    assert abs(sum(moment)+np.dot(transfer,(widths[:-1]+widths[1:])/2)-h)<1.e-6*h
    return WallResponse(k,transfer,axial,moment,h*shear-tip,shear,q[2::2],slip)

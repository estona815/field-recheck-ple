"""Small displacement in-plane quadrilateral model. Grid dimensions in ft.
Displacements in inch. Vector loads in kip. The constitutive coefficients
are force per inch of width and supports use kip per inch.
"""
import numpy as np
from scipy.sparse import coo_matrix,diags
from scipy.sparse.linalg import splu

def B(xi,eta,h):
    x=np.array([-1,1,1,-1],float)
    y=np.array([-1,-1,1,1],float)
    dx=x*(1+y*eta)/(2*h);dy=y*(1+x*xi)/(2*h)
    a=np.zeros((3,8))
    a[0,::2]=dx;a[1,1::2]=dy
    a[2,::2]=dy;a[2,1::2]=dx
    return a

class Mesh:
    def __init__(self,W,H,pitch,inside=lambda x,y:np.ones_like(x,dtype=bool)):
        nx,ny=int(round(W/pitch)),int(round(H/pitch))
        assert nx>0 and ny>0 and np.allclose([W,H],np.array([nx,ny])*pitch)
        y,x=np.indices((ny,nx))
        valid=inside((x+.5)*pitch,(y+.5)*pitch)
        idx=np.flatnonzero(valid.ravel())
        self.h=pitch
        c=np.stack((x.ravel()[idx],y.ravel()[idx]),axis=-1)
        self.centres=(c+.5)*pitch
        corners=c[:,None,:]+np.array([[0,0],[1,0],[1,1],[0,1]])
        nodes,mapping=np.unique(corners.reshape(-1,2),axis=0,return_inverse=True)
        self.nodes=nodes*pitch
        self.cells=mapping.reshape(-1,4)
        self.ix=(2*self.cells[:,:,None]+np.array([0,1])).reshape(-1,8)
        self.nd=2*len(nodes)
        self.Kbar=[];self.support=[]
        self.xy={tuple(r):i for i,r in enumerate(nodes)}
    def line(self,a,b):
        x,y=np.array(a);u,v=np.array(b)
        assert (u==x)!=(v==y)
        length=np.linalg.norm(np.array(a)-b)
        count=round(length/self.h)
        assert count>=1 and np.isclose(count*self.h,length)
        t=np.linspace(a,b,count+1)/self.h
        assert np.allclose(t,np.rint(t))
        idx=np.array([self.xy[tuple(r)] for r in np.rint(t).astype(int)])
        return idx,int(u==x)
    def bar(self,key,a,b,area):
        nodes,axis=self.line(a,b)
        assert area>0
        self.Kbar.append((key,2*nodes+axis,29000*area/(12*self.h)))
    def pier(self,key,point,axis,k,rule='even'):
        assert axis in (0,1) and k>0
        p=np.asarray(point)/self.h
        n=np.rint(p) if rule=='even' else np.floor(p+.5) if rule=='up' else np.ceil(p-.5)
        i=self.xy[tuple(n.astype(int))]
        self.support.append((key,2*i+axis,k))
    def segment(self,key,a,b,k):
        idx,axis=self.line(a,b)
        shares=np.ones(len(idx));shares[0]=shares[-1]=.5
        for n,w in zip(idx,shares/shares.sum()):self.support.append((key,2*n+axis,k*w))
    def loads(self,n=1):return np.zeros((self.nd,n))
    def pressure(self,q,a,b,values):
        # Exact for a continuous piecewise-linear load in kip/ft, breaks at nodes.
        nodes,axis=self.line(a,b);dof=2*nodes+1-axis
        v=np.broadcast_to(values,(len(nodes),q.shape[1]))
        q[dof[:-1]]+=(2*v[:-1]+v[1:])*(self.h/6)
        q[dof[1:]]+=(v[:-1]+2*v[1:])*(self.h/6)
    def factor(self,ax,ay,G,scale=1.):
        n=len(self.cells);h=self.h*12
        D=np.column_stack([np.broadcast_to(x,(n,)) for x in [ax,ay,G]])*scale
        assert np.all(D>0)
        kern=np.zeros((3,8,8))
        for x in [-1,1]:
            for y in [-1,1]:
                b=B(x/np.sqrt(3),y/np.sqrt(3),h)
                kern+=b[:,:,None]*b[:,None,:]*(h*h/4)
        values=D@kern.reshape(3,64)
        def make(ii,jj,v):
            return coo_matrix((v.ravel(),(ii.ravel(),jj.ravel())),shape=(self.nd,self.nd)).tocsc()
        K=make(np.repeat(self.ix,8,axis=1),np.tile(self.ix,(1,8)),values)
        springs=np.zeros(self.nd)
        for _,i,k in self.support:springs[i]+=k
        K+=diags(springs,format='csc')
        for _,l,k in self.Kbar:
            i,j=l[:-1],l[1:]
            K+=make(np.r_[i,j,i,j],np.r_[i,j,j,i],np.repeat([k,k,-k,-k],len(i)))
        self.K=K;self.solve=splu(K).solve
        self.shear=D[:,2,None]*B(0,0,h)[2]
    def response(self,p):
        assert p.ndim==2 and p.shape[0]==self.nd
        q=self.solve(p)
        reactions={}
        raw=np.zeros_like(p)
        for key,i,k in self.support:
            raw[i]+=k*q[i]
            reactions[key]=reactions.get(key,0)+k*q[i]
        bars={key:np.diff(q[line],axis=0)*k for key,line,k in self.Kbar}
        plf=np.einsum('ca,cak->ck',self.shear,q[self.ix])*12000
        r=p-raw
        x,y=self.nodes.T
        equilibrium=np.stack((r[::2].sum(0),r[1::2].sum(0),x@r[1::2]-y@r[::2]))
        return dict(displacement=q,bar=bars,reactions=reactions,plf=plf,equilibrium=equilibrium,
                    residual=np.max(np.abs(self.K@q-p),axis=0))

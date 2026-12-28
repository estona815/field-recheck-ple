"""Evaluate a screened LRFD alternative with the project's three force distributions.
This is a development estimate. A separate check of the connection and erection details is needed.
"""
from quake_inputs import *
from jointed import segment
from membrane import Mesh
def catalogue():
    txt=text('50*/BDS*pdf')
    d={k:(float(n)*.60,float(G)) for k,n,G in re.findall(r'(P\d+) 36/\d+ [^)]*\) (\d+) (\d+\.\d+)',txt)}
    assert len(d)==5
    # Preliminary LRFD gross-yield screens for L sections (fillets omitted) and W-shape gross area from weight.
    # Actual restraint, local buckling and connection areas need separate qualification.
    areas=dict(C1=(4+4-.375)*.375,C2=(6+4-.5)*.5,C3=31*144/490,C4=53*144/490)
    caps={k:a*(36 if k in ('C1','C2') else 50)*.9 for k,a in areas.items()}
    return d,areas,caps
def panel_groups(s):
    widths={};segments=s['segments']
    for face,parts in segments.items():
        original=[r[2] for r in s['tickets'] if r[1]==face]
        # Allocate the cast panels between the as-built openings, respecting the total count on each line.
        sizes=np.array([p['length'] for p in parts]);num=np.maximum(1,np.rint(sizes/10).astype(int))
        while sum(num)<len(original):num[np.argmax(sizes/num)]+=1
        while sum(num)>len(original):num[np.argmin(np.where(num>1,sizes/num,np.inf))]-=1
        for p,n in zip(parts,num):
            widths[p['id']]=np.repeat(12*p['length']/n,n)
    return widths
def model(s,design,erect):
    W,H=s['W'],s['H']
    cut=value(r'X = (\d+) ft',text('70*/ERC*pdf')) if erect else W
    def inside(x,y):
        good=x<cut
        for lo,hi in s['holes']:good&=~((x>lo[0])&(x<hi[0])&(y>lo[1])&(y<hi[1]))
        return good
    m=Mesh(W,H,10,inside);x,y=m.nodes.T
    zones=list(s['zones'])
    zone=np.zeros(len(m.cells),dtype=int)
    for i,(k,(lo,hi)) in enumerate(s['zones'].items(),1):
        idx=((m.centres>lo)&(m.centres<hi)).all(1)
        assert not np.any(zone[idx])
        zone[idx]=i
    assert min(zone)>0
    zone-=1
    widths=panel_groups(s)
    fixes={};walls={};ks={k:0. for k in s['segments']}
    for side,parts in s['segments'].items():
        ax=int(side in 'WE');cross={'S':0.,'N':H,'W':0.,'E':W}[side]
        for part in parts:
            key=part['id'];width=widths[key]
            ans=segment(width,s['h']*12,8,design['joint'],solid=part['solid'])
            fixes[key]=ans
            sel=np.flatnonzero(np.isclose(m.nodes[:,1-ax],cross))
            u=m.nodes[sel,ax];a=part['start'];b=a+part['length']
            length=np.clip(np.minimum(b,u+5)-np.maximum(a,u-5),0,None)
            weights=length/part['length']
            if weights.sum()==0:continue
            ks[side]+=float(weights.sum()*ans.stiffness)
            walls[key]=side
            for i,w in zip(sel,weights):
                if w:m.support.append((key,2*i+ax,w*ans.stiffness))
    # Members off the mesh are mapped to the closest full row of cells.
    _,areas,_=catalogue()
    for key,(a,b) in s['lines'].items():
        ax=int(a[0]==b[0])
        coord=a[1-ax]
        options=[]
        for z in np.unique(m.nodes[:,1-ax]):
            subset=np.flatnonzero(m.nodes[:,1-ax]==z)
            u=m.nodes[subset,ax]
            lo=round(a[ax]/10)*10;hi=min(round(b[ax]/10)*10,float(m.nodes[:,ax].max()))
            if hi<=lo:continue
            indices=subset[(u>=lo)&(u<=hi)]
            if len(indices)!=1+round((hi-lo)/10):continue
            options.append((abs(z-coord),indices[np.argsort(m.nodes[indices,ax])]))
        if not options or min(v for v,_ in options)>10:continue
        _,ids=min(options,key=lambda v:v[0])
        m.bar(key,m.nodes[ids[0]],m.nodes[ids[-1]],areas[design['members'][key]])
    G=np.array([catalogue_cache[k][1] for k in design['deck'].values()])[zone]
    return m,zone,G,ks,fixes,walls
def tributary(s,m,ax,mass):
    weights=np.bincount(m.cells.ravel(),minlength=len(m.nodes))*s['roof']*.1/4
    if mass!='erection':
        for item in s['units']:
            if int(item['phase'])>1 and mass!='future':continue
            i=np.argmin(np.linalg.norm(m.nodes-[item['x'],item['y']],axis=1))
            weights[i]+=item['w']
    sides='WE' if ax==0 else 'SN'
    for k in sides:
        z={'S':0,'N':s['H'],'W':0,'E':s['W']}[k]
        ids=np.flatnonzero(m.nodes[:,ax]==z)
        if not len(ids):continue
        span=m.nodes[ids,1-ax]
        w=np.minimum(5,span)+np.minimum(5,span.max()-span)
        weights[ids]+=s['density'][k]*w/1000
    return weights
def forcing(m,ax,w,coeff,sign,amp):
    a=m.loads()
    a[ax::2,0]=w*coeff
    x,y=(m.nodes-np.average(m.nodes,axis=0,weights=w)).T
    T=w.sum()*coeff*sign*amp*.05*np.ptp(m.nodes[:,1-ax])
    couple=T*w/((x*x+y*y)@w)
    a[::2,0]-=couple*y;a[1::2,0]+=couple*x
    return a[:,0]
def section(m,zone,raw):
    values=np.abs(raw)
    result=np.zeros((12,raw.shape[1]))
    for k in np.unique(zone):
        for coord in m.centres.T:
            for a in np.unique(coord[zone==k]):
                value=values[(zone==k)&(coord==a)].mean(0)
                result[k]=np.maximum(result[k],value)
    return result
def beam(s,m,zone,ax,w,coeff):
    # Simply supported distribution including the actual tributary masses and net section depth.
    u=m.nodes[:,1-ax];L=u.max();P=coeff*w
    right=(P@u)/L;left=P.sum()-right
    peak=0.;axial=0.;flows=np.zeros(12)
    for t in np.unique(m.centres[:,1-ax]):
        select=m.centres[:,1-ax]==t;depth=10*sum(select)
        V=left-P[u<t].sum();M=left*t-np.maximum(0,t-u)@P
        unit=1000*abs(V)/depth;peak=max(peak,unit);axial=max(axial,abs(M)/depth)
        for i in np.unique(zone[select]):flows[i]=max(flows[i],unit)
    walls={k:0. for k in s['segments']}
    a,b='SN' if ax==0 else 'WE'
    walls[a],walls[b]=left,right
    return walls,flows,axial
def demands(s,plan):
    global catalogue_cache
    catalogue_cache,areas,caps=catalogue()
    h=s['h'];ie=s['ie'];sds=s['sds'];sd1=s['sd1']
    T=.02*h**.75
    cs=max(.044*sds*ie,.01,min(sds*ie/4,sd1*ie/(4*T)))
    coeff=min(.4*sds*ie,max(cs,.2*sds*ie))
    values={};widths=panel_groups(s)
    for temporary in (False,True):
        m,zone,G,ks,fixes,walls=model(s,plan,temporary)
        if not temporary:areas_by_zone=np.bincount(zone)*100
        choices=[(mass,ax,sign) for mass in (['erection'] if temporary else ['base','future']) for ax in [0,1] for sign in [1,-1]]
        w=[tributary(s,m,ax,mass) for mass,ax,_ in choices]
        c=coeff*(.5 if temporary else 1)
        def run(A):return m.response(np.column_stack([forcing(m,ax,q,c,sign,amp) for (_,ax,sign),q,amp in zip(choices,w,A)]))
        rigid_scale=1e7
        m.factor(1740,1740,G,rigid_scale)
        first=run(np.ones(len(w)))
        Ax=[]
        for i,(_,ax,_) in enumerate(choices):
            u=first['displacement'][ax::2,i];coord=m.nodes[:,1-ax]
            p=[abs(u[coord==v].mean()) for v in [coord.min(),coord.max()]]
            Ax.append(min(3,max(1,(max(p)/(1.2*max(1e-10,np.mean(p))))**2)))
        rigid=run(Ax)
        m.factor(1740,1740,G)
        semi=run(Ax)
        assert max(abs(semi['equilibrium']).ravel())<1.e-4
        sf,rf=[section(m,zone,f['plf']) for f in [semi,rigid]]
        for i,item in enumerate(choices):
            mass,ax,sign=item
            flex,flow,M=beam(s,m,zone,ax,w[i],c)
            seg={};reactions={};bars={};methods={}
            for side in s['segments']:
                keys=[key for key,t in walls.items() if t==side]
                line=[0 if temporary and side=='E' else flex[side]]
                for rec in [semi,rigid]:line.append(abs(sum(rec['reactions'][key][i] for key in keys)))
                reactions[side]=max(line)
                methods[side]=['flexible','semirigid','rigid'][np.argmax(line)]
                for k in keys:seg[k]=max(line[0]*fixes[k].stiffness/ks[side],abs(semi['reactions'][k][i]),abs(rigid['reactions'][k][i]))
            for k in s['lines']:
                if k not in semi['bar']:bars[k]=0.;continue
                bars[k]=max(abs(semi['bar'][k][:,i]).max(),abs(rigid['bar'][k][:,i]).max(),M if k.startswith('CH-') and k[-1] in ('WE' if ax==0 else 'SN') else 0)
            values[item]=dict(w=w[i].sum(),f=w[i].sum()*c,ax=Ax[i],walls=reactions,seg=seg,bars=bars,
              methods=methods,unit=np.maximum(flow,np.maximum(sf[:,i],rf[:,i])),
              disp=abs(semi['displacement'][:,i]).max()*4/ie,fix=fixes)
    env={};panelbase=0.;joint=0.
    for k,d,sign,mass,mix,stage in s['cases']:
        ax=int(d=='Y')
        a=values[mass,ax,sign];b=values[mass,1-ax,sign];mult=.3 if mix else 0
        def combine(key):return {z:v+mult*b[key][z] for z,v in a[key].items()}
        env[k]=dict(walls=combine('walls'),bars=combine('bars'),unit=a['unit']+mult*b['unit'],
           ax=a['ax'],dir=d,disp=a['disp']+mult*b['disp'],seg=combine('seg'),methods=a['methods'])
        for name,S in env[k]['seg'].items():
            fix=a['fix'][name]
            panelbase=max(panelbase,max(fix.demand(widths[name]))*S)
            if len(fix.joint):joint=max(joint,max(abs(fix.joint))*S)
    W=areas_by_zone.sum()*s['roof']/1000+sum(s['tributary'].values())+sum(r['w'] for r in s['units'] if int(r['phase'])==1)
    return dict(cases=env,weights=[values['base',ax,1]['w'] for ax in (0,1)],W=W,T=T,cs=cs,V=cs*W,coefficient=coeff,areas=areas_by_zone,base=panelbase,joint=joint)
if __name__=='__main__':
    s=design()
    for j in [0,210]:
        r=demands(s,dict(deck={k:'P4' for k in s['zones']},members={k:'C2' for k in s['lines']},joint=j))
        print(r['W'],r['weights'],r['coefficient'],r['base'],r['joint'])
        print(max(i['disp'] for i in r['cases'].values()),max(max(i['unit']) for i in r['cases'].values()),max(max(i['bars'].values()) for i in r['cases'].values()))

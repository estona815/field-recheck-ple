from membrane import Mesh
import numpy as np
def evaluate(rule,step=5.,press=.5,back=-.3):
    m=Mesh(100,60,step)
    for key,a,b in [('S',(0,0),(100,0)),('N',(0,60),(100,60)),('W',(0,0),(0,60)),('E',(100,0),(100,60))]:
        m.bar(key,a,b,3)
        for t in ([12.5,37.5,62.5,87.5] if key in 'SN' else [15,45]):
            p=(t,a[1]) if key in 'SN' else (a[0],t)
            m.pier(key,p,int(key in 'WE'),500,rule)
    m.factor(2900/12,13920/12,30)
    f=m.loads();m.pressure(f,(0,0),(100,0),press);m.pressure(f,(0,60),(100,60),back)
    r=m.response(f)
    return dict(cells=len(m.cells),nodes=len(m.nodes),applied=float(f[1::2].sum()),west=float(r['reactions']['W'][0]),east=float(r['reactions']['E'][0]),max_flow=float(abs(r['plf']).max()),max_chord=float(max(abs(v).max() for v in r['bar'].values())),drift=float(abs(r['displacement'][1::2]).max()),imbalance=float(abs(r['equilibrium']).max()),residual=float(r['residual'].max()))
if __name__=='__main__':
    for rule in ['even','up','down']:print(rule,evaluate(rule))

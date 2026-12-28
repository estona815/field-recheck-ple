"""Bounded regional search across a catalogue of discrete options. Numerical comparison only."""
from wind_response import *
def search(s):
    medium=build(s,5)
    p=s['props'];d=s['decks']
    panels=sorted(d,key=lambda r:r['G'])
    # Choose two outer strips, leave the inner band independently adjustable.
    axes=[]
    for lo,hi in s['zones'].values():
        axes.append((lo[0],hi[0],lo[1]))
    west=min(x[0] for x in axes);east=max(x[1] for x in axes)
    peak=max(t[2] for t in axes)
    def idx(r):return d.index(r)
    bar=min(range(len(s['bars'])),key=lambda i:s['bars'][i]['weight'])
    bars=[bar]*len(s['lines']);results={}
    def assess(dd):
        key=tuple(dd)
        if key in results:return
        a=analyze(s,medium,dd,bars)['summary']
        ratios=a['ratios']
        penalty=max([max(0.,u-.96) for k,u in ratios.items() if k not in ('types','cost')]+[0.,ratios['types']-1,ratios['cost']-1])
        results[key]=dict(deck=list(dd),chords=bars,penalty=penalty,**a)
    for k in range(len(d)):assess([k]*len(axes))
    uniform=len(results)
    for w in panels[::2]+[panels[-1]]:
        for field in panels[:7]:
            dd=[idx(w if x0==west else panels[-1] if x1==east and y0<peak else field) for x0,x1,y0 in axes]
            assess(dd)
    def rank(row):return row['penalty'],row['total']
    base=min(results.values(),key=rank)
    # Refine each zone once in sorted label order to reduce sensitivity to draw order.
    for i in np.argsort(list(s['zones'])):
        for proposal in [panels[0],panels[2],panels[5],panels[9],panels[-1]]:
            dd=base['deck'].copy();dd[i]=idx(proposal)
            if len(set(dd))<=p['max_types']:assess(dd)
        base=min(results.values(),key=rank)
    allrows=list(results.values())
    pool=sorted(allrows,key=rank)[:3]
    return dict(n=len(results),uniform=uniform,uniform_feasible=sum(max(a['ratios'].values())<=1 for a in allrows[:uniform]),
        feasible=sum(max(a['ratios'].values())<=1 for a in allrows),pool=pool,
        missed=[min(allrows[:uniform],key=lambda a:max(a['ratios'].values()))])
def verify(s,plan):
    levels=[analyze(s,build(s,h),plan['deck'],plan['chords']) for h in [10,5,2.5]]
    val=[r['summary']['reaction_W01'] for r in levels]
    convergence=abs((val[2]-val[1])/val[2])
    assert abs(plan['total']-levels[1]['summary']['total'])<1.e-5
    assert max(levels[1]['summary']['ratios'].values())<=1 and convergence<.05
    return levels,convergence
if __name__=='__main__':
    s=collect();out=search(s)
    for r in out['pool']:
        levels,r['change']=verify(s,r)
        print(r['deck'],r['total'],r['change'],max(r['ratios'].values()))
        r['level_results']=[x['summary'] for x in levels]
    print('of',out['n'],'valid',out['feasible'],'uniform valid',out['uniform_feasible'])
    with Path(__file__).with_name('sweep.json').open('x') as f:json.dump(out,f,indent=2)

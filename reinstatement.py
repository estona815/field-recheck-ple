"""Remove temporary bypasses, check every retained device at its own reinstated duty."""
from hydraulic_screen import *
def reinstall(root,data,fleet):
    basis=source(root)
    for k,w in circuits(root)['circuits'].items():
        r=data[k];d=r['duty']
        for st in r['choices']:
            best=None
            for factor in range(100,19,-1):
                q=math.floor(d['flow_gpm']*factor+.00001)/100
                path={}
                for l in w['legs']:
                    path[l['line']]=water_loss(q/l['n'],l['id_in']/12,l['ft'],l['ld'],basis['rough'][l['material']],basis['nu'])
                ht=d['lift_ft']+sum(path[l['line']]['loss_ft'] for l in w['legs'] if l['n']==1)
                good=True;device={}
                for item in w['plant']:
                    tag=item['tag'];x=basis['plant'][tag]
                    delta=float(x['F'])*(q/float(x['G']))**2
                    if delta>.9*float(x['H']):good=False;break
                    device[tag]=dict(dp=delta,limit=float(x['H']))
                    ht+=delta
                if not good:continue
                need=[];avail=[];share=q/len(st['units'])
                for name in st['units']:
                    u=fleet[name];avail.append(curve_at(u['curve'],share))
                    loss=water_loss(share,u['diam'],basis['hose'],0,basis['rough']['hose'],basis['nu'])
                    need.append(ht+loss['loss_ft']+basis['strain']*(share/basis['rated'])**2)
                if any(v is None for v in avail) or min(avail)-max(need)<15:continue
                best=dict(flow=q,need=max(need),avail=min(avail),equipment=device,velocity=path[d['limiting_line']]['fps'],
                          reynolds=path[d['limiting_line']]['re'])
                break
            if best is None:raise ValueError('infeasible reinstatement')
            st['service']=best
def batches(plan,data):
    # Alternate day windows by latest release, respecting the same unblended softened daily outlet.
    jobs=plan['activities']
    ends={a['circuit']:a['end'] for a in jobs if a['stage']=='HOLD'}
    final={a['circuit']:a for a in jobs if a['stage']=='FINAL_FILL'}
    windows=[];pending=set(final);last=-1
    while pending:
        first=min(pending,key=lambda k:(ends[k],k))
        earliest=max(last+1,math.ceil(ends[first]/24))
        limit=math.floor((ends[first]+7*24-6)/24)
        choices=[]
        from itertools import combinations
        for d in range(earliest,limit+1):
            available=sorted(k for k in pending-{first} if ends[k]<=d*24)
            for j in range(len(available)+1):
                for group in combinations(available,j):
                    ids=(first,)+group
                    gallons=sum(final[z]['draw'] for z in ids)
                    if gallons>5100:continue
                    skids={u for k in ids for u in final[k]['pumps']}
                    choices.append((len(ids),-len(skids),gallons,-d,ids))
        _,_,_,neg,ids=max(choices);last=-neg;now=last*24
        for k in ids:
            a=final[k];q=plan['assignments'][k]['service']['flow']
            h=.54+a['draw']/(q*60)
            a['start']=now
            now=round(now+math.ceil(h*1e5)/1e5,5)
            if now>ends[k]+7*24 or now>last*24+6:raise ValueError('film period')
            a['end']=now
        windows.append(list(ids));pending-=set(ids)
    plan['windows']=windows
    jobs.sort(key=lambda j:(j['start'],j['id']))


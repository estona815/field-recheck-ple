"""Check a supply buffer separately from the contractual allocation at time of use."""
from price_slots import *
from circuit_index import labels
def check_supply(root,plan,c,data):
    site=' '.join(t for a,x,y,t in labels(next(root.glob('drawings/C-101*RevB*'))) if a=='G-NOTE')
    g=float(re.search(r'CAPACITY ([\d,]+) GRAINS',site)[1].replace(',',''))
    # Bound with zero effluent hardness. Do not credit any blending.
    block=math.floor(g*64.79891/(288*3.785411784)/100)*100
    use=defaultdict(float)
    for k,r in data.items():
        def jobs(s):return [a for a in plan['activities'] if a['circuit']==k and a['stage']==s]
        for a,gal in [(jobs('DRAIN_RINSE')[-1],r['vf']),(jobs('FINAL_FILL')[0],r['vs']-r['vf'])]:
            if a['draw']+.01<gal:raise ValueError('final fresh displacement')
            for d,h in slot_range(a['start'],a['end'],24):use[d]+=gal*h/(a['end']-a['start'])
    production={};inventory=0;peak=0;book=[]
    # Reserve the full volume before a draw day. Do not shift draw from an
    # expensive truck day on the ledger or claim savings from the buffer.
    # Produce as late as possible to limit storage and time in tank.
    debt=0
    for d in range(max(use),-1,-1):
        room=max(0,meter(d)-c['daily_gal'].get(d,0.))
        production[d]=min(block,room,debt)
        debt+=use[d]-production[d]
    if debt>.001:return None
    left=sum(use.values())
    for d in range(1+max(use)):
        demand=c['daily_gal'].get(d,0.)
        if inventory<use[d]-.001:return None
        inventory-=use[d]
        made=production[d]
        actual=demand-use[d]+made
        if actual>meter(d)+30000+.0001:raise ValueError('physical allocation')
        inventory+=made;left-=made;peak=max(peak,inventory+use[d])
        book.append(dict(day=d,allocated_gal=demand,soft_gal=made,from_storage=use[d],end_stock=inventory,
                         physical_draw=actual,grains=made*288*3.785411784/64.79891))
    assert abs(inventory)+abs(left)<.01
    return dict(max_per_day=block,capacity_grains=g,peak_buffer=peak,log=book)
def choices(root,data,fleet):
    order=sorted(data,key=lambda k:-data[k]['vf'])
    cover=routes(data,lots(make(data,fleet,order,7,'reserve')),3500)
    options=[];tested=0;viable=0
    for mode in ['reserve','large','economy']:
        ok=[]
        for h in range(7*24,12*24):
            tested+=1
            try:v=evaluate(data,fleet,order,mode,h/24,True,3500,cover)
            except ValueError as e:
                if str(e).startswith('milestone'):continue
                raise
            if v is None:continue
            c,p=v
            buffer=check_supply(root,p,c,data)
            if not buffer:continue
            viable+=1
            ok.append(dict(check=c,plan=p,buffer=buffer))
        if ok:
            options.append(min(ok,key=lambda z:(z['check']['ex_chemicals_usd'],z['buffer']['peak_buffer'],z['check']['end_h'])))
    if not options:raise ValueError('softening limit or milestone')
    return options,tested,viable

from tower import *

@lru_cache(None)
def prices():
    rate=table("NISTIR",2)
    discount,inflation=rate[4][1],rate[6][1]
    division=one(row[2] for row in table("NISTIR",1) if row[0]=="AZ")
    elec=one(row for row in table('NISTIR',10) if row[3:6]==(division,'Commercial','Electricity'))
    costs={r[0]:r[1] for r in table('VD-05',0) if type(r[1]) in [int,float]}
    extras={r[1]:r[2] for r in table('VD-05',1)[1:]}
    service={r[0]:r[1:3] for r in table('VD-05',3)[1:] if r[1]}
    period=min(max(a for a,b in service.values()),40)+1
    install=[r[1] for r in table('VD-05',2)[1:]]
    pw=doc("PW-LTR-014")
    tap,sewer=nums(pw[32])[:1]+nums(pw[32])[2:3]
    inc=nums(pw[33])[0]/100
    treat=capture(r'\$([\d.]+)',doc('WT-01')[21])
    unit=[nums(doc("UT-01")[i])[0] for i in (9,12)]
    oe=elec[period+5]-elec[6]
    ow=sum(((1+inc)/(1+inflation)/(1+discount))**i for i in range(2,period+1))
    om=sum((1+discount)**(-i) for i in range(2,period+1))
    eliminators={m[1]:float(m[2]) for m in re.finditer(r'(DE-\d+) Cellular PVC ([.\d]+)',pdf('VD-04')[0])}
    return Row(rate=discount,end=period,oe=oe,ow=ow,om=om,install=install,extras=extras,service=service,
        costs=costs,sewer=sewer,tap=tap,treat=treat,unit=unit,drift=eliminators)

def expense(c,k,s,w,coc,per,elim='DE-2',material='SS-304'):
    x=prices()
    life,annual=x.service[material]
    crane,connect,ctrl=x.install
    unit=x.costs[c.name]*(1+x.extras[material])+x.extras[elim]+x.extras[c.name]+c.weight*crane+connect
    capital=unit*k+ctrl
    energy=(s.total@w.h)*x.unit[0]+s.total.max(1)*12*x.unit[1]
    _,_,bd,mu=water(s,coc,x.drift[elim],per)
    utility=(x.tap*mu+x.sewer*bd)@w.h*.06
    routine=k*annual+x.treat*(mu@w.h)*.06
    renew=sum(unit*k/(1+x.rate)**yr for yr in range(1+life,x.end,life))
    salvage=unit*k*((1-x.end)%life)/life/(1+x.rate)**x.end
    e,u,r=energy*x.oe,utility*x.ow,routine*x.om
    return [x.rate,x.end,1,x.oe,x.ow,x.om,capital,energy,utility,routine,e,u,r,renew,salvage,capital+e+u+r+renew-salvage]

@lru_cache(None)
def roofs():
    def read(name,layer):
        ms=ezdxf.readfile(find(name)).modelspace()
        pol=[];text=[]
        for e in ms:
            if e.dxftype()=='LWPOLYLINE' and e.dxf.layer==layer:
                a,b=zip(*e.get_points('xy'));pol.append((min(a),min(b),max(a),max(b)))
            if e.dxftype()=='TEXT':text.append(e.dxf.text)
        return pol,text
    zones,m=read('M-401*RevC','M-EQPM-ZONE')
    supports,s=read('S-401','S-ROOF-ZONE')
    limits=[nums(t)[0] for t in s if t.startswith('ALLOWABLE SUPERIMPOSED LOAD ')]
    assert len(supports)==len(limits)
    return {name:(z,[(x,r,a) for (x,y,r,t),a in zip(supports,limits) if y<=z[1] and z[3]<=t],
            [list(map(float,t.split(' AT (')[-1].split(')')[0].split(','))) for t in m if t.startswith('OAI-'+name+'-')]) for name,z in
            zip([t.split('ZONE ')[1].split()[0] for t in m if t.startswith('MECHANICAL EQUIPMENT ZONE ')],zones)}

def place(p,c,k):
    (left,bottom,right,top),regions,intakes=roofs()[p.name]
    g=c.gap;psf=c.weight/c.x/c.y
    # Pack columns against each framing interval, allowing a common air aisle.
    best=None
    for dx,dy in ((c.x,c.y),(c.y,c.x)):
        rows=int((top-bottom-g)//(dy+g))
        if not rows:continue
        x=left+g;rect=[];allow=[]
        for x1,x2,lim in regions:
            if lim<psf:continue
            x=max(x,x1)
            while x+dx<=min(x2,right-g):
                y=bottom+g
                for j in range(rows):
                    if len(rect)>=k:break
                    if min(math.hypot(max(0,x-a,a-x-dx),max(0,y-b,b-y-dy)) for a,b in intakes)<25:break
                    rect.append((x,y,x+dx,y+dy));allow.append(lim)
                    y+=dy+g
                x+=dx+g
        if len(rect)!=k:continue
        area=(max(t[2] for t in rect)-rect[0][0]+2*g)*(max(t[3] for t in rect)-rect[0][1]+2*g)
        if not best or area<best.area:best=Row(boxes=rect,area=area,zone=(left,bottom,right,top),roof=1-area/(right-left)/(top-bottom),struct=1-psf/min(allow))
    return best

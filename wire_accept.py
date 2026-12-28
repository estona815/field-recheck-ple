"""Read the archives back before transferring them to the output directory."""
from wire_check import validate as first
from wire_inputs import read,NS
from wire_choices import minimum_ground
from math import isclose,log,pi,sqrt,hypot
import csv,io,zipfile,ezdxf
def ground_check(d,r,c,n,g,nearby,trayload):
    """Recompute from the exported allocation. No optimizer, selected base or voltage filter."""
    mat=c.mat
    stock=d.stock.catalog
    lower=max(stock[mat,'1/0'].area if n>1 else 0,
              stock[mat,'4'].area if mat=='AL' else stock['CU','12'].area)
    upper=min(c.area,stock[mat,r.largest].area)
    def carrying(v):
        if r.bank:
            b=d.banks[r.bank]
            earth=d.env.soil*log(b.db/b.outer)+d.env.concrete*log(4*b.depth/b.db)
            duct=6*log(b.outer/b.inner)
            wall=3.5*log(v.od*1000/sqrt(v.area))
            raw=(90-r.ambient-nearby)/(v.r90*r.ccc*(.4+(wall+duct+earth)/(2*pi)))
        elif r.tray:
            flux=d.env.absorptivity*d.env.solar
            raw=((90-r.ambient)*pi*d.env.h-flux)*v.od*.0254/(v.r90*(1+.06*(trayload-3)))
        else:raw=v.race[-1]**2*(90-r.ambient)/60*min(1.,3/r.ccc)
        lug=(v.air if r.tray else v.race)[0 if r.cap==60 else 1]
        return n*min(sqrt(max(raw,0)),lug)
    eligible=[v for (m,_),v in stock.items() if m==mat and lower<=v.area<=upper and carrying(v)>=r.demand-1e-8]
    if not eligible:raise ValueError('No valid thermal reference on '+r.id)
    ref=min(eligible,key=lambda v:v.area)
    seed=stock['CU',minimum_ground(r)]
    if g.mat!='CU' or g.area*ref.area<seed.area*c.area:
        raise ValueError('Ground area below thermal ratio on '+r.id)
    return [ref.size,seed.size,seed.area*c.area/ref.area,g.area,carrying(ref)]

def ground_rows(text,ledger,ids):
    """Parse the saved ground schedule and purchase rows independently of their writers."""
    section='## Ground conductor checks per set'
    if text.count(section)!=1:
        raise ValueError('Ground schedule missing or repeated')
    block=text.split(section,1)[1].split('\n## ',1)[0]
    rows=[tuple(v.strip() for v in line.strip()[1:-1].split('|'))
          for line in block.splitlines() if line.strip().startswith('|') and line.strip().endswith('|')]
    if len(rows)!=len(ids)+2 or any(len(row)!=7 for row in rows) or rows[0][0]!='Circuit':
        raise ValueError('Ground schedule shape')
    notes={row[0]:row[1:] for row in rows[2:]}
    if set(notes)!=set(ids):
        raise ValueError('Ground schedule circuit coverage')
    costs={}
    for label,qty,unit,mat,lab,amount in ledger[1:]:
        parts=str(label).split()
        if len(parts)<3 or parts[0]!='conductor' or parts[2]!='EGC':
            continue
        if len(parts)<5 or parts[3]!='CU' or parts[1] in costs:
            raise ValueError('Ambiguous ground procurement row')
        costs[parts[1]]=(' '.join(parts[4:]),qty,unit,mat,lab,amount)
    if set(costs)!=set(ids):
        raise ValueError('Ground ledger circuit coverage')
    return notes,costs


def reconcile(d,r,c,n,g,thermal,note,cost):
    """Compare the reported integer minimum, selected device ground and gross costs per run."""
    stock=d.stock.catalog
    ref,seed=thermal[:2]
    numerator=stock['CU',seed].area*c.area
    denom=stock[c.mat,ref].area
    required=(numerator+denom-1)//denom
    if note!=(c.mat,ref,c.size,seed,format(required,','),g.size):
        raise ValueError('Inconsistent ground basis on '+r.id)
    feet=r.length*n
    material,labor=[round(x*feet,6)for x in g.cost]
    if cost[:3]!=(g.size,feet,'ft') or not all(isinstance(x,(int,float)) and
            isclose(x,y,abs_tol=1e-6,rel_tol=0.) for x,y in zip(cost[3:],(material,labor,material+labor))):
        raise ValueError('Inconsistent ground ledger on '+r.id)


def validate(payload,d=None,*,trace=False):
    d=d or read()
    record=first(payload,d)
    with zipfile.ZipFile(io.BytesIO(payload)) as z:
        table={v['circuit']:v for v in csv.DictReader(io.StringIO(z.read('wire_schedule.csv').decode()))}
        doc=ezdxf.read(io.StringIO(z.read('E-621_wire_schedule.dxf').decode()))
    with zipfile.ZipFile(io.BytesIO(payload)) as z:
        import openpyxl
        book=openpyxl.load_workbook(io.BytesIO(z.read('calc_book.xlsx')),read_only=True,data_only=True)
        f={x[0]:x[1] for x in list(book['front_sheet'].values)[1:]}
        for field,required in dict(outdoor_design_dry_bulb_c=d.env.high,roof_ambient_c=d.env.roof,earth_ambient_c=d.env.earth,
            native_soil_rejected=d.env.native,soil_thermal_resistivity_k_m_w=d.env.soil,encasement_thermal_resistivity_k_m_w=d.env.concrete,
            termination_allowance_ft=d.rules.allowance,load_factor=1,solar_irradiance_w_m2=d.env.solar,vd_limit_feeder_pct=d.rules.maxfeeder,
            vd_limit_total_pct=d.rules.maxtotal,vd_limit_branch_pct=d.rules.maxbranch).items():
            assert isclose(f[field],required)
        notes,costs=ground_rows(z.read('design_basis.md').decode(),list(book['cost_ledger'].values),table)
        book.close()
    lines={}
    for t in doc.modelspace().query('TEXT'):
        lines.setdefault(t.dxf.insert.y,[]).append((t.dxf.insert.x,t.dxf.text))
    bykey={r[0]:r for r in ([x[1] for x in sorted(q)] for q in lines.values())}
    assert all(k in bykey for k in d.lines)
    trayload=sum(v.ccc*int(table[k]['sets']) for k,v in d.lines.items() if v.tray)
    loaded={}
    for k,s in table.items():
        r=d.lines[k];n=int(s['sets'])
        c=d.stock.catalog[s['material'],s['size']]
        if r.bank:
            for name in s['duct_ids'].split():loaded[name]=(r.bank,r.ccc*c.r90*(r.load/n)**2)
    basis={}
    for k,s in table.items():
        r=d.lines[k]
        c=d.stock.catalog[s['material'],s['size']]
        g=d.stock.catalog['CU',s['egc_size']]
        n=int(s['sets'])
        assert s['from']==r.src and s['to']==r.dst and s['install_class']==r.inst
        for col,expected in [('system_voltage_v',r.volt),('phases',r.ph),('power_factor',r.pf)]:
            assert float(s[col])==expected
        assert c.area<=d.stock.catalog['CU',r.largest].area and g.area>=d.stock.catalog['CU',minimum_ground(r)].area
        assert c.mat=='CU' or c.area>=d.stock.catalog['AL','4'].area
        expect=[]
        for col,t in s.items():
            if not t:continue
            if col=='install_class':t='RMC' if 'Raceway' in t else 'CT-R1' if r.tray else t.split()[-1]
            expect.append(t)
        assert len(expect)==len(bykey[k])
        for a,b in zip(expect,bykey[k]):
            if a!=b:assert abs(float(a)-float(b))<.000051
        if not r.tray:
            if r.bank:
                bank=d.banks[r.bank];diam=bank.inner
            else:
                trade=float(s['raceway_trade_in']);diam=d.stock.race[trade]
                assert trade>=c.ref
            assert (r.ccc*c.od**2+g.od**2)/diam**2<=.4 and not 2.8<=diam/c.od<=3.2
        lim=(c.air if r.tray else c.race)[int(r.cap==75)]
        if r.tray:
            flux=d.env.absorptivity*d.env.solar
            limit2=((90-r.ambient)*pi*d.env.h-flux)*c.od*.0254/c.r90/(1+.06*(trayload-3))
        elif r.bank:
            def heat(i):
                x,y=bank.points[i];rise=0.
                for j,(bank_name,w) in loaded.items():
                    if bank_name!=r.bank or i==j:continue
                    u,v=bank.points[j]
                    rise+=d.env.soil*w/4/pi*log(((x-u)**2+(y+v)**2)/((x-u)**2+(y-v)**2))
                return rise
            mutually=max(heat(i) for i in s['duct_ids'].split())
            # Expand envelope and image terms into one backfill and one concrete term.
            res=(3.5*log(1000*c.od/sqrt(c.area))+6*log(bank.outer/diam)+d.env.soil*log(bank.db/bank.outer)+d.env.concrete*log(4*bank.depth/bank.db))/(2*pi)+.4
            limit2=(90-r.ambient-mutually)/(r.ccc*c.r90*res)
        else:limit2=c.race[-1]**2*(90-r.ambient)/60
        assert isclose(float(s['corrected_ampacity_a']),min(lim,sqrt(limit2)),abs_tol=.00001)
        basis[k]=ground_check(d,r,c,n,g,mutually if r.bank else 0.,trayload)
        reconcile(d,r,c,n,g,basis[k],notes[k],costs[k])
    if trace:record['ground_recheck']=basis
    return record

if __name__=='__main__':
    import sys,json
    from pathlib import Path
    d=read()
    print(json.dumps([validate(p.read_bytes(),d) for p in sorted(Path(sys.argv[1]).glob('study*.zip'))]))

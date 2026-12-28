"""Read the proposed delivery back independently of the optimizer. Reject inconsistent paths, finances or table rows."""
from pathlib import Path
import csv,io,zipfile,json,sys,openpyxl,ezdxf,hashlib,math
from wire_inputs import read
def validate(payload,d=None):
    d=d or read()
    with zipfile.ZipFile(io.BytesIO(payload)) as z:
        assert z.testzip() is None and len(z.namelist())==5
        def sheets(name):
            w=openpyxl.load_workbook(io.BytesIO(z.read(name+'.xlsx')),read_only=True,data_only=True)
            return {s.title:list(s.values) for s in w}
        calc=sheets('calc_book')
        reg=sheets('constraint_register')['Register']
        basis=json.loads(z.read('design_basis.md').decode().split(chr(96)*3)[1][4:])
        rows=list(csv.reader(io.StringIO(z.read('wire_schedule.csv').decode())))
        doc=ezdxf.read(io.StringIO(z.read('E-621_wire_schedule.dxf').decode()))
    assert set(calc)=={'front_sheet','duct_assignment','cost_ledger'}
    front={r[0]:r[1] for r in calc['front_sheet'][1:]}
    assert basis['codes_of_record']['nfpa70_edition']==d.rules.nec and basis['voltage_drop']['transformer_reset']==False
    assert len(reg)>1 and len(set(r[0] for r in reg))==len(reg) and all(len(r)==9 and all(x is not None for x in r) for r in reg)
    assert not doc.audit().errors
    groups={}
    for entity in doc.modelspace().query('TEXT'):
        groups.setdefault(entity.dxf.insert.y,[]).append((entity.dxf.insert.x,entity.dxf.text))
    slots=[[s for x,s in sorted(groups[y])] for y in sorted(groups,reverse=True)]
    assert len(rows)==1+len(d.lines) and {r[0] for r in rows[1:]}==set(d.lines)
    from_csv={row[0]:dict(zip(rows[0],row)) for row in rows[1:]}
    stock=set();entered={};taken=set();width=0;gross=[0.,0.];cable=[0.,0.];footage=0
    def close(x,y,tol=.0001):assert abs(float(x)-float(y))<tol,(x,y)
    for row in rows[1:]:
        k=row[0];r=d.lines[k];a=from_csv[k]
        match,=[f for f in slots if f[0]==k]
        assert len(row)==27 and match[7]==a['size'] and match[8]==a['material']
        n=int(a['sets'])
        c=d.stock.catalog[a['material'],a['size']]
        g=d.stock.catalog['CU',a['egc_size']]
        if c.area>=100000:stock.add(c.size)
        assert n<=r.sets and (n==1 or c.area>=100000)
        assert float(a['corrected_ampacity_a'])*n>=r.demand-1e-5
        for t,x in [('length_ft',r.length),('ccc',r.ccc),('design_current_a',r.demand),('vd_load_a',r.vd),('ambient_c',r.ambient),('r_ohm_per_kft',c.r),
            ('x_ohm_per_kft',c.pvc if r.tray or r.bank else c.steel),('ocpd_a',r.oc)]:close(a[t],x)
        z=complex(c.r,float(a['x_ohm_per_kft']))
        flow=complex(r.pf,-math.sin(math.acos(r.pf)))*r.vd
        loss=(z*flow).real*r.length*(2 if r.ph==1 else 3**.5)/n*.001
        close(a['drop_v'],loss)
        pct=loss*100/r.volt
        close(a['vd_pct'],pct)
        if r.feeder:assert pct<=d.rules.maxfeeder
        elif not r.fire:assert pct<=d.rules.maxbranch
        assert r.dst not in entered
        entered[r.dst]=(r.src,pct)
        if r.bank:
            keys=a['duct_ids'].split()
            assert len(keys)==n and basis['duct_assignment'][k]==keys
            for idx,name in enumerate(keys,1):
                assert name not in taken and name in d.banks[r.bank].points
                assert (k,idx,name) in calc['duct_assignment']
                taken.add(name)
        if r.tray:width+=n*(r.ccc*c.od+g.od)
        length=n*r.length
        footage+=length*(r.ccc+1)
        conduit=d.stock.steel[float(a['raceway_trade_in'])] if not (r.tray or r.bank) else [0,0]
        for j in range(2):
            cable[j]+=length*(c.cost[j]*r.ccc+g.cost[j])
            gross[j]+=length*conduit[j]+n*2*c.term[j]
    assert len(taken)==len(calc['duct_assignment'])-1 and width<=d.env.width*.9 and len(stock)<=d.rules.stock_limit
    close(width,front['tray_sum_od_in']);close(len(stock),front['distinct_large_sizes'])
    for k,r in d.lines.items():
        key=r.dst
        pct=0.;visited=set()
        while key in entered:
            assert key not in visited
            visited.add(key)
            key,own=entered[key]
            pct+=own
        close(pct,from_csv[k]['cumulative_vd_pct'])
        assert pct<=(d.rules.maxfeeder if r.feeder else d.rules.maxtotal)+.0001
        if r.fire:assert pct+float(from_csv[k]['vd_pct'])*(r.locked/r.vd-1)<=15
    ledger=calc['cost_ledger']
    assert ledger[-1][0]=='Total'
    for line in ledger[1:]:close(line[3]+line[4],line[5])
    for i,name in enumerate(('material_usd','labor_usd')):
        z=gross[i]+cable[i]*(1-d.stock.discount if footage>=d.stock.threshold else 1)
        close(z,sum(r[i+3] for r in ledger[1:-1]))
        close(z,ledger[-1][i+3]);close(z,basis['cost'][name])
    price=ledger[-1][-1];close(price,front['total_usd']);close(price,basis['cost']['total_usd'])
    return dict(circuits=len(rows)-1,installed_usd=round(price,2),register=len(reg)-1,ducts=len(taken),
        digest=hashlib.sha256(payload).hexdigest())
if __name__=='__main__':
    d=read()
    print(json.dumps([validate(f.read_bytes(),d) for f in sorted(Path(sys.argv[1]).glob('study*.zip'))]))

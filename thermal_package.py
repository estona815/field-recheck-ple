"""Generate and re-open the native schedules and plant calculations before returning a ZIP."""
from schedule_thermal import *
from trace_thermal import requirements
from dispatch_controls import local_options

def refine(ps,cs,w,chem,b,cf,shortlist):
    updated=[]
    for p,row in zip(ps,shortlist,strict=True):
        trial,info=local_options(p,cs,w,chem,b,cf,row,RESERVE)
        # Keep the original if minimizing costs consumes the existing bottleneck margin.
        if trial['selected'][1]<row['selected'][1]:
            trial=dict(trial,selected=row['selected'])
        updated.append(trial)
    return updated

import hashlib

# Engineering screen for finite precision, not an extra project requirement.
RESERVE=0.002
KEYS=('robust','best','reserve')

def assemble(choices,mode):
    """Substitute only a deficient plant. Plant water allowances cannot be shared."""
    out=[]
    for rec in choices:
        rows=[rec[key] for key in KEYS]
        if not all(len(a)==7 and all(math.isfinite(x) for x in (*a[:2],*a[3:])) and
                   a[0]>0 and a[1]<=1 and isinstance(a[2],str) for a in rows):
            raise ValueError('Invalid cooling candidate')
        eligible=[a for a in rows if a[1]>=RESERVE]
        if not eligible:raise ValueError('No cooling candidate has sufficient utility reserve')
        chosen=rec[mode]
        if chosen[1]<RESERVE:
            chosen=min(eligible,key=lambda a:(a[0],-a[1]))
        out.append(dict(rec,selected=chosen))
    if not out:raise ValueError('No plant found')
    return out

def offers(choices):
    plans=[assemble(choices,mode) for mode in KEYS]
    return [dict(cost_USD=round(sum(x['selected'][0] for x in plan)),
                 utility_reserve_pct=round(100*min(x['selected'][1] for x in plan),4))
            for plan in plans]

def basis(records,w,chem):
    s=f"""# Cooling tower selection and operation

CONFLICT 1: ADOPTED UFC 3-410-01 2-4.2.4 | SET ASIDE GSA PBS-P100 5.3.1
CONFLICT 2: ADOPTED UFM 3-230-13 2026 | SET ASIDE UFC 3-230-13 2023
CONFLICT 3: ADOPTED M-401 Rev C | SET ASIDE M-401 Rev B

DC-02 §2 and RFI-031 assign sizing to the HVAC rule. The Phoenix record contains {w.n:,} usable FM-15 and FM-16 observations. Selection uses the annual 1% wet bulb plus 5 F ({w.wet:.2f} F). For the one-cell outage use PBS-P100 §5.1.3 and the annual 0.4% wet bulb with the same adder ({w.fail:.2f} F). At the 99.6% dry bulb of {w.cold:.2f} F, {'provide' if w.cold<=32 else 'omit'} basin heaters and heat tracing under DC-02 §5.4. Use {w.pressure/1000:.3f} kPa station pressure. The service year has {len(w.h)} dry/wet bins and {w.h.sum():.0f} hours.

## Calculation method

Interpolate block tons on dry bulb. Evaluate the Electric EIR curves within their declared domains. Stage the fewest machines that can carry the load, adding a machine when the current stage cannot meet it at its own condenser equilibrium. Pump head combines fixed lift with quadratic losses. Maintain effective minimum water flow per operating cell. Solve the coupled load, range and York approach, limiting wet bulb only in the correlation. Round the design supply up with a small allowance. In operation use the greater of the reset floor and wet bulb plus offset, subject to the machine minimum. Modulate air with cubic fan power, cycle at minimum and bypass under free cooling as necessary. The demand limit excludes the two sizing runs. RFI-034 accounts for three additional continuous exhaust loads.

Use SATURATED-EXIT throughout for both allocation and economics. Compute atmospheric moisture and enthalpy from the inlet pair, invert saturated enthalpy at outlet, and correct water density at the mean air temperature. Drift follows scheduled cell flow and delivered air. Deduct drift from evaporation divided by cycles minus one to obtain blowdown. Use the {chem.date} complete dissolved analysis with measured TDS and calcium hardness converted from calcium. WT-01 governs the reclaimed supply under DC-02 §2. Acid holds alkalinity at 120 ppm. Clip cycles to the tighter of the silica and PSI limits at achieved design return, rounding down with a small concentration allowance. Provide automatic chemical feed, conductivity blowdown, makeup meter, equalizers and isolation at each plant. PW-LTR-019 reduces only the annual Annex allowance.

EC-01 uses constant October 2025 dollars. Apply the NIST 2025 DOE Mountain commercial electricity factors (doi:10.18434/mds2-3848) net of the construction year. Deflate the water forecast by the memo inflation rate. Include the twelve-month demand ratchet, makeup and sewer charges, treatment and routine service. Price installed options, rigging and connections with controls once at base date. Stainless equipment spans the longest permitted service life, so replacement and residual are both zero. Compare with EC-01 §5 on the same annual basis. As a planning screen, each plant retains at least {100*RESERVE:g}% of its own annual makeup allocation, daily makeup and purge capacity, and coincident electrical allowance. A deficient plant is replaced with the lowest present cost eligible option in its shortlist. This allowance is not a contractual safety factor. The initial search covers regular rectangular arrays in both orientations with shared service aisles. After choosing a plan, jointly perturb the reset floor, wet-bulb offset and flow. Recompute each retained adjustment independently. Accept a lower predicted present cost only if the minimum of the four utility margins does not decrease. The reported initial search counts exclude these local checks. Simulated design study only. Verify achievable setpoint precision, machine staging and reliability with the plant operator before application. It cannot certify a global optimum.
"""
    for v in records:
        a=v.r
        s+=f"""
## {v.p.name}

GOVERNING CONSTRAINT {v.p.name}: {v.governed} (relative margin {v.margins[v.governed]:.7f})

Select {v.k} × {v.c.name} at {v.q:.3f} gpm per machine, reset floor {v.f:.2f} F and offset {v.o:.2f} F. {v.feasible:,} of {v.count:,} initial alternatives passed the model screens. Outage supply is {a.fail.t.item():.2f} F at {a.fail.cap.item():.2f} available tons. The coincident peak is {a.load.item():.2f} kW. Peak makeup and discharge are {a.peak[-1].item()*1440:,.0f} and {a.peak[2].item()*1440:,.0f} gal/day. The annual makeup reserve is {v.p.alloc-a.make.item():,.2f} kgal. At a {100*RESERVE:g}% upward shift in modeled usage the remaining allocation would be {v.p.alloc-(1+RESERVE)*a.make.item():,.2f} kgal. Estimated present savings are USD {v.base-a.price[-1].item():,.0f}.

| Limit | Relative reserve |
|---|---:|
"""
        for key,val in v.margins.items():s+=f'| {key} | {val:.6f} |\n'
    return s

def verify(blob,records,w):
    with zipfile.ZipFile(io.BytesIO(blob)) as z:
        assert not z.testzip() and len(z.namelist())==2+2*len(records)
        reg=list(csv.DictReader(io.StringIO(z.read('constraint_register.csv').decode())))
        assert len(set(r['id'] for r in reg))==len(reg) and all(all(r.values()) for r in reg)
        for v in records:
            p=v.p.name
            a=ezdxf.read(io.StringIO(z.read('CT_SCHEDULE_'+p+'.dxf').decode()))
            assert a.units==units.FT and not a.audit().has_errors
            poly=[e for e in a.modelspace() if e.dxf.layer=='M-CTWR-PLAN']
            assert len(poly)==v.k and all(e.closed and len(e)==4 for e in poly)
            txt=[e.dxf.text.split(' ',2) for e in a.modelspace() if e.dxf.layer=='M-CTWR-SCHD']
            assert len({(x,y) for x,y,s in txt})==11*v.k+14
            wb=openpyxl.load_workbook(io.BytesIO(z.read('CT_CALC_'+p+'.xlsx')),read_only=True,data_only=True)
            assert wb.sheetnames==doc('DC-02')[185:195:2]
            d,water,energy,cost=[dict(wb[tab].values) for tab in wb.sheetnames if tab!='OffDesign']
            a=np.array(list(wb['OffDesign'].values)[1:],float)
            assert a.shape==(len(w.h),17) and np.isfinite(a).all() and abs(a[:,2].sum()-8760)<.001
            assert np.allclose(a[:,12:15].sum(1),a[:,15]) and np.allclose(a[:,10]+a[:,9],a[:,11])
            assert abs(a[:,15]@a[:,2]-energy['AnnualPlantEnergy_kWh'])<.01 and v.p.spare>=a[:,15].max()
            assert abs(a[:,16]@a[:,2]*.06-water['AnnualMakeup_kgal'])<.01 and water['AnnualMakeup_kgal']<=v.p.alloc
            assert d['RedundancyCapacity_tons']>=v.p.design and water['ScalingIndexAtCWR']>=5.6
            assert abs(cost['NetSavings_USD']+cost['LCC_USD']-cost['BasicDesignLCC_USD'])<.01
            assert f'GOVERNING CONSTRAINT {p}:' in z.read('design_basis.md').decode()
            wb.close()
    return len(reg)

def main(work,mode):
    ps,cs,b,cf=equipment();w=weather();chem=chemistry()
    path=work/'choices.json'
    if mode=='prepare':
        choices=[vars(choose(p,cs,w,chem,b,cf)) for p in ps]
        with path.open('x') as f:json.dump(choices,f)
        print('OPTIONS',json.dumps(offers(choices)))
        return
    choices=json.loads(path.read_text())
    choices=assemble(choices,KEYS[int(mode)])
    choices=refine(ps,cs,w,chem,b,cf,choices)
    key='selected'
    records=[selection(p,cs,w,chem,b,cf,record,key) for p,record in zip(ps,choices,strict=True)]
    for v,r in zip(records,choices,strict=True):
        margin=float(v.r.slack.item())
        if not math.isfinite(margin) or margin<RESERVE or abs(margin-r[key][1])>1.e-8:
            raise ValueError('Utility margin could not be verified')
    mem=io.BytesIO()
    with zipfile.ZipFile(mem,'w',zipfile.ZIP_DEFLATED) as z:
        for v in records:
            z.writestr(f'CT_CALC_{v.p.name}.xlsx',tables(v,w))
            z.writestr(f'CT_SCHEDULE_{v.p.name}.dxf',drawing(v,w))
        z.writestr('constraint_register.csv',requirements(records,w,chem))
        z.writestr('design_basis.md',basis(records,w,chem))
    raw=mem.getvalue()
    clauses=verify(raw,records,w)
    with (work/'submission.zip').open('xb') as f:f.write(raw)
    assert (work/'submission.zip').read_bytes()==raw
    print('Read back',len(records),'plants,',len(w.h),'annual bins each,',clauses,'requirements,',len(raw),'bytes',hashlib.sha256(raw).hexdigest())
if __name__=='__main__':main(Path(__file__).resolve().parent,sys.argv[1])


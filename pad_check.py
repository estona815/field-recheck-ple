"""Independent numerical checks from the archive. Reintegrate every soil slice."""
import math,io,json,sys,zipfile,hashlib
from pad_input import Path,openpyxl,read

def sheet(z,name):
    return list(openpyxl.load_workbook(io.BytesIO(z.read(name+'.xlsx')),data_only=True).worksheets[0].values)

def check(archive,f,pads):
    with zipfile.ZipFile(archive) as z:
        assert not z.testzip() and len(z.namelist())==6 and archive.stat().st_size<25000000
        geometry=json.loads(z.read('foundation_geometry.json'))
        plan=json.loads(z.read('ground_improvement_plan.json'))
        basis=json.loads(z.read('design_basis.md').decode().split(chr(96)*3)[1].split('\n',1)[1])
        text=z.read('foundation_feasibility_matrix.md').decode()
        data=sheet(z,'foundation_schedule')
        reg=sheet(z,'constraint_register')
    policy=next(iter(pads.values())).policy
    actual=[tuple(row[2:5]) for row in reg[1:] if str(row[2]).startswith('RFI-')]
    if actual!=policy.entries():
        raise ValueError('register inconsistent with resolved RFI decisions')
    assert f==basis['frost'] and 1<len(reg)<=97
    assert all(row[1] in sources for row in reg[1:])
    tab={(r[0],r[1]):dict(zip(data[0],r)) for r in data[1:]}
    assert len(tab)==len(data)-1==sum(len(p.units) for p in pads.values())
    improved=sorted(k for k,b in geometry['pads'].items() if b['improved'])
    assert sorted(sum(plan['rig_assignments'].values(),[]))==improved
    assert all(0<len(x)<=2 for x in plan['rig_assignments'].values())
    assert plan['modulus_tests']=={k:1 for k in improved}
    assert len(plan['rig_assignments'])==plan['rigs_mobilised']==math.ceil(len(improved)/2)
    assert set(plan['pads'])==set(improved)
    assert plan['stress_concentration_ratio_ns']==policy.ns and plan['pier_diameter_in']==30
    assert plan['mobilisation_cost_usd']==40000*plan['rigs_mobilised']
    assert all(basis['campus'][field]==plan[field] for field in ['rigs_mobilised','mobilisation_cost_usd','pads_improved'])
    cost=40000*plan['rigs_mobilised']+9500*len(improved)
    worst=movement=util=0
    for k,p in pads.items():
        a=geometry['pads'][k]
        D=a['bearing_depth_in']/12
        assert '## '+k in text and f['frost_depth_in']/12<=D<=15 and all(a[t]==v for t,v in p.info.items())
        cost+=p.prices['31-23-19']*math.ceil(3*max(0,D-p.wt))
        prev=None
        assert a['dewatering_days']==math.ceil(3*max(0,D-p.wt))
        assert a['governing_constraint']==basis['pads'][k]['governing_constraint']
        if k in improved:
            design=plan['pads'][k]
            assert design['stiffness_modulus_pci']==p.kg
            assert design['treatment_depth_ft']==max(r['pier_depth_ft'] for r in a['foundations'].values())
        lf=0
        for u in p.units:
            r=a['foundations'][u.tag]
            values={**a,**r}
            for name,value in tab[k,u.tag].items():
                if name in ('pad','foundation_tag'):continue
                assert value==values[name] or (isinstance(value,(int,float)) and isinstance(values[name],(int,float)) and math.isclose(value,values[name]))
            B,L,h,depth=[r[x]/12 for x in ('B_in','L_in','thickness_in','bearing_depth_in')]
            assert all(int(4*x)==4*x for x in (B,L,h,D)) and 1<=h<=D==depth
            assert r['bearing_stratum']=='I'*(1+(D>=u.z1)+(D>=u.z2))
            A=B*L
            q=r['q_net_ksf']
            assert math.isclose(q,u.service/A+(.150-.001*p.layers[0][0])*h)
            assert r['foundation_type']==basis['pads'][k]['foundation_decision']==('IMPROVED_SPREAD' if k in improved else 'SPREAD')
            assert r['reinforcement_ratio']>=.0018 and r['bar_size']>=4 and 4<=r['bar_spacing_in']<=12
            assert 0<u.service/A<=q<=r['q_allow_net_ksf']
            util=max(util,q/r['q_allow_net_ksf'])
            volume=h*A
            cost+=volume*(p.prices['03-30-'+str(p.fc)]/27+980*r['reinforcement_ratio']*p.prices['03-20-01'])
            # Simpson quadrature of the excavation, independent of design polynomial.
            t=max(0,D-4)
            def cut(y):return (B+2+3*y)*(L+2+3*y)
            excavation=cut(0)*(D-t)+t*(cut(0)+4*cut(t/2)+cut(t))/6
            cost+=(p.prices['31-23-16']*excavation+p.prices['31-23-23']*(excavation-volume))/27
            n=r['pier_count']
            z=r['pier_depth_ft']
            s=0
            if k in improved:
                ra=math.pi*(30/24)**2*n/A
                assert r['pier_diameter_in']==30 and math.isclose(ra,r['area_replacement_ratio'])
                assert z+D>=u.z1+1
                stress=q*1000/(ra+(1-ra)/policy.ns)
                assert .33<=ra<=.463 and stress<=18000 and 8<=z<=25 and math.isclose(r['top_of_pier_stress_psf'],stress)
                s=stress/144/p.kg
                cost+=n*z*28+A*2.4/9
                lf+=n*z
            else:assert n==z==r['pier_diameter_in']==r['top_of_pier_stress_psf']==r['area_replacement_ratio']==0
            dz=policy.pitch
            for i in range(round(z/dz),round(max(B*policy.widths,policy.floor)/dz)):
                m=(i+.5)*dz
                E=p.layers[(D+m>=u.z1)+(D+m>=u.z2)][3]
                s+=12*dz*q*A/(B+m)/(L+m)/E
            assert math.isclose(s,r['settlement_in']) and s<=1
            if prev:movement=max(movement,abs(s-prev[1])/(12*(u.x-prev[0]))*500)
            worst=max(worst,s)
            prev=u.x,s
            if u.wall:assert r['sliding_fs']>=2 and r['uplift_fs']>=1 and r['eccentricity_in']<=B*2
        if k in improved:assert lf==plan['pads'][k]['total_pier_lf']
    assert movement<=1 and round(cost,2)==geometry['project']['campus_total_cost_usd']==basis['campus']['total_cost_usd']
    return dict(digest=hashlib.sha256(archive.read_bytes()).hexdigest(),total_usd=round(cost,2),units=len(tab),
                worst_settlement=round(worst,5),angular_utilization=round(movement,5),bearing_utilization=round(util,5))

sources={p.name for p in Path('project').rglob('*') if p.is_file()}
if __name__=='__main__':
    f,pads=read()
    print(json.dumps([check(file,f,pads) for file in sorted(Path(sys.argv[1]).glob('study*.zip'))]))

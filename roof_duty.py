"""Reconcile the issued geometry, substrate, fasteners and load paths. No external calls."""
import math,re,openpyxl,ifcopenshell
from ifcopenshell.util.element import get_psets
from design_inputs import one,Manual,pull,val

def check(condition,reason):
    if not condition:raise ValueError(reason)

def supports(records,width,thickness,pitch,bays,span):
    check(len(records)==bays and len(set(r[0] for r in records))==bays,'joist bay coverage')
    for mark,_,_,length,spacing,count,t,b,*_ in records:
        check(spacing==pitch and length==span and t>=thickness and b>=width,'support dimensions')
    return min(r[6] for r in records),min(r[7] for r in records)

def reconcile(p,d):
    c=Manual('project/*structural/*Structural*Roof*Rev*.pdf')
    a=Manual('project/*procurement/*Catalogue*.pdf')
    l=Manual('project/*structural/*Lateral*.pdf')
    def number(text,rx):return pull(text,rx)
    d['drift_factor']=number(c.text,r'exceeds ([\d.]+) times the average storey drift')
    d['drift_limit']=number(c.text,r'allowable storey drift .*? is ([\d.]+) times the storey height')
    d['spacing']=number(c.text,r'not more than ([\d.]+) in centres')
    d['bearing_min']=number(c.text,r'bear not less than ([\d.]+) in on each support')
    d['thickness_min']=number(a.text,r'steel supports of not less than ([\d.]+) in thickness')
    check(d['bearing_min']==number(a.text,r'bearing not less than ([\d.]+) in at every support'),'bearing sources differ')
    joists=openpyxl.load_workbook(one('project/*structural/*Joist*Schedule*.xlsx'),read_only=True,data_only=True)
    rows=[r for r in joists['Joists'].values if re.fullmatch(r'J\d+',str(r[0]))]
    cols,=[r for r in joists['Joists'].values if r[0]=='Mark']
    check(all(label in cols[i]for i,label in [(4,'(ft)'),(6,'thickness (in)'),(7,'width available to deck (in)')]),'joist schedule units')
    count=len(p['framing']['S-GIRDER'])-1
    check(all(r[5]==len(p['framing']['S-JOIST']) for r in rows),'joist count')
    d['joist_t'],d['seat']=supports(rows,d['bearing_min'],d['thickness_min'],p['pitch'][0],count,p['height']/count)
    d['overlap']=max(0.,2*d['bearing_min']-d['seat'])
    f=ifcopenshell.open(str(one('15_model/*.ifc')))
    unit,=[u for u in f.by_type('IfcSIUnit')if u.UnitType=='LENGTHUNIT']
    check(unit.Name=='METRE' and unit.Prefix=='MILLI','IFC units')
    frame_map={r[0]:v for r,v in zip(l.grid(1,'Frame')[1:],d['frames'])}
    counts=dict.fromkeys(frame_map,0)
    for obj in f.by_type('IfcMember'):
        ps=get_psets(obj).get('Pset_BracedFrame')
        if not ps:continue
        ref=ps['Reference'];axis,*data=frame_map[ref]
        observed=[ps[s]/304.8 for s in ('WallLine','BayFrom','BayTo')]+[ps['RoofLevelStiffness']]
        check(ps['FrameDirection']==axis and all(math.isclose(x,y,abs_tol=1e-5) for x,y in zip(observed,data)),'frame conflict')
        counts[ref]+=1
    check(counts and all(v==2 for v in counts.values()),'incomplete bracing')
    for obj in f.by_type('IfcBuildingElementProxy'):
        ps=get_psets(obj)['Pset_RoofObstruction']
        check(math.isclose(ps['HeightAboveRoof']/304.8,d['obstacles'][ps['Reference']][-1],abs_tol=.001),'obstruction height')
    fy=number(a.text,r'Fy = ([\d.]+) ksi')
    fu=number(a.text,r'Fu = ([\d.]+) ksi')
    omega=number(a.text,r'bending safety factor is Omega_b = ([\d.]+)')
    check(omega==number(c.text,r'bending safety factor of Omega_b = ([\d.]+)'),'gravity safety factor')
    head=number(a.text,r'd_head = ([\d.]+) in')
    coeff=number(a.text,r'Pnov = ([\d.]+) d_head')
    t={int(r[0]):val(r[1]) for r in a.grids(1)[0][1:]}
    sn={int(r[0]):val(r[-1]) for r in a.grids(1)[0][1:]}
    qs={r[0]:val(r[2]) for r in a.grids(5)[1][1:]}
    buck={int(g):val(q) for g,q in zip(*[r[1:]for r in a.grids(3)[0]])}
    ref=re.search(r'reference combination (\d+) gage, (\d+)/(\d+) support pattern, (\d+) (\S+) sidelap connectors .*?Sn = ([\d.]+) plf and G. = ([\d.]+) kip/in',a.text)
    g0,w,n0,ns0=map(int,ref.groups()[:4])
    d.update(cover=w/12,head=head,fy=fy,fu=fu,omega_b=omega,pull_factor=coeff,qs=qs)
    d['screw']=re.search(r'fastener for .*? is the ([A-Z]+-\d+) self-drilling',a.text)[1]
    # Use the printed laws as independent checks on table indexing and units.
    for m in d['profiles']:
        g=m['gage'];dx=p['pitch'][0];ratio=t[g]/t[g0];n=m['n']/n0
        check(m['pattern'].split('/')[0]==str(w) and dx*12/(m['ns']+1)<=d['spacing'],'support or spacing')
        factor=(m['ns']-ns0)*qs[m['connector']]/qs[ref[5]]
        shear=min(round(float(ref[6])*ratio**.85*n**.55*(1+.28*factor)),buck[g])
        stiff=round(float(ref[7])*ratio**.90*n**.45*(1+.35*factor),1)
        pull_over=round(1000*coeff*head*t[g]*fu)
        capacity=round(1000*fy/omega*sn[g]/(dx**2*12/10))
        check(stiff==m['G'] and math.isclose(shear*d['phid'],m['shear']),'diaphragm table')
        check(capacity==m['gravity'] and math.isclose(d['phit']*pull_over*m['n']/(dx*d['cover']),m['uplift']),'support table')
        m.update(pnov=pull_over,nominal=shear,t=t[g],Sn=sn[g],buck=buck[g])
    return d

def critical(p,d,zones):
    """Find the shortest uninterrupted run in each row and the available lap footprint."""
    dx,dy=p['pitch']
    runs=[]
    for j in range(round(p['height']/dy)):
        active=sorted((a,c,g)for _,a,b,c,e,g,*_ in zones if b<=j*dy<e)
        merged=[]
        for a,c,g in active:
            if merged and merged[-1][1:]==(a,g):merged[-1]=(merged[-1][0],c,g)
            else:merged.append((a,c,g))
        runs.extend((c-a)/dx for a,c,g in merged)
    check(min(runs)>=3,'short run needs a different catalogue basis')
    return int(min(runs))

def add_sources(rows,p,d,detail,main,lat,cat):
    def log(doc,clause,x,scope):rows.append([doc,clause,str(x),scope])
    def req(c,x,s):log(main,c,x,s)
    def guide(c,x,s):log(cat,c,x,s)
    b=d['basis']
    req('1.2','UFC modifications govern','Load basis')
    req('2.1','Risk Category III','Wind, snow and seismic')
    req('2.2','Site-specific value on a Risk Category II basis','Apply snow importance once')
    req('3.1','Curbs on reinforced framing','Exclude operating weights from the uniform deck load')
    req('4.1',f"Lo = {b['LR_PSF']:g} psf",'Ordinary flat roof')
    req('4.2',f"Panel tributary area {d['cover']*p['pitch'][0]:g} sq ft",'No tributary reduction')
    req('5.5.1','Current equipment plan and model','Obstruction positions and heights')
    req('6.1',f"Kzt = {d['wind']['Kzt']:g} and Ke = {d['wind']['Ke']:g}",'Velocity pressure multipliers')
    for title,coef in zip(['corner','perimeter','inner band','field'],d['net_gc']):
        req('Table 6-2',f"Net coefficient {-coef:g}",title+' suction')
    req('6.2.4','Envelope all intersected pressure regions','Worst attachment demand')
    req('7.2.1','Balanced snow only on gross area','Exclude local drifts from inertia')
    req('8.1','D + Lr or D + S on ASD basis','Gravity strength and bearing')
    req('8.1','LRFD for diaphragm and attachment','Shear and uplift')
    req('9.3',f"Storey drift limit {d['drift_limit']:g} times height",'Frame displacement')
    req('10.1',f"Omega_b = {d['omega_b']:g}",'Allowable bending')
    req('10.6','Three spans wherever possible','Continuity between framed voids')
    log(lat,'2.3','Split reaction at column lines','Brace support location')
    log(lat,'2.4','Extend one bay each side','Drag strut extent')
    for k,(axis,line,x,y,stiff) in enumerate(d['frames']):
        log(lat,'Table 3-1',f"{axis} wall at {line:g} ft, bay {x:g} to {y:g} ft, k = {stiff:g} kip/in",'Bay spring before end split')
    log(lat,'4.2','Half on each wall normal to force','Wind line load')
    log(lat,'5.3','Tributary plan area','Seismic lumping')
    log(lat,'Table 5-2',f"Total {d['seismic_dead']:g} psf",'Uniform dead weight')
    log(lat,'6.4','Use the stiffness of the selected connection','Shear panels')
    log(lat,'7.1','Axial framing plus panel shear and frame springs','In-plane equilibrium')
    log(lat,'8.2','Envelope axial force on perimeter parallel to span','Chord output')
    guide('3.1',f"Fy = {d['fy']:g} ksi and Omega_b = {d['omega_b']:g}",'Bending capacity')
    guide('5.1','Pair nominal shear and shear stiffness at the same connection','Diaphragm model')
    guide('5.2','Round shear to whole plf and stiffness to 0.1 kip/in','Reconstruct table entries')
    guide('5.3','Cap nominal shear by the panel buckling limit','Strength check')
    guide('6.1',f"{d['screw']} head diameter {d['head']:g} in",'Deck to steel')
    guide('6.4','Button punches restricted to thinner sheet grades per the table','Connector compatibility')
    guide('7.3','Complete supports before side joints','Installation order')
    guide('7.4',f"Steel at least {d['thickness_min']:g} in, bearing at least {d['bearing_min']:g} in",'Substrate qualification')
    log('Joist and Joist Girder Schedule','Joists',f"Top chord {d['joist_t']:g} in, available width {d['seat']:g} in",'Schedule minima by bay')
    log('Joist and Joist Girder Schedule','Notes N2','Shared bearing at sheet laps','Review overlap geometry')
    log('S-501','Note B',f"{d['cover']*12:g} in cover and {d['bearing_min']:g} in end bearing",'Continuous span layout')
    log('S-101','Note 7','Frame every opening','Physical deck termination')
    log('CP-RD-2026','Notes 3 and 4','Cover width times span defines one connection line','Bill of materials')
    log('CP-RD-2026','Note 5','Separate setup charges for zones, rectangles, gages and patterns','Installed cost')
    rates=openpyxl.load_workbook(one('project/*procurement/*Cost*.xlsx'),read_only=True,data_only=True)
    used={v['m']['gage'] for v in detail}
    con={v['m']['connector'] for v in detail}
    for item,unit,price,_ in rates['Rates'].values:
        if isinstance(price,(float,int)) and ('Support' in item or any(str(g)+' gage'in item for g in used) or any(t in item for t in con)):
            log('CP-RD-2026','Rates',f"{price:.2f} {unit}",item)
    for item,unit,price,_ in rates['Indirects'].values:
        if isinstance(price,(float,int)):log('CP-RD-2026','Indirects',f"{price:g} {unit}",item)
    for connector in sorted(con):
        guide('Table 6-2',f"{connector}, Qs = {d['qs'][connector]:g} lb",'Selected sidelap resistance input')
    for g in sorted(used):
        m=next(v['m'] for v in detail if v['m']['gage']==g)
        guide('Table 2-1',f"t = {m['t']:g} in, negative modulus {m['Sn']:g} cubic inches per foot",f'Gage {g} bending and pull-over')
        guide('Table 5-0',f"Nominal limit {m['buck']:g} plf",f'Gage {g} buckling')
    check(len(rows)<=150,'register overflow')

def performance(p,d,ch,detail,cases):
    lines=['','## Limits and handoff','',
        'Benchmark only. Hold for bearing, opening framing and installation review.',
        f"Steel under the support screw measures {d['joist_t']:g} in against a catalogue minimum of {d['thickness_min']:g} in. Each sheet requires {d['bearing_min']:g} in bearing. Two sheet ends sharing {d['seat']:g} in require at least {d['overlap']:g} in overlap by geometry. A butt joint does not qualify. Confirm the actual lap detail and pull-out resistance before release.",
        f"Shortest uninterrupted same-gage run is {ch['shortest']} spans. Specify continuous sheets across pattern changes. Avoid short residual sheets. Verify cutting lengths and lap locations independently.",
        'Deck limits follow the omitted grid cells. Terminate on framing, including at the actual edges within those cells. The void outlines and dashed exclusion limits differ. No added stiffness is claimed for unquantified opening trim. Confirm local transfer, trim sections and the unsupported offsets before release.',
        'Construction-load magnitude has not been established. Bare-deck erection deflection remains open.',
        '', '## Load path by case','',
        'Deflections are relative to the interpolated wall motion. Absolute travel is shown separately. Each row uses one load vector for drift, distortion, brace balance and classification. The ratio divides distortion by the classification multiplier times mean drift. An excess in any vector makes its case flexible.',
        '', '|Case|e/B|Applied kip|Brace kip|Relative in|Mean drift in|Ratio|Absolute in|Chord kip|Collector kip|',
        '|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|']
    for k,c in cases.items():
        for q in c['pairs']:
            lines.append(f"|{k}|{q['ecc']:+.2f}|{q['applied_kip']:.4f}|{q['reaction_kip']:.4f}|{q['dd']:.4f}|{q['drift']:.4f}|{q['ratio']:.4f}|{q['absolute']:.4f}|{q['chord']:.3f}|{q['collector']:.3f}|")
    cc,lc=d['splices']
    lines.extend(['',f"Chord and collector splice limits are {cc:g} and {lc:g} kip. S10 covers amplified X collectors only. The separate Y collector envelope after amplification is {d['omega']*cases['S08']['collector']:.3f} kip. Chords remain unamplified.",
        f"The maximum individual support movement is {max(q['drift_max'] for v in cases.values() for q in v['pairs']):.3f} in. The storey limit is {d['drift_limit']*12*d['site_height']:.3f} in. The diaphragm distortion limit is {d['inplane_limit']:g} in. Confirm the movement reference and behaviour of the interrupted panels.",
        '', '## Attachment checks',''])
    for v in detail:
        m=v['m'];L=p['pitch'][0];b=v['loads']
        lines.append(f"- {v['id']} uses {d['screw']} at every support. Place intermediate connectors at {12*L/(m['ns']+1):.2f} in, maximum {d['spacing']:g} in. Unfactored pull-over is {m['pnov']:g} lb per screw on {d['cover']*L/m['n']:.3f} sf. Nominal shear {m['nominal']:g} plf gives {m['shear']:.1f} plf design. End reaction 0.4 wL is {0.4*b['total']*L:.1f} lb/ft against {m['bearing']:.0f} lb/ft.")
    lines.extend(['','## Installed cost in USD',''])
    for item,amount in ch['cost_parts'].items():lines.append(f'- {item} = {amount:,.2f}')
    return ('\n'.join(lines)+'\n').encode()

def price(d,ch,area,n,connectors):
    rates=openpyxl.load_workbook(one('project/*procurement/*Cost*.xlsx'),read_only=True,data_only=True)
    rows=[(a,r)for a,_,r,_ in rates['Rates'].values if isinstance(r,(int,float))]
    def rate(label):
        amount,=[r for a,r in rows if label in a]
        return amount
    costs={'Deck':sum(rate(str(g)+' gage')*v for g,v in area.items()),'Support':n*rate('Support'),
           'Sidelap':sum(rate(k)*v for k,v in connectors.items())}
    for kind,num in [('rectangle',len(ch['regions'])),('gage',len(area)),('zone',len(ch['profiles'])),
                     ('pattern',len({(m['pattern'],m['connector'],m['ns'])for m in ch['profiles']}))]:
        costs[kind+' setup']=d['fees'][kind]*num
    check(abs(sum(costs.values())-ch['cost'])<.005,'installed cost mismatch')
    ch['cost_parts']=costs

"""Prepare the project basis, calculation ledger and single-clause traceability log."""
from wire_solve import stats
import json
EDS='EDS-26 Rev 4'
POWER='UFC 3-501-01 (27 Nov 2024)'
INDOOR='UFC 3-520-01 (16 Jan 2025)'
VENDOR='Cascadia Wire Engineering Data Section 4, issue 2026-1'
TEMP='M-501-C'
GEO='GEO-4210-T'
PRICE='Cascadia Wire price list 2026'
def ledger(d,p):
    q=[['line','quantity','unit','material_usd','labor_usd','amount_usd']]
    sums={'conductor':0.,'termination':0.,'raceway':0.}
    base=[0.,0.]
    for k in d.lines:
        for cat,part,count,unit,m,l in p.lines[k].lines:
            q.append([cat+' '+part,count,unit,m,l,round(m+l,6)])
            sums[cat]+=m+l
            if cat=='conductor':base[0]+=m;base[1]+=l
    if p.bulk:
        m,l=[round(-t*d.stock.discount,6) for t in base]
        sums['conductor']+=m+l
        q.append(['Campus quantity discount',100*d.stock.discount,'%',m,l,round(m+l,6)])
    m,l,t=[round(sum(x[i] for x in q[1:]),6) for i in (3,4,5)]
    assert abs(m+l-p.cost)<.0001 and abs(t-sum(sums.values()))<.0001
    sums.update(material=m,labor=l,total=t)
    q.append(['Total',1,'package',m,l,t])
    return q,{k+'_usd':round(v,6) for k,v in sums.items()}
def book(d,p):
    q,cost=ledger(d,p)
    e=d.env;u=d.rules
    bulk=stats(p)
    heat={k:round(a.rise,6) for k,a in p.lines.items() if a.ducts}
    ducts={k:list(a.ducts) for k,a in p.lines.items() if a.ducts}
    front=[['parameter','value','unit','source_document','clause'],
        ['outdoor_design_dry_bulb_c',e.high,'C','NOAA daily normals 1991-2020','DLY-TMAX-NORMAL'],
        ['roof_ambient_c',e.roof,'C',EDS,'5.4'],
        ['earth_ambient_c',e.earth,'C',EDS,'5.3.2'],
        ['soil_thermal_resistivity_k_m_w',e.soil,'K m/W',GEO,'2.2'],
        ['encasement_thermal_resistivity_k_m_w',e.concrete,'K m/W',GEO,'2.3'],
        ['solar_irradiance_w_m2',e.solar,'W/m2',EDS,'5.4'],
        ['load_factor',1.,'ratio',POWER,'3-2.3.3'],
        ['termination_allowance_ft',u.allowance,'ft/end',EDS,'4.2.4'],
        ['vd_start_point','T-1 secondary lugs','node','WRPU-2026-0412','ownership boundary'],
        ['vd_limit_feeder_pct',u.maxfeeder,'%',POWER,'3-2.7'],
        ['vd_limit_branch_pct',u.maxbranch,'%',POWER,'3-2.7'],
        ['vd_limit_total_pct',u.maxtotal,'%',POWER,'3-2.7'],
        ['mutual_heating_rise_k',max(heat.values()),'K',EDS,'5.3.4'],
        ['tray_sum_od_in',bulk['tray_in'],'in',EDS,'6.3.2'],
        ['distinct_large_sizes',bulk['used_sizes'],'count',EDS,'3.4.2'],
        ['ampacity_basis','Engineering supervision under NFPA 70 Article 310. Heat balance and Neher-McGrath in duct banks.','method',EDS,'5.1'],
        ['native_soil_rejected',e.native,'K m/W',GEO,'2.1'],
        ['total_usd',cost['total_usd'],'USD','P-4210 unit price book 2026','Basis']]
    assignment=[['circuit','set','duct']]+[[k,i,name] for k in sorted(ducts) for i,name in enumerate(ducts[k],1)]
    data=dict(codes_of_record=dict(nfpa70_edition=u.nec,ibc_edition=u.ibc,adopted_by='UFC 1-200-01 Change 4 via UFC 3-501-01 and G-001',
        precedence='Most restrictive applicable limit governs.'),
        environment={r[0]:r[1] for r in front[1:7]},sources={r[0]:r[3]+' '+r[4] for r in front[1:7]},
        voltage_drop=dict(start_point=front[9][1],transformer_reset=False,feeder_chain_pct={k:round(p.chain[k],6) for k,r in d.lines.items() if r.feeder},
            branch_limit_pct=u.maxbranch,total_limit_pct=u.maxtotal),cost=cost,duct_assignment=ducts,mutual_heating_rise_k=heat)
    data['sources']['earth_ambient_c']+=' using NOAA DLY-TAVG-NORMAL'
    return dict(front_sheet=front,duct_assignment=assignment,cost_ledger=q),data
def register(d,p):
    e=d.env;u=d.rules
    svc=next(r for r in d.lines.values() if r.service)
    table=[['req_id','document','clause','requirement','value','unit','kind','applies_to','resolution']]
    def add(doc,clause,rule,x,unit,scope,action,kind='HARD'):
        table.append(['R%03d'%len(table),doc,clause,rule,x,unit,kind,scope,action])
    def own(*xs):add(EDS,*xs)
    def power(*xs):add(POWER,*xs)
    def interior(*xs):add(INDOOR,*xs)
    for a,n,code in [(u.nec,3,'NFPA 70'),(u.ibc,2,'IBC')]:
        add('G-001','Note '+str(n),code+' edition',a,'edition','All','Apply UFC 1-200-01 adoption on the design date.')
    own('1.1','Conflicting design limits','most restrictive','rule','All','Use the tighter obligation.')
    own('1.2','Controlling design standard',4,'revision','All','Discard earlier revision.')
    add('26 05 19','1.3','Cable basis','Cascadia Wire','vendor','All','Use section 4 data for R, X, size and thermal checks.')
    own('2.1','Continuous feeder load multiplier',125,'%','Feeders','Test load and device floor independently.')
    own('2.1','Branch circuit minimum capacity','device rating','A','Lighting, receptacle and appliance','Use the branch device as the floor.')
    own('2.1.1','Inrush-rated circuits',125,'%','Motors, drives, pumps and transformer','Use nominal equipment current without breaker floor.')
    own('2.2','Service capacity at main bus',svc.demand,'A',svc.id,'Use switchboard bus from equipment schedule.')
    power('3-2.7.4.2','Drop origin','T-1 secondary lugs','node','All','Carry losses past the LV transformer.')
    for val,name in [(u.maxfeeder,'feeder chain'),(u.maxbranch,'branch'),(u.maxtotal,'total at load')]:
        power('3-2.7','Maximum '+name+' voltage drop',val,'%',name,'Check selected path from the source.')
    power('3-2.7.4.3.1','Device capacity',100,'%','Service and ordinary feeders','Use nominal rating for voltage drop.')
    power('3-2.7.4.3.2.a','Primary loss adder',round(u.loss*100,3),'%','Transformer primary','Scale rated primary current.')
    power('3-2.7.4.3.2.a','Secondary load','nominal kVA','kVA','Transformer secondary','Derive current from equipment rating and nominal voltage.')
    for suffix,scope,basis in [('b','Motors','FLA'),('c','Air conditioning','rated load'),('d','Drives','maximum input'),('e','Elevators','FLA')]:
        power('3-2.7.4.3.2.'+suffix,'Drop load basis',basis,'A',scope,'Apply branch limit to equipment feeder.')
    power('3-2.7.4.3.3.b','Receptacle demand',80,'%','Receptacles','Use device capacity fraction.')
    power('3-2.7.4.3.3.a','Lighting drop load','connected','A','Lighting','Apply full load at end of line.')
    for what,value in [('locked rotor',15),('running',5)]:own('4.6.3',what+' drop limit',value,'%','Fire pump','Check with upstream loss included.')
    own('3.1','Phase insulation','XHHW-2','type','All','Use 90 C wet and dry insulation.')
    interior('3-6.3.1','Minimum conductor size','12','AWG','All','Filter catalogue.')
    interior('3-6.3.1','Smallest allowed aluminium','4','AWG','All','Use copper at smaller sizes.')
    own('3.3','Maximum size per terminal','listed lug size','size','All','Restrict each load to procured termination.')
    own('3.3','Set cap','listed terminals','count','All','Reject sets exceeding lug count.')
    own('3.4.2','Distinct sizes above #1',u.stock_limit,'count','All','Couple stock across the entire package.')
    own('3.4.4','Maximum parallel sets',6,'count','All','Bound every set count.')
    own('3.4.4','Minimum parallel conductor','1/0','AWG','Parallel','Exclude smaller sizes.')
    own('4.2.4','Terminal length at each end',u.allowance,'ft','All','Add twice to plan and riser then round up.')
    add('E-618','Vertical run schedule','Include total rise and drop','scheduled rise','ft','All','Join by circuit designation.')
    own('5.1','Ampacity method','engineering supervision','method','All','NFPA 70 Article 310 heat balance.')
    own('5.2','Raceway correction basis',90,'C','Interior','Correct for ambient before lug cap.')
    interior('3-6.3.2','Ambient minimum',u.ambient_floor,'C','Interior','Take route maximum above floor.')
    for t,s in [(e.cavity,'Ceiling cavity'),(e.plant,'Mechanical and fire pump rooms')]:
        add(TEMP,s,'Ambient maximum',t,'C',s,'Take hottest applicable space.')
    own('5.3','Underground ampacity','Neher-McGrath','method','Duct banks','Sum insulation, duct, earth and envelope terms.')
    power('3-2.3.3','Underground load factor',100,'%','Duct banks','Include every loaded neighbour.')
    own('5.3.4','Adjacent heat source','connected load per set','A','Duct banks','Reflect each duct in grade.')
    for clause,x,role in [('2.2',e.soil,'backfill'),('2.3',e.concrete,'encasement')]:
        add(GEO,clause,role+' thermal resistivity',x,'K m/W','Duct banks','Use installed material in heat path.')
    own('5.3.2','Earth ambient',round(e.earth,5),'C','Duct banks','Compute annual daily mean plus three kelvin.')
    own('5.4','Outdoor design temperature',e.high,'C','Exterior','Round highest normal maximum upward.')
    own('5.4','Roof ambient',e.roof,'C','Tray','Apply roof allowance to design day.')
    own('5.4','Incident solar flux',e.solar,'W/m2','Tray','Include sunlight gain and tray grouping.')
    own('5.5','Termination at 100 A and below',60,'C','All','Cap against listed lug if lower.')
    own('5.5','Termination above 100 A',75,'C','All','Cap against listed lug if lower.')
    own('5.6','AC resistance reference',75,'C','All','Use material table with appropriate reactance.')
    own('5.7','Ground material','copper','material','All','Provide a copper ground in each set.')
    own('5.7','Ground base','upstream protection','A','All','Read each device rating before scaling the copper ground.')
    own('5.7','Service ground basis',svc.oc,'A',svc.id,'Read the main protective device instead of the bus rating.')
    own('5.7','Phase reference','ampacity alone','method','All','Find the smallest permitted phase size at installed thermal conditions before drop screening.')
    own('5.7','EGC upsizing','circular mil ratio','ratio','All','Scale from device-based ground when increasing phase size.')
    own('6.1','Conduit fill limit',40,'%','Raceways and ducts','Count phase and equipment ground.')
    own('6.1','Jam ratio exclusion','2.8 to 3.2','ratio','Three-wire installations','Reject this diameter range.')
    add(VENDOR,'4.4','Minimum conduit trade size','reference trade','in','Interior','Raise trade size when fill requires.')
    add('E-619','Duct position tables','Available ducts','AVAILABLE','status','Duct banks','Exclude reserve positions.')
    add('26 05 33','2.3','Tray usable width',e.width,'in','Roof','Use usable width in the fill test.')
    own('6.3.2','Maximum tray usage',90,'%','Roof','Total cable diameters include grounding.')
    add(PRICE,'Campus quantity break','Discount threshold',d.stock.threshold,'ft','Conductor ledger','Include ground footage.')
    add(PRICE,'Campus quantity break','Installed discount',d.stock.discount*100,'%','Conductor ledger','Apply to wire material and labour only.')
    return dict(Register=table)


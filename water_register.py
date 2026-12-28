"""Requirements for a commissioning simulation, grouped by the authority controlling each decision."""
from water_book import *
def register(root,data,fleet,opt):
    out=[]
    def add(doc,clause,rule,value,scope='C1-C8'):
        out.append(dict(id=f'R{len(out)+1:03}',document=doc,clause=clause,requirement=rule,value=value,items_bound=scope))
    def block(doc,rows):
        for l in rows.strip().splitlines():add(doc,*l.split('|'))
    block(S,"""
1.1|Closed service, stricter requirement controls|closed PCW
1.2|Use adopted treatment criteria|UFC 3-230-13 March 2023
1.2|Use adopted hydraulics|DOE-HDBK-1012/3-92
1.2|Apply pretreatment and hazard communication|40 CFR 403 and 29 CFR 1910.1200
1.5|Record witnessed tests, gate evidence and discharges|CX-03 per circuit
1.6|Normalize each governing margin|5 constraint classes
3.2|Density at design temperature|62.30 lbm/ft3 at 68 F
3.2|Viscosity for friction|1.08e-5 ft2/s
3.2|Water mass for dosing|8.34 lb/gal
3.2 a|Equal parallel leg shares|Q / leg count
3.2 b|Solve Colebrook-White, laminar exception|64/Re below 2000
3.2 c|Add equivalent fittings length|sum(L/D) times diameter
3.2 d|Add main, lift, retained equipment and temporary losses|1 leg main, losses per skid at Q/skids
3.2 e|Parallel units use equal flow at common head|no head addition
3.2 f|Respect curve domain|no extrapolation
3.3|Initial displacement minimum|1 full flush volume
3.3 a|Apply suspension floor on every leg|3.28 ft/s
3.3 b|Plate or cold plate service minimum|4 ft/s
3.3 b|Other service project minimum before UFC override|2 ft/s
3.3|Maintain design flow and log slowest segment|initial, clean, rinse
3.4|Cleaner charge on system including isolated equipment|VD-06 gal per 1000 gal
3.4|Polymer active residual at cleaning|4.5 ppm
3.4|Occupied cleaning contact and basket service|24 h, clean at drain
3.4|Protect all bypassable devices|fit all scheduled spools
3.5|Paragraph controls metallurgy over selection table|closed system, polysilicate
3.5|System volume passivation with copper protection|14 days, TTA where wetted
3.6|Rinse decay, acceptance in whole flush volumes|ceil(log((C0-Cmk)/(0.1 Cmk))/eta)
3.6|Mixing for coil or manifold bank|0.45
3.6|Mixing for other circuits|0.62
3.6|Use one complete receiver volume after donor passes|at most 1 each way, donor at least as large
3.7|Release only conforming, metered batches|MH-14 or permitted haul
3.8|Retain if maintenance at least passivation target|RETAIN_AND_TOP_UP
3.8|Report absolute target and dose increment|control overlapping pH bands, recirculate 30 min
3.9|Hydro if owed, initial and chemical stage balance|1 Vf each in and out
3.9|Rinse draw and release|draw (n-c)Vf, release (n-1)Vf minus transferred volume
3.9|Charge and film hold require no fresh draw|0 gal
3.9|Final top up remains in system|Vs minus Vf, no discharge
3.9|Midnight allocations follow occupied time|prorate by day
3.10 a|Unit hire split by hours held|24 h calendar blocks
3.10 b|Crew charge split by attended time, exclude hold and standby|12 h shifts
3.10 b|Occupied minima must exclude idle gaps|passes at flow, 24 h contact, 336 h film, charge or fill plus 0.5 h
3.10 c|Use single weighted cost of all supply|USD per gallon
3.10 d|Price disposal by route|meter or tanker
3.10 e|Round purchases up separately|whole packs per dosing row
3.10 f|Include test pump, filtration, transfer tank in mobilisation|no separate charge
""")
    block('23 21 16',"""
2.1|Permanent pipe classes|A53 steel or galvanized, B88 Type L copper
2.2|New carbon steel roughness|0.00015 ft
2.2|Galvanized roughness|0.0005 ft
2.2|Copper roughness|0.000005 ft
2.2|Lay-flat hose roughness|0.0008 ft
2.4|Weakest component governs over 300 psig pipe rating|150 psig assembled maximum
3.3|Operating pressure multiplier and minimum|1.5 x 85 psig, at least 125 psig
3.3|Hydro pressure limited by assembly|127.5 psig
3.3|Witness with no loss or visible leakage|120 minutes minimum
3.3|Only test outstanding circuits before cleaning|no duplicate accepted hydro
""")
    block('01 91 13',"""
1.3|Require filed evidence with accepted test|chart and CX-02
1.3|Record against milestones|CX-01 and CX-03
1.7|Coordinate site utilities and staffing|2 crews maximum
1.9|Close logged deficiencies|before functional testing
""")
    block('DOE-HDBK-1012/3-92',"""
HT-03 Continuity Equation|Calculate velocity from inside area|v=Q/A
HT-03 Eq. 3-7|Compute Reynolds number|vD/nu
HT-03 Head Loss|Darcy loss, fittings as equivalent pipe|f(L/D)v^2/(2g)
HT-03 Centrifugal Pumps in Parallel|Check heads at individual flows|common discharge head
""")
    block(UFC,"""
5-3.7|Suspension velocity|3.28 ft/s
5-3.7|Active dispersant for suspension|4-5 ppm
5-7.3.2.2 b|Occupied cleaner circulation|24 hours
5-7.3.2.2 c|Drain and flush, service all strainers|each drain
5-7.3.2.2 d|Circulate before taking sample|30 minutes
5-7.3.2.2 e|Rinse clarity and suspended solids|match makeup while circulating
5-7.3.2.2 e|Conductivity tolerance|10 percent
5-7.3.2.2 e|Makeup pH tolerance|0.3 pH units
5-7.3.2.2 e|pH window|7.5-8.5
5-7.3.2.4|Use film formation tables|5-14 and 5-15
Table 5-14|Copper passivation TTA|10-20 ppm
Table 5-14|Azole film pH|6.5-7.9
Table 5-14|Azole film period|14-21 days
Table 5-15|Polysilicate passivation as SiO2|40-50 ppm
Table 5-15|Film pH for polysilicate|7.5-8.5
Table 5-15|Polysilicate film period|14-21 days
6-2.2.5|Wetted aluminium compatible under close pH control|polysilicate-azole below 250 F
6-2.2.5|Soften treatment makeup above hardness trigger|250 ppm as CaCO3
6-2.2.5|Maintenance polysilicate as SiO2|80-100 ppm
6-2.2.5|Maintenance pH|7.5-8.9
6-2.2.5|Minimum TTA for wetted copper|10 ppm
6-2.2.5|Measure pH and inhibitor|monthly
Table 6-3|Total aerobic bacteria|less than 1000 CFU/mL
""")
    block('SW-01',"""
1|Metered allocation|62000 gal/day
1|Metered rate|6.20 USD/kgal
2|Potable tanker maximum|30000 gal/day
2|Potable tanker rate|19.80 USD/kgal
2|Normal combined daily maximum|92000 gal
2|Split midnight activity|by hours
3|Fleet cap, no sharing at an instant|2 FS-600 and 1 FS-1200
3|Crew shift cost|820 USD per 12 hours
3|Concurrent crew cap|2
""")
    block('SI-04',"""
1|Meter on days 2 and 3|31000 gal/day
2|Meter on day 6|0 gal/day
3|Trucked entitlement during outages|30000 gal/day
""")
    add('SI-05','1','Large skid earliest service','48 h','FS-1200-A')
    block('SW-02',"""
Results|Unsoftened makeup hardness|288 mg/L as CaCO3
Results|Makeup pH|7.6
Results|Makeup conductivity|615 uS/cm
Results|Chloride|505 mg/L
Results|Sulfate|355 mg/L
Results|Suspended solids|less than 1 mg/L
Results|Turbidity|0.3 NTU
Notes 2|Trucked supply has same analysis|same source
""")
    block(PERMIT,"""
2|Cumulative permit volume|500000 gal
2|Sewer tariff|9.40 USD/kgal
3 Local Limits|Minimum instantaneous pH|6.0
3 Local Limits|Maximum instantaneous pH|9.0
3 Local Limits|Maximum instantaneous temperature|104 F
3 Local Limits|Total Mo|0.5 mg/L
3 Local Limits|Total zinc|1.0 mg/L
3 Local Limits|Total copper|1.0 mg/L
3 Local Limits|TSS|300 mg/L
3 General Conditions|Sample before release, record volume pH and temperature|all batches, POTW only
""")
    add('RFI-031','Response','Only metered sanitary sewer','MH-14')
    add('RFI-031','Response','Permitted vacuum tanker removal','168 USD/kgal')
    add('RFI-022','Response','Confirm galvanized riser','hot dip galvanized with break tank','makeup and fill')
    add('C-101','Yard pad','Stage tanker at yard only','YARD')
    add('C-101','SF-1','Overnight softener regeneration',str(int(opt['buffer']['capacity_grains']))+' grains')
    add('C-101','SV-2','Unblended soft outlet on meter','under 20 mg/L as CaCO3')
    for item in list(rows(next(root.glob('commissioning/CX-01*'))))[1:]:
        add('CX-01',item['A'],item['B'].split(',')[0],item['C']+' days')
    for tag,s in fleet.items():
        doc='VD-01' if tag.startswith('FS-600-') else 'VD-02'
        for section,title,x in [('Performance','Curve flow cap',str(s['curve'][-1][0])+' gpm'),('Electrical and Mechanical','Connected load',str(s['kw'])+' kW'),
          ('Rental','Per calendar day',str(s['rate'])+' USD'),('Performance','Linear interpolation of gpm and ft',str(s['curve']))]:
            add(doc,section,title,x,tag)
    for w in list(rows(next(root.glob('site/SW-04*'))))[1:]:
        for doc,cl in [('SW-04','Available kW'),('E-701','Temporary panel')]:add(doc,cl,'Simultaneous load',w['F']+' kW',w['B'])
    block('VD-05',"""
Temporary basket strainer|Screen per discharge|40 mesh, 380 micron
Temporary basket strainer|Clean design drop|11 ft at 600 gpm, quadratic
Temporary basket strainer|Removal before turnover|TM-4
Temporary lay-flat hose|Combined run each|300 ft
Temporary lay-flat hose|Skid hose inside diameters|4.026 in or 7.981 in
Note 1|Temporary maximum pressure|150 psig
Note 2|Clean baskets|each drain
""")
    add('VD-03','Cleaning and commissioning 2','Protect plate packs with spool','bypass','PHE')
    add('VD-04','Chemical compatibility 1','Aluminium-compatible chemistry and pH control','7.0-8.5','aluminium cold plates')
    add('VD-04','Chemical compatibility 2','Construction isolation','bypass','plate manifolds')
    add('VD-04','Chemical compatibility 4','Dry fins excluded from wetted inventory','copper','fan wall')
    block('VD-06',"""
Note 1|No fractional purchases|whole packages
Note 2|Lead from receipt|calendar days
Note 3|Spent alkaline conductivity, pH|2600 uS/cm, 8.4
Note 3|Spent neutral conductivity, pH|2150 uS/cm, 8.1
Note 3|Neutral spent on galvanized|5.5 mg/L Zn
Note 3|Spent on copper pipe, alkaline and neutral|3.4 and 1.6 mg/L Cu
Note 4a|Cleaner volumetric, inhibitors by mass|system gallons
""")
    for code,q in products(root).items():
        if q['C'] not in ('cleaner','dispersant','azole') and q['D']!='SiO2':continue
        add('VD-06',code,'Application basis',q['M'] if q['C']=='cleaner' else f"{q['E']}% {q['D']}, {float(q['F']):g} lb/gal")
        add('VD-06',code,'Package, price, delivery',f"{q['H']} gal, {q['J']} USD, {q['K']} days")
    for k,r in data.items():
        add('CX-02','Hydrostatic Test Record','Reconcile pressure chart','test' if r['needs_hydro'] else 'accepted',k)
        add('M-601','Pipe Schedule','Use actual ID, equal legs and fittings',r['duty']['limiting_line'],k)
        add('M-602','Isolation and Bypass Provision','Isolate equipped tags',','.join(r['duty']['bypass_assumption']) or 'no spool',k)
        add('M-603','Circuit Designation','Tie-in boundaries',r['location'],k)
        add(r['duty']['source'].split('_')[0],'High Point','Static lift',str(r['duty']['lift_ft'])+' ft',k)
    for item in list(rows(next(root.glob('schedules/M-602*RevC*'))))[1:]:
        add('M-602',item['A'],'Maximum drop, temperature, particle size',f"{item['H']} ft, {item['I']} F, {item['J']} micron",item['A'])
    for section,action in [('e','written programme, inventory, contractor coordination'),('f','labels and warning elements'),
       ('g','complete accessible safety data sheets'),('h','employee information and training')]:
        add('29 CFR 1910.1200','1910.1200('+section+')',action,'before exposure')
    add('VD-07','Section 2','Check corrosion and eye hazard classifications','DANGER or WARNING by product')
    add('VD-07','Section 4','Eyewash and quick drench within 10 s','15 minutes eye flush')
    add('VD-07','Section 8','Splash PPE','goggles, face shield, chemical gloves and apron')
    add('40 CFR 403','403.5(a)','Prevent pass through and interference','all batches')
    add('40 CFR 403','403.5(b)','Specific prohibitions including corrosion and heat','pH 5 floor, 40 C at POTW, local limits also apply')
    add(S,'3.3','Velocity in every leg serving plates or cold plates','4.0 ft/s')
    add(S,'3.3','Other service before suspension floor','2.0 ft/s')
    add(S,'3.6','Rinse endpoint taken while circulating','676.5 uS/cm')
    add(S,'3.6','Return control pH within both permitted readings','7.5-7.9')
    add(S,'3.9','Assigned final draw only for retained passivation','Vs - Vf')
    add(S,'3.10','Rental, attendance and supply period lengths','24 hour unit-day and 12 hour crew shift')
    add(UFC,'5-7.3.2.2','Contact, recirculation and rinse criteria','24 hours, 30 minutes, conductivity 10%, pH 0.3')
    add(UFC,'5-7.3.2.3','Use alternative calibrated formulation','VD-06')
    add(UFC,'6-2.2','Select chemistry by metallurgy and temperature','polysilicate-azole')
    add(UFC,'Table 6-1','Chilled makeup hardness below threshold','250 ppm as CaCO3')
    add(UFC,'Table 6-3','Sulfate reducing bacteria','undetectable')
    add(UFC,'6-2.3','Confirm microbiological compatibility before release','monthly monitoring')
    add('SW-02','Certificate of Analysis','Design supply baseline for both sources','615 uS/cm, 7.6 pH, 288 mg/L as CaCO3')
    add(PERMIT,'2 Authorized Volume','Sanitary connection for conforming batches','500000 gallons total at MH-14')
    add(PERMIT,'3 Other Terms','Incorporated limits at the authorized connection','6-9 pH, 104 F, Zn 1.0 and Cu 1.0 mg/L, Mo 0.5 mg/L')
    add(PERMIT,'General Conditions','Sample each batch and log before release','all discharges')
    add('C-101','Site logistics','Softener daily capacity before overnight regeneration','88000 grains as CaCO3')
    add('C-101','SV-2','No blending at outlet','all softened')
    add('VD-05','Temporary strainer and hose','Install one per skid, clean every drain and remove at TM-4','40 mesh, 380 micron')
    add('VD-06','Note 4a','Alkaline cleaner volumetric rate','1.5 gal per 1000 gal','CL-100')
    add('VD-06','Note 4a','Neutral cleaner volumetric rate','2.0 gal per 1000 gal','CL-210')
    add('VD-06','Note 3','Spent load in early rinses requires offsite haul','3.4 or 1.6 mg/L Cu, 5.5 mg/L Zn')
    for doc,rate in [('VD-01',430),('VD-02',790)]:
        add(doc,'Commercial','Daily unit rental',str(rate)+' USD')
        add(doc,'Electrical and Mechanical','Working envelope','180 F, 150 psig')
    add('SW-04','Temporary Power Availability','Coincident capacity by panel',', '.join(r['A']+' '+r['F']+' kW' for r in list(rows(next(root.glob('site/SW-04*RevB*'))))[1:]))
    add('CX-01','Turnover milestones','Close pressure, cleaning, film then final handoff','days 6, 22, 44, 47')
    add('40 CFR 403','403.5','Apply pretreatment prohibitions before connection','pH >= 5.0, POTW <= 40 C')
    add('29 CFR 1910.1200','1910.1200','Written HazCom programme, labeling, accessible SDS, training','paragraphs e, f, g, h')
    for product in ('CL-100','CL-210','PD-45','PS-330','TA-90'):
        add('VD-07',product,'SDS sections 2, 4 and 8','eye flush 15 minutes, drench within 10 seconds',product)
    return out

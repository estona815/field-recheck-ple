"""Project requirements indexed by live source and controlling provision."""
from pad_input import path

def register(f,pads):
    records=[]
    policy=next(iter(pads.values())).policy
    def add(doc,clause,req,value='see schedule',unit='-',kind='HARD',scope='All',decision='Applied'):
        records.append([f'R{len(records)+1:02d}',path(doc).name,clause,req,value,unit,kind,scope,decision])
    geo='3-220-01_Geo'
    dm='3-220-20'
    gec='GEC13'
    rc='EM_1110-2-2104'
    memo='combination_memo'
    earth='grading_and_groundwater'
    bom='Structural_Rev3'
    ground='Geotechnical_Data_Report'
    ahj='amendment_letter'
    kg='budget_proposal'
    spec='UFGS_03'
    rfi='RFI_log'
    occ=', '.join(sorted({p.info['occupancy_class']+' '+str(p.fs) for p in pads.values()}))
    add(geo,'Table 2-3','Minimum bearing factor of safety for buildings in soil',occ,'FS')
    add(geo,'2-4.7.1','Three capacity methods and net bearing check',3,'methods')
    add(geo,'2-4.7.1','Maximum total post-construction settlement',1,'in')
    add(geo,'2-4.7.1','Adjacent angular distortion ceiling','1/500','rad')
    add(geo,'2-4.7.1','Individual column footing minimum width',24,'in')
    add(geo,'2-4.7.1','Continuous minimum width and excess over wall','max(18,t+8)','in')
    add(geo,'2-4.7.7','Over 36 in use distributed reinforcement at both faces',.0015,'ratio',decision='Equal split with stricter total')
    add(geo,'2-4.7.7','For thick units use #4 or larger with spacing at most',12,'in')
    add(geo,'2-4.8.1','Minimum bearing depth',18,'in',decision='County frost requirement controls')
    add(geo,'2-4.8.1','Cost comparison of foundation options',2,'options')
    add(geo,'2-4.8.4','Use municipal frost depth',f['frost_depth_in'],'in')
    add(geo,'2-4.5.2','No exception for presumptive values',0,'exceptions')
    add(geo,'2-4.6.4','Derive vertical resistance by analysis','site specific')
    add(geo,'2-4.6.3','Sliding margin for retaining walls adopted as extra project screen',2,'FS',scope='Wall',decision='Conservative analogue')
    add(ahj,'Amendment 3','Current station AFI threshold for 30 or 42 inches',500,'F-days')
    add(ahj,'Amendment 3','County frost depth',f['frost_depth_in'],'in')
    add(ahj,'Amendment 4','No presumptive load bearing capacity','site analysis')
    add(f"{f['afi_product_period']}_rtp",next(iter(pads.values())).station,'Current 100-year air-freezing index',f['afi_100yr_F_days'],'F-days')
    add(dm,'Eq. 5-15','General bearing capacity under drained conditions','effective stress')
    add(dm,'Figure 5-6','Account for water in surcharge and unit weight down to D+B',62.4,'pcf')
    add(dm,'Table 5-2','Terzaghi bearing factors','soil friction angle')
    add(dm,'Table 5-5','Terzaghi correction factors','square and strip')
    add(dm,'Table 5-6','Meyerhof bearing factors','shape and depth')
    add(dm,'Table 5-8','Brinch Hansen bearing factors','shape and depth')
    add('EM_1110-1-1905','Eq. 4-1','Effective soil weight and surcharge in capacity','drained')
    add('EM_1110-1-1905','Eq. 4-2','Net ultimate pressure subtracts overburden','net')
    add(ground,'2','Effective parameters and pad elastic moduli by stratum','I, II, III','pcf, deg, ksf')
    add(ground,'2','Deduction for submerged weight',62.4,'pcf')
    add(ground,'3','Use paired site borings','two per line')
    add(ground,'4','Linearly interpolate contact, clamp outside pair and round',.1,'ft')
    add(ground,'5','Soil sulfate from Stratum I laboratory measurements','maximum per pad')
    add(ground,'6','Use water levels from civil record','stabilised')
    add(ground,'7','Preliminary pressure only',3000,'psf',decision='Set aside for final design')
    add('laboratory_test','water_soluble_sulfate_SO4_pct','Maximum measured soluble sulfate',str([p.info['sulfate_pct'] for p in pads.values()]),'%')
    add(earth,'2','Stabilised groundwater levels',str([p.wt for p in pads.values()]),'ft')
    add(earth,'3','Dewatering per pad round up',3,'days/ft')
    add(earth,'3','Open cut slope beyond 4 ft, working room one foot each side',1.5,'H/V')
    add('3-301-01','2-4.3','Load combinations from structural export','project memo')
    add(memo,'2','Bearing and settlement','D + L')
    add(memo,'2','Shear and flexure','1.2D + 1.6L')
    add(memo,'2','Sliding and uplift','0.6D + W',scope='Wall')
    add(memo,'3','Interface friction angle and passive resistance cap','2/3 phi, <=50% passive',scope='Wall',decision='No passive credit')
    add(memo,'3','Resultant within middle third for D+L+W','e <= B/6',scope='Wall')
    add(memo,'3','Uplift resistance from foundation, soil cover and dead load',.6,'factor',scope='Wall')
    add('EM_1110-2-2502','4-11','Sliding factor by limit equilibrium','resistance / H',scope='Wall')
    add('EM_1110-2-2502','4-9','Base in compression under overturning',100,'%',scope='Wall')
    add(bom,'2','Building classes and F W C exposure assignments',occ)
    add(bom,'3','Strictest concrete durability pair','highest strength, lowest w/cm')
    add(bom,'3','Reinforcement in both directions',.0018,'minimum gross ratio')
    add(bom,'3','Effective depth deduction',4,'in')
    add(bom,'3','Steel yield stress',60000,'psi')
    add(bom,'3','Concrete and steel unit weights','150, 490','pcf')
    add(bom,'4','Footing thickness floor',12,'in')
    add(bom,'4','Single depth per pad and dimension increments',3,'in')
    add(bom,'4','Maximum bearing depth',15,'ft')
    add(rc,'5.1','ACI shear procedure for one-way and punching checks','strength')
    add(rc,'4.1','Flexure equilibrium with rectangular compression block','strength')
    add(spec,'2.5.2.2','Freeze thaw F1 and F3 strength and water limits','3500/.55, 5000/.40','psi/wcm')
    add(spec,'2.5.2.3','Corrosion C1 minimum',2500,'psi')
    add(spec,'2.5.2.4','Classify sulfate S0 to S2 from mass concentration','0.10, 0.20','%')
    add(spec,'2.5.2.4','Sulfate S1 and S2 requirements','4000/.50, 4500/.45','psi/wcm')
    add(spec,'2.5.2.6','Permeability W1 requirements','4000/.50','psi/wcm')
    add(gec,'4.2.1','Minimum area replacement ratio',.33,'fraction',scope='RAP')
    add(gec,'4.2.1','Rigid footing stress concentration ratio',policy.ns,'ratio',scope='RAP')
    add(gec,'Eq. 5-11','Two-zone total settlement','sum','in',scope='RAP')
    add(gec,'Eq. 5-12','Top stress from replacement and concentration','q ns/(1+(ns-1)Ra)','psf',scope='RAP')
    add(gec,'Eq. 5-13','Top stress divided by pad stiffness','qg/kg','in',scope='RAP')
    add(gec,'Eq. 5-14','Layered compression in unmodified soil','delta sigma H / Es')
    add(kg,'2','Installed pier diameter',30,'in',scope='RAP')
    add(kg,'2','Clear spacing with square or staggered grid',1,'ft',scope='RAP')
    add(kg,'2','Whole foot treatment limits below soffit','8 to 25','ft',scope='RAP')
    add(kg,'2','Maximum design top stress',18000,'psf',scope='RAP')
    add(kg,'3','Use pad specific tested stiffness',str([p.kg for p in pads.values()]),'pci',scope='RAP')
    add(kg,'4','Rig mobilisation lump sum',40000,'USD/rig',scope='RAP')
    add(kg,'4','Maximum pads per rig',2,'pads',scope='RAP')
    add(kg,'5','Installed pier and platform rates','28, 2.40','USD/LF, USD/SY',scope='RAP')
    add(kg,'5','Production modulus test per improved pad at USD 9500',1,'test','SOFT','RAP')
    for ref,description,value in policy.entries():
        add(rfi,ref,description,value)
    add('bid_schedule','03-20-01','Pay steel by weight in two directions',1.42,'USD/lb')
    add('bid_schedule','31-23-19','Dewatering paid per day',4200,'USD/day')
    add('BIM_parameter_standard','Rev. 2','Pad, foundation and improvement schedules','dimensioned geometry','in','SOFT')
    add('schedule_TEMPLATE','FOUNDATION SCHEDULE','One schedule record for each unit',sum(len(p.units) for p in pads.values()),'rows','SOFT')
    assert len(records)<=96
    return records

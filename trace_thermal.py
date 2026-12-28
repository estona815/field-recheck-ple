"""Record the governing engineering clauses, values used and their schedule scope."""
import csv,io
from intake import doc,book

def requirements(records,w,chem):
    buf=io.StringIO()
    writer=csv.writer(buf)
    writer.writerow("id document clause requirement value items_bound".split())
    num=0
    def group(name,scope,items):
        nonlocal num
        for clause,purpose,value in items:
            num+=1
            writer.writerow([f"R{num:03d}",name,clause,purpose,value,scope])
    def report(field):return ' / '.join(f"{v.p.name} {field(v)}" for v in records)
    group('DC-02','package',[
        ('2','Use current adopted hierarchy','UFC sizing, agency siting and failure, UFM water, EC-01 cost'),
        ('3','Use served loads and purchased machines',report(lambda v:v.p.design)),
        ('4','Maximize life-cycle net savings among compliant alternatives','compare present values'),
        ('5.1','Phoenix FM-15 and FM-16 observations only',w.n),
        ('5.2','Selection and failure wet bulb in F',f'{w.wet} / {w.fail}'),
        ('5.3','Scale joint wet/dry bins to one year',f'{len(w.h)} bins of 2 and 5 F, 8760 h'),
        ('5.4','Provide freeze protection if winter design is at most 32 F',w.cold),
        ('5.5','Mean station pressure in Pa and condenser heat balance',f'{w.pressure:.1f} Pa, 500 gpm x range'),
        ('6.1','Matching cells, one VFD each, identical options','integer cells per machine'),
        ('6.2','Fixed flow per active pump',report(lambda v:v.q)),
        ('6.3','Maintain block load after one cell loss at unchanged design flow',report(lambda v:round(v.r.fail.cap.item(),2))),
        ('6.4','Static and quadratic head, pump and motor losses','shaft hp x 0.7457 / motor efficiency'),
        ('6.5','Stage on available kW prior to applying part-load relation','minimum capable machine count'),
        ('6.6','Isolate cells only as needed to maintain minimum wetting','greater of model and equipment minimum'),
        ('6.7','Control supply by wet-bulb reset',report(lambda v:f'floor {v.f} offset {v.o}')),
        ('6.8','Check range, approach, water and liquid-to-gas limits','YorkCalc bounds, clip wet bulb only'),
        ('6.9','Rate at all machines on and fans at full speed','achieved CWS on DesignPoint'),
        ('6.10','Compare coincident peak to MCC headroom','maximum over annual bins'),
        ('7','Use adopted moist air water balance','SATURATED-EXIT'),
        ('8','Publish native sheets plus common record','one ZIP'),
        ('9','Compare six relative margins','one controlling condition per plant'),
        ('9.1','Resolve conflicting criteria','design_basis.md'),
        ('A.1','Draw support frames in feet and schedule every tag','DXF Rev 1'),
        ('A.2','Report annual calculations and sizing independently','five named sheets')])
    group('UFC 3-410-01','plant',[('2-4.2.4','Open tower selection wet bulb','1% annual wet bulb + 5 F')])
    group('GSA PBS-P100','plant',[
        ('5.1.3','Cooling robustness, largest single machine loss','0.4% wet bulb with project adder'),
        ('5.3.2.3','Match cells and provide VFD, isolation, equalization and under-basin clearance','4 ft minimum'),
        ('Table 5.2','Keep heat rejection equipment away from intakes','25 ft minimum'),
        ('5.3.3.11','No galvanised metal in water contact','SS-304')])
    group('Section 23 65 00','cells',[
        ('1.1','Specify induced draft counterflow','film fill'),('1.2','Require certified thermal performance','CTI STD-201'),
        ('2.1','Select reviewed tower series','CTX Series C'),('2.2','Provide approved wetted surfaces','SS-304'),
        ('2.3','Limit certified drift at design flow','0.002 percent maximum'),('2.4','Provide basin controls','conductivity blowdown, chemical metering'),
        ('2.5','Size six pole TEFC motor for shaft load and inverter','premium NEMA B, VFD'),
        ('2.6','Limit single cell sound','102 dBA maximum'),('2.7','Isolate each cell while chiller runs','automatic valves and equalizers'),
        ('3.1','Respect air faces, structure and under-basin space','galvanised dunnage outside wetted path')])
    group('10 CFR Part 431','cells',[('431.25(h) Table 5','Use enclosed NEMA Design B full-load efficiencies',report(lambda v:v.c.eff))])
    group('M-401','plant',[('Rev C','Place all supports within available zone and clear intakes','mechanical zones and OAI points as drawn')])
    group('S-401','cells',[('Rev C','Use local allowable psf on a single framing region per support',report(lambda v:round(v.c.weight/v.c.x/v.c.y,3))),
        ('Note 2','Avoid crossing frame boundaries','one zone per unit'),('Note 3','Check operating weight over support area','lb/ft2')])
    group('M-601','plant',[('ChillerSchedule','Use procured Electric EIR machines',report(lambda v:v.p.n))])
    group('M-603','plant',[(v.p.name,'Interpolate block load and apply chilled supply F',round(32+1.8*v.p.chilled,2)) for v in records])
    group('E-601','plant',[(s,'Check spare capacity, kW including retained demand adjustment',round(v.p.spare,4)) for s,v in zip(book('E-601').sheetnames,records)])
    group('RFI-034','plant',[('Response','Subtract continuous exhaust from laboratory headroom',records[-1].p.spare)])
    group('RFI-031','package',[('Response 1','Separate design from outage weather','one and 0.4 percent'),('Response 2','Optimize reset','floor and offset'),('Response 3','Apply current water and roof sources','2026 and Rev C')])
    group('VD-01','cells',[('1','Normalize to nominal water flow','95/85/78 rating'),('2','Verify geometry, mass, sound, range, nameplate and air gap',report(lambda v:v.c.name)),
        ('3','Remain within both hydraulic limits','normal and outage'),('4','Use listed drive','VD-02'),('5','Select compliant casing and basin','SS-304')])
    group('VD-02','cells',[(s,'Use offered motor, fan, ratio and drive characteristics',v) for s,v in zip(book('VD-02').sheetnames,['design bhp and minimum speed','premium six-pole TEFC','cube law','VFD losses included'])])
    group('VD-03','plant',[('1','Use machine-specific condenser values','per schedule'),('2','Respect entering condenser limits F',report(lambda v:f'{v.p.tmin}-{v.p.tmax}')),
        ('3','Maintain tube velocities through flow gpm bounds',report(lambda v:f'{v.p.low}-{v.p.high}')),('4','Evaluate temperature and part-load curves','Electric EIR')])
    group('VD-04','cells',[('1','Scale drift from design water flow with air fraction','DE-2'),('2','Use reclaimed water fill','F-VF')])
    group('EnergyPlus','plant',[('CoolingTowerPerformance:YorkCalc','Limit off-design operation','performance object'),('Chiller:Electric:EIR','Clip inputs to curve domain','per machine'),('CondenserLoopTowers.cc','Evaluate moist air and drift','running cells')])
    group('WT-01','plant',[('1','Use reclaimed supply','Class A+'),('2','Most recent complete dissolved sample, evaporation residue',chem.date),
        ('3','Control alkalinity with acid and provide meters','120 ppm as CaCO3'),
        ('4','Limit cycles by PSI and silica','PSI at least 5.60'),('4.1','Use hottest design return for temperature factor','interpolated B'),
        ('5','Control pH and daily discharge','pH 8.0 to 8.6'),('6','Apply treatment service fee','per kgal makeup')])
    group('UFM 3-230-13','plant',[('5-2.1.3','Close water and dissolved solids balances','makeup = evaporation + drift + purge'),
        ('5-3.2.5','Bound untreated silica','150 ppm as SiO2'),('5-3.3','Use most restrictive cycles','lower of untreated limits'),
        ('Appendix A','Puckorius scaling index','2 pHs - pHeq'),('Table A-2','Interpolate temperature contribution','design return F'),('A-2.2','Equilibrium pH','1.485 log10 TA + 4.54')])
    group('PW-LTR-014','plant',[('1','Annual kgal allocations after amendment',report(lambda v:v.p.alloc)),('2','Peak makeup limit gal/day',report(lambda v:v.p.day)),
        ('3','Peak blowdown gal/day',report(lambda v:v.p.dis)),('4','Meter makeup independently','one per plant'),('5','Reclaimed and sewer escalations','nominal forecast deflated')])
    group('PW-LTR-019','plant',[('1','Use amended annual amount in kgal',records[1].p.alloc),('2','Retain daily limits','unchanged')])
    group('UT-01','plant',[('1','Commercial energy and demand','GS-L'),('2','Apply demand ratchet','12 months')])
    group('EC-01','plant',list(zip(map(str,range(1,9)),['Objective','Price basis','Construction','DOE factors','Reference','Cost basis','Service and salvage','Cost report'],['net savings','constant dollars','one year','Mountain commercial','in-kind','saturated-exit','longest allowed life','LifeCycleCost'])))
    group('10 CFR Part 436','plant',[(s,k,'constant base dollars') for s,k in [('436.14','Real rate, duration and timing'),('436.16','Energy valuation'),('436.17','Other operating costs'),('436.18(e)','Evaluate mutually exclusive options'),('436.20','Basic design comparison')]])
    group('VD-05','cells',[(s,'Apply installed pricing and useful life',s) for s in book('VD-05').sheetnames])
    group('NIST IR 85-3273-40','plant',[('DiscountRateMemo','Use stated real and inflation rates','DOE'),('UPV - DOE','Commercial electricity','Mountain, exclude construction')])
    return buf.getvalue()

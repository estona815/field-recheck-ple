"""Assemble a traceable requirements register from the issued procedure and adopted extracts."""
from pathlib import Path
import re

def controls(clauses):
    rules={
        '1.2':('Check that all six handoff files are present', ('package','register')),
        '2.1':('Schedule a complete activity chain for each level and area', ('zone','lift')),
        '2.2':('Include all concurrent loads in the selected access duty', ('load','duty')),
        '2.3':('Distinguish mix-dependent stripping from final strength', ('age','mix')),
        '2.4':('Compare occupied surface areas with yard capacities', ('stock','area')),
        '3.1':('Retain every dependency in the issued programme', ('depend','activity')),
        '3.2':('Use fixed work spans with an exclusive end date', ('start_day','finish_day')),
        '4.8':('Review bearing overlap and terminal platform projections', ('bearer','end')),
        '5.1':('Assign duty by placement method and occupancy', ('duty','light')),
        '5.2':('Round partial access bays upward along the frontage', ('bay','length')),
        '5.3':('Use the heavy class for bucket delivery', ('heavy','bucket')),
        '5.4':('Include overhead protection and the occupied-area duty class', ('medium','deck')),
        '6.5':('Hold field issue for qualified signoff and current drawings', ('qualified','drawings')),
        '7.1':('Account for access, supports and staging in occupied volume', ('volume','staged')),
        '7.2':('Exclude simultaneous levels sharing a footprint', ('same','zone')),
        '9.1':('Check reach and interpolated capacity for the governing pick', ('radius','capacity')),
        '10.1':('Sum priced support parts and exposed edge protection', ('cost','guardrail')),
    }
    for clause,(label,anchors) in rules.items():
        text=clauses.get(clause,'').casefold()
        if not all(word in text for word in anchors):
            raise ValueError('Unrecognized procedure section '+clause)
        yield clause,label

from access_geometry import references

def register(j,tw):
    records=[]
    clauses=dict(re.findall(r'(?ms)^(\d+\.\d+) (.*?)(?=^\d+\.\d+ |^##|\Z)',j.twp))
    twp='TWP-09'
    def add(req,doc,clause,v='',unit='',ids=None):
        if doc==twp:assert clause in clauses
        else:
            cfr=Path('rules',doc.replace(' ', '_').replace('.','_')+'.md')
            assert cfr.is_file() and doc in cfr.read_text()[:100]
        assert ids is None or ids
        records.append(dict(requirement=req,document=doc,clause=clause,value=v,unit=unit,items_bound=';'.join(sorted(ids if ids is not None else j.work))))
    bucket={i for i,w in j.work.items() if j.mixes[w['mix_id']]['placement']=='crane_bucket'}
    pump=set(j.work)-bucket
    mapped={'live_load_bucket_psf':bucket,'live_load_pump_psf':pump,'protective_deck_psf':j.occupied,'egress_cores_shored_max':j.cores}
    for name,r in j.limit.items():
        if name.startswith('tie_interval_'):
            narrow=name=='tie_interval_narrow_ft'
            mapped[name]={i for i,v in tw.items() if (v['scaffold']['base_width_ft']<=3)==narrow and v['scaffold']['ties']}
            if not mapped[name]:continue
        add(name,twp,r['clause'],r['value'],r['unit'],mapped.get(name))
    for clause,label in controls(clauses):
        scope={'5.3':bucket,'5.4':j.occupied}.get(clause)
        add(label,twp,clause,ids=scope)
    for k,x in j.mixes.items():
        ids=[i for i,w in j.work.items() if w['mix_id']==k]
        if ids:add('early strike with simultaneous reshoring for '+k,twp,'6.3',x['strike_days'],'days',ids)
    for d,x in j.duties.items():
        ids=[i for i,v in tw.items()if v['scaffold']['duty_class']==d]
        if not ids:continue
        add('maximum intended load for '+d+' duty',twp,'5.1',x['maximum_intended_load_lb_per_bay'],'lb per bay',ids)
    for n,k,v,u in (
        ('scaffold access above platform offset','4.6',2,'ft'),('cover each open edge and end','4.7','',''),
        ('base plates and mud sills','4.5','',''),('simultaneous replacement of shores','6.3','',''),
        ('minimum open egress routes','7.3',2,'routes'),('concurrent lifts per zone','7.2',1,'lift'),
        ('single crane','8.1',1,'crane'),('floor opening separation','8.4',6,'ft'),
        ('uninsulated line voltage','9.2',j.line['nominal_voltage_kv'],'kV'),('encroachment review distance','9.2',20,'ft'),
        ('demarcation by Table A','9.2','option3',''),('guardrail component price','10.1',1,'unit per bay')):
        add(n,twp,k,v,u)
    data={
    '451':[
        ('(a)(1)','support self weight plus factored intended load',4,'factor'),
        ('(a)(6)','qualified design required before release','',''),
        ('(b)(2)','minimum platform width',18,'in'),('(b)(3)','maximum unprotected front gap',14,'in'),
        ('(c)(1)','restraint threshold ratio',4,'ratio'),('(c)(1)(ii)','first tie at closest horizontal member to ratio',4,'ratio'),
        ('(c)(1)(ii)','maximum narrow tie repetition',20,'ft'),('(c)(1)(ii)','maximum wide tie repetition',26,'ft'),
        ('(c)(1)(ii)','maximum horizontal tie spacing',30,'ft'),('(c)(2)','plates and sills on firm foundation','',''),
        ('(e)(1)','provide access above offset',2,'ft'),
        ('(g)(1)','fall protection threshold',10,'ft'),('(g)(4)(i)','guard open sides and ends','',''),
        ('(g)(4)(ii)','top edge minimum',38,'in'),('(g)(4)(ii)','top edge maximum',45,'in')],
    '703':[('(a)(1)','resist anticipated vertical and lateral loads','',''),('(a)(2)','retain all revised drawings on site','',''),
        ('(b)(10)','install reshores as shores are removed','',''),('(e)(1)','strength before striking','',''),
        ('(e)(1)(i)','use specified strength conditions','',''),('(e)(2)','retain reshores to adequate strength','','')],
    '34':[('(a)','free unobstructed egress','',''),('(c)','maintain immediate access','','')],
    '250':[('(a)(2)(i)','do not exceed floor storage rating','',''),('(b)(1)','minimum offset from openings',6,'ft')],
    '1408':[('(a)(1)(i)','demarcate work zone','',''),('(a)(2)','assess power line proximity',20,'ft'),
        ('(a)(2)(iii)','Option 3 minimum approach for issued voltage',j.clear,'ft'),('Table A','clearance for issued voltage',j.clear,'ft'),
        ('(b)','conduct planning meeting, establish visible boundary and use a range limiter','','')]}
    for section,items in data.items():
        for clause,n,v,u in items:
            ids=None
            if section=='451' and clause=='(c)(1)(ii)':
                ids={i for i,vv in tw.items() if vv['scaffold']['ties'] and
                     ('narrow' not in n or vv['scaffold']['base_width_ft']<=3) and
                     ('wide' not in n or vv['scaffold']['base_width_ft']>3)}
                if not ids:continue
            add(n,'29 CFR 1926.'+section,clause,v,u,ids)
    references(j,tw,add)
    add('Reserve full assembled bays in the face stock account','TWP-09','8.3')
    add('Screen concurrent works for interference across the full access run','TWP-09','7.1')
    add('Check the installed stack and nearest frame node before release','TWP-09','4.4')
    return records

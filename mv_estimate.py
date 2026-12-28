"""Budget each method. Keep the engineering screen separate from the bidder's preferences."""
from collections import defaultdict
import mv_design,mv_routes,mv_takeoff,mv_rates,feeder_check
def estimate(root):
    info=feeder_check.collect(root)
    routes=mv_routes.build(root,info)
    sizing=mv_design.Design(root,info)
    basis=mv_takeoff.build(root)
    rates=mv_rates.build(root)
    designs={}
    for row in info['rows']:
        ident=row['item']
        for k,rt in routes['routes'][ident].items():
            choices=[]
            for item,sg,st,pulls,flags in sizing.plans(row,rt,k,routes['site'],mv_routes.mh_ok):
                quantities=basis.quantities(item,sg,st,pulls)
                lines=rates.price(ident,k,quantities)
                alt=dict(item_id=ident,type=k,length_ft=item['route_length_ft'],governing_clause=rt['governing_clause'],admissible=rt['admissible'])
                for name in ('labor_mh','labor_usd','equipment_usd','material_usd','subcontract_usd'):
                    alt[name]=sum(x[name] for x in lines)
                alt.update(rates.rollup(alt,alt['length_ft']))
                choices.append(dict(item=item,segments=sg,structures=st,pulls=pulls,flags=flags,lines=lines,alt=alt))
            if not choices:raise ValueError(ident+' '+k+' lacks price')
            designs[ident,k]=min(choices,key=lambda d:(len(d['flags']),d['alt']['direct_cost_usd']))
    winners={}
    for row in info['rows']:
        ident=row['item']
        admissible=[d for (i,k),d in designs.items() if i==ident and d['alt']['admissible']=='Y']
        winners[ident]=min(admissible,key=lambda d:(len(d['flags']),d['alt']['direct_cost_usd']))
    rates.set_bond(sum(d['alt'][f] for d in winners.values() for f in ('direct_cost_usd','jooh_usd','hooh_usd','profit_usd')))
    tables=dict(Items=[],Segments=[],Structures=[],Pulls=[],Alternatives=[],Takeoff=[],Markups=rates.markups,LaborRates=rates.labor,EquipmentRates=rates.equipment)
    for (i,k),d in designs.items():
        a=d['alt'];a.update(rates.rollup(a,a['length_ft']))
        a['recommended']='Y' if d is winners[i] else 'N'
        tables['Takeoff'].extend(d['lines'])
        tables['Alternatives'].append(a)
        if a['recommended']=='Y':
            d['item'].update({f:a[f] for f in ('total_project_cost_usd','cost_per_lf_usd')})
            tables['Items'].append(d['item'])
            for n in ['Segments','Structures','Pulls']:tables[n].extend(d[n.lower()])
    for t,key,field in [('Register','register','req_id'),('Findings','findings','finding_id')]:
        records=routes[key]+getattr(sizing,key)+getattr(basis,key)+getattr(rates,key)
        tables[t]=[dict(v,**{field:t[0]+str(i).zfill(3)}) for i,v in enumerate(records,1)]
    return tables,designs,info

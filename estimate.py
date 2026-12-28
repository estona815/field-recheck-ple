"""Price assemblies, reconcile purchase lots, and serialize the five required deliverables."""
import io,zipfile
from decimal import Decimal
from meter_count import *

def items(path,columns):
    result={}
    for line in next(Path('product_data').glob(path)).read_text().splitlines():
        if not line.startswith('| `'):continue
        cells=[s.strip(' `') for s in line.strip('|').split('|')]
        if len(cells)==columns:result[cells[0]]=cells[1:]
    return result

def assembly(mark,cond,box,horn):
    if mark=='D1':return ['INS-DUCT-DET']
    if mark=='R7':return ['BOX-FLOOR-2G']
    if mark in ('F4','F5'):return [box,'DET-PHOTO' if mark=='F4' else 'DET-PHOTO-UF']
    acc=['ACC-FIRESTOP-PAD'] if cond=='RATED-2HR' else []
    if mark=='J1':return [box,'CVR-4SQ-BLANK']+acc
    if mark=='P1':return ['BOX-PULL-12']+acc
    devices={'F1':'APP-STROBE-120','F2':horn,'F3':'APP-PULL','R1':'DEV-DUP-20',
             'R2':'DEV-DUP-20','R3':'DEV-GFCI-20','R4':'DEV-IG-20','R5':'DEV-GFCI-20','R6':'DEV-DUP-20'}
    part=devices[mark]
    if cond=='DAMP' and mark.startswith('R'):part='DEV-GFCI-20'
    if cond=='IG':acc.append('ACC-IG-CONDUCTOR')
    # One-device rings and masonry entries are counted per yoke.
    base=['BOX-MAS-4KO'] if cond=='DRY-MASONRY' else [box,'RING-1G-58']
    return ([part]+base+acc)*(2 if mark=='R2' else 1)

def price(pairs,box,horn):
    prices=items('price_list*',10)
    catalogue=items('device_catalogue*',7)
    req=Counter();attr=[];parts={}
    for (k,c),n in sorted(pairs.items()):
        units=Counter(assembly(k,c,box,horn))
        parts[k,c]=', '.join(str(a)+' x '+sku for sku,a in units.items())
        for sku,m in units.items():
            assert sku in catalogue and catalogue[sku][-1]==prices[sku][1]
            attr.append((sku,k,c,n*m))
            req[sku]+=n*m
    bill=[];total=Decimal(0);orders=Decimal(0)
    for sku,n in sorted(req.items()):
        desc,unit,carton,*bands=prices[sku];carton=int(carton)
        limits=[int(re.match('[0-9]+',v)[0]) for v in bands[::2]]
        rate=Decimal(bands[1+2*max(i for i,x in enumerate(limits) if n>=x)])
        bought=((105*n+100*carton-1)//(100*carton))*carton
        assert bought*100>=105*n>(bought-carton)*100
        for s,k,c,v in attr+[(sku,'(PURCHASE)','(STOCK)',bought)]:
            if s!=sku:continue
            bill.append([s,desc,k,c,v,unit,f'{rate:.2f}',f'{rate*v:.2f}'])
            if k=='(PURCHASE)':orders+=rate*v
            else:total+=rate*v
    assert sum(Decimal(b[-1]) for b in bill if b[2]!='(PURCHASE)')==total
    return dict(box=box,horn=horn,required_USD=str(total),stock_USD=str(orders)),bill,parts

def encode(header,rows):
    f=io.StringIO(newline='')
    w=csv.writer(f);w.writerow(header.split());w.writerows(rows)
    body=f.getvalue()
    assert len(list(csv.reader(io.StringIO(body))))==len(rows)+1
    return body.encode()

def report(data,pairs,option,bill,parts):
    events=data['events'];table=data['table']
    loc=Counter((p,k,b,c) for p,k,x,y,b,c,r in events)
    totals=Counter(r[1] for r in events)
    assert sum(totals.values())==sum(loc.values())==sum(pairs.values())
    takeoff=[[k,table[k][0],totals[k]] for k in table]
    total=option['required_USD']
    notes=[
        'C1-C9 drawing census reconciled to the location schedule',
        'C2 compare printed plan symbols to the E-001 legend and E-002 schedule',
        'C4 retain unused entries as zero',
        'C3 omit unassigned graphics from priced work',
        'C3 record open symbol review in the basis',
        'C1 use one owning quadrant per symbol across match lines',
        'C5 A-101 equipment outlines and A-102 bays and egress schedule supply keyed work',
        'C6 ADD-02 dated 2026-08-07 governs the cloud on E-201',
        'C7 measure enlarged panels on E-231 through E-233',
        'C9 group by source sheet, type, bay and condition',
        'C9 aggregate each pair once before multiplying its assembly',
        'C8 special schedule overrides, then damp areas and nearest wall',
        'Use the condition and item mapping in the assembly schedule',
        'Wet-listed GFCI and gasketed extra-duty while-in-use hood',
        'Intumescent pad and 300 mm spacing on opposite wall faces',
        'Use scheduled center heights including 460 mm AFF for receptacles',
        'One insulated equipment grounding conductor for each IG device',
        'Separate boxes on the emergency branch',
        'At least 105 percent of required stock for each item',
        'Round upward to a full price-list carton',
        'Use individual price-list breaks on aggregate required units',
        'Rate times line quantity, attribution sum USD '+total,
        'See basis for sources, issue, condition and symbol review']
    sources=['Takeoff criteria manual','E-001','E-001','E-001','E-001','E-201 to E-204',
        'E-211 and E-201 to E-204','ADD-02','E-231 to E-233','Takeoff criteria manual',
        'Takeoff criteria manual','A-102 and E-002','26 05 33 and 28 31 76','26 20 00',
        '07 84 00','E-002','26 20 00','E-002','OPR.md','Price list 2026Q2',
        'Price list 2026Q2','Takeoff criteria manual','Takeoff criteria manual']
    codes=re.findall(r'^\| \*\*(E-\d+b?)\*\*',next(Path('criteria').glob('*manual*')).read_text(),re.M)
    assert len(codes)==len(notes)==len(sources)
    values=[sum(totals.values()),len(+totals),len(table)-len(+totals),'excluded','open review',
      'single owner',sum(x[-1] in ('egress','column bay','PDU','CRAH') for x in events),
      str(data['deleted'])+' out / 2 in','3 sheets',len(loc),len(pairs),'A-102',len(parts),
      'GFCI','300 mm','460 mm AFF',totals['R4'],totals['R6'],'5%','whole cartons','pre-spare',total,'basis.md']
    assert len(values)==len(codes)
    reg=[['Electrical',d,code,val,note] for code,d,val,note in zip(codes,sources,values,notes)]
    basis=['# Electrical basis of estimate','',f'Basket total USD {total}. Attribution only. Stock orders total USD '+option['stock_USD']+'.','',
      '## Quantity method and open items',
      'C1, C2 and C4. Register printed marks against E-001, restrict E-201 through E-204 to their owning match lines and carry unused schedule entries at zero. C7 assigns enlarged views to E-231, E-232 and E-233. E-211 supplies the general fire plan. Distinguish segmented detector circles from continuous ones.',
      'C3. No unlisted device was positively identified. Faint graphics outside the legend match threshold have no assigned quantity. Review the clouds and overprinted symbols before procurement.',
      'C5. Count one weather-resistant R5 with extra-duty cover within 7.6 m of each individually depicted CRAH on A-101 and one R7 per PDU. Use the detailed equipment layout in preference to the inconsistent A-601 schedule pending clarification. Count one F1 at each north and south structural bay and at each exit marked YES on A-102. Shared keynotes apply once. Door bays are approximate. Equipment points locate the note, not field installation coordinates.',
      'C6. ADD-02 item 02-1 dated 2026-08-07 postdates the July revision of E-201. Remove '+str(data['deleted'])+' duplex symbols in its A1 cloud and provide two R2 at the southernmost deleted positions. Retain the drawings elsewhere.',
      'C8 and C9. E-002 emergency, isolated ground, ceiling including duct and access floor override damp hatching on A-102. Otherwise use the nearest wall centerline. Apply the named wall at each keyed device or DRY-STUD where no wall is named. Split each mark by condition before pricing.',
      '## Sources and mounting',
      'Mount receptacles to center at 460 mm AFF per 26 20 00. E-002 exceptions and all other mounting follow.']
    for k,fields in table.items():
        src=sorted(set(p for p,t,*_ in events if t==k))
        basis.append('- '+k+' ('+str(totals[k])+') '+fields[1]+' on '+(', '.join(src) or 'no plan'))
    basis+=['','## Assembly schedule',
      '26 05 33 sections 2.2–2.9 and 26 20 00 govern wall, floor, junction and pull boxes. Use a raised ring on stud boxes and no ring in masonry. R2 uses two duplex yokes with separate single-device fittings. Use separate emergency boxes. Add an insulated equipment grounding conductor at every IG device. Under 07 84 00 protect rated boxes with a listed intumescent pad and keep opposite-face boxes separated by 300 mm.',
      'Under 26 20 00 provide wet-listed integral GFCI, a gasketed plate and a weather-resistant extra-duty while-in-use hood at damp receptacles and R5. The hood is unpriced by instruction. Confirm wet enclosure listing before release. Under 28 31 76 mount smoke detectors on 100 mm boxes with no ring. Duct devices are installation only with supply by Division 23.']
    for (k,c),v in parts.items():
        basis.append(f'- {k} / {c} ({pairs[k,c]}) per {table[k][-1]} and 26 05 33, per location '+v)
    basis+=['','## Procurement','Criteria section 4 and OPR. Sum requirements across all assemblies by item. Select its 2026Q2 rate at that quantity, apply to attribution and purchase lines, then buy the smallest whole carton count covering 105% of required units. Exclude purchase rows from the basket.']
    files={'takeoff.csv':encode('type_mark description quantity',takeoff),
      'locations.csv':encode('sheet type_mark grid_bay condition count',[[*k,n] for k,n in sorted(loc.items())]),
      'bom.csv':encode('line_item description for_type_mark condition quantity unit unit_price extended_price',bill),
      'register.csv':encode('family document clause value how_satisfied',reg),
      'basis.md':('\n\n'.join(basis)+'\n').encode()}
    f=io.BytesIO()
    with zipfile.ZipFile(f,'w') as z:
        for k,v in files.items():z.writestr(zipfile.ZipInfo(k),v,compress_type=zipfile.ZIP_DEFLATED)
    write(HERE/'submission.zip',f.getvalue())
    print('Checked',len(events),'devices,',len(reg),'clauses and',len(bill),'bill lines. Required USD',total)

def execute(action,choice=0,reader=None):
    path=HERE/'observations.json'
    if action=='prepare':
        data=census(reader)
        write(path,json.dumps(data).encode())
    else:data=json.loads(path.read_bytes())
    pairs=Counter((z[1],z[5]) for z in data['events'])
    pool=[price(pairs,b,h) for b in ('BOX-4SQ-15','BOX-4SQ-21') for h in ('APP-BS-120','APP-HS-24')]
    pool.sort(key=lambda p:Decimal(p[0]['required_USD']))
    if action=='prepare':print('OPTIONS '+json.dumps([dict(index=i,**a) for i,(a,_,_) in enumerate(pool[:3])]))
    else:report(data,pairs,*pool[choice])
if __name__=='__main__':execute(*sys.argv[1:2],int(sys.argv[2]) if len(sys.argv)>2 else 0)
